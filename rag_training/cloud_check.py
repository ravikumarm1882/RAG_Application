"""Preflight for the single-host Supabase deployment. Offline unless explicitly requested."""
import argparse
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryFile
from urllib.parse import urlsplit

from dotenv import load_dotenv

TABLES = ("organizations", "organization_members", "organization_invites", "organization_usage",
          "team_spaces", "team_grants", "member_usage", "organization_events")


def configuration():
    from .api import access_mode
    from .google_login import GoogleLogin
    from .usage import plans

    if access_mode() != "supabase":
        return False
    plans()
    login = GoogleLogin()
    for value in (login.origin, login.url):
        url = urlsplit(value)
        if not url.hostname or "." not in url.hostname or url.hostname.endswith(".localhost") or url.port == 0:
            return False
        if url.hostname.startswith("127.") or url.hostname == "0.0.0.0":
            return False
    return not login.key.startswith("sb_secret_")


def private_mode():
    from .model_management import port
    from .local_ai import privacy_mode
    return privacy_mode() == "private" and bool(port())


def database_config():
    from psycopg.conninfo import conninfo_to_dict

    values = conninfo_to_dict(os.environ["DATABASE_URL"])
    return bool(values.get("host") and not values["host"].startswith("/")
                and values.get("sslmode") == "verify-full"
                and values.get("user", "").split(".")[0] == "docgems_app")


def encryption():
    from .document_crypto import keys
    docs, fields = keys(), keys("DOCGEMS_DATABASE_KEYS")
    return bool(docs and fields and docs.keys().isdisjoint(fields))


def storage():
    root = Path(".rag")
    if root.resolve() != root.absolute() or not root.is_dir():
        return False
    accounts = root / "accounts"
    if accounts.resolve() != accounts.absolute() or (accounts.exists() and not accounts.is_dir()):
        return False
    for directory in [root, accounts] if accounts.exists() else [root]:
        with TemporaryFile(dir=directory) as stream:
            stream.write(b"ok")
            stream.flush()
        if shutil.disk_usage(directory).free < 1024**3:
            return False
    return True


def schema(db):
    role = db.execute("""
        SELECT NOT rolsuper AND NOT rolbypassrls AND pg_has_role(current_user,'docgems_backend','USAGE')
        FROM pg_roles WHERE rolname=current_user
    """).fetchone()
    if not role or not role[0]:
        return False
    rows = db.execute("""
        SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='docgems' AND c.relname=ANY(%s) AND c.relkind='r'
          AND c.relrowsecurity AND c.relowner <> current_user::regrole
          AND has_table_privilege(c.oid,'SELECT') AND has_table_privilege(c.oid,'INSERT')
    """, (list(TABLES),)).fetchall()
    if {r[0] for r in rows} != set(TABLES):
        return False
    return db.execute("SELECT has_table_privilege('docgems.team_grants','DELETE') AND "
                      "has_table_privilege('docgems.member_usage','UPDATE')").fetchone()[0]


def database():
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5, prepare_threshold=None) as db:
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL statement_timeout = '5s'")
        return schema(db)


def report(live=False):
    checks = {}
    for name, check in (("supabase", configuration), ("private_ai", private_mode),
                        ("database_tls", database_config), ("separate_keys", encryption),
                        ("storage", storage), ("organization_schema", database)):
        if check is database:
            if not live:
                continue
            if not checks["database_tls"]:
                checks[name] = False
                continue
        try:
            checks[name] = bool(check())
        except Exception:
            # DSNs, key material and paths can appear in library exception messages.
            checks[name] = False
    from .vector_cloud import backend, validate, CLOUD
    store = "invalid"
    try:
        store = backend()
        if store == CLOUD:
            checks["qdrant_cloud"] = validate()
    except Exception:
        checks["qdrant_cloud"] = False
    return {"passed": all(checks.values()), "checks": checks, "vector_store": store}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", action="store_true", help="Check backend privileges and migration 015 online")
    parser.add_argument("--vectors",action="store_true",help="Probe the configured Qdrant Cloud endpoint")
    args = parser.parse_args()
    load_dotenv(Path(".env"))
    result = report(args.database)
    if args.vectors:
        from .vector_cloud import validate, CLOUD
        try:
            result["checks"]["vector_connection"] = result["vector_store"] == CLOUD and validate(probe=True)
        except Exception:
            result["checks"]["vector_connection"] = False
        result["passed"] = all(result["checks"].values())
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
