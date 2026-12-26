"""Preflight for the single-host Supabase deployment. Offline unless explicitly requested."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryFile
from urllib.parse import urlsplit

from dotenv import load_dotenv

TABLES = ("organizations", "organization_members", "organization_invites", "organization_usage",
          "team_spaces", "team_grants", "member_usage", "organization_events")


PROFILES = ("development", "staging", "production")


def valid_origin(value, allow_local=False):
    url = urlsplit(value)
    host = (url.hostname or "").rstrip(".")
    if url.scheme != "https" or not host or url.port == 0:
        return False
    if host in ("localhost", "127.0.0.1"):
        return allow_local
    labels = host.split(".")
    return (len(labels) >= 2 and len(host) <= 253 and labels[-1] not in ("localhost", "local", "internal")
            and re.fullmatch(r"[a-z]{2,63}", labels[-1]) is not None
            and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels))


def configuration(profile):
    from .api import access_mode
    from .google_login import GoogleLogin
    from .usage import plans

    if access_mode() != "supabase":
        return False
    plans()
    login = GoogleLogin()
    return (valid_origin(login.origin, allow_local=profile == "development")
            and valid_origin(login.url) and not login.key.startswith("sb_secret_"))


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


def report(live=False, *, profile=None, vectors=False):
    from .vector_cloud import backend, validate, CLOUD

    if profile is None:
        profile = os.getenv("DOCGEMS_PROFILE", "development")
    if profile not in PROFILES:
        return {"profile": "invalid", "passed": False, "checks": {"profile": False},
                "warnings": ["Choose development, staging or production."]}

    checks = {}
    warnings = []
    development = profile == "development"
    local_only = development and os.getenv("APP_ENV", "").strip().lower() == "development"
    if local_only:
        from .api import access_mode
        try:
            checks["development_mode"] = access_mode() == "development"
        except Exception:
            checks["development_mode"] = False
    for name, check in (("supabase", lambda: configuration(profile)), ("private_ai", private_mode),
                        ("database_tls", database_config), ("separate_keys", encryption),
                        ("storage", storage), ("organization_schema", database)):
        if local_only and name in ("supabase", "database_tls", "organization_schema"):
            continue
        if name == "separate_keys" and development and not any(
                key in os.environ for key in ("DOCGEMS_DOCUMENT_KEYS", "DOCGEMS_DATABASE_KEYS")):
            warnings.append("Separate encryption keys are recommended for development.")
            continue
        if name == "organization_schema":
            if not live:
                continue
            if not checks["database_tls"]:
                checks[name] = False
                continue
        try:
            checks[name] = bool(check())
        except Exception:
            # Never include DSNs, key material or provider exception details.
            checks[name] = False

    if os.getenv("DOCGEMS_SMTP_HOST"):
        port = os.getenv("DOCGEMS_SMTP_PORT", "465")
        checks["smtp_config"] = bool(os.getenv("DOCGEMS_SMTP_FROM") and port.isdecimal()
                                     and len(port) <= 5 and 1 <= int(port) <= 65535
                                     and bool(os.getenv("DOCGEMS_SMTP_USER")) ==
                                     bool(os.getenv("DOCGEMS_SMTP_PASSWORD")))
    elif not development:
        warnings.append("SMTP is recommended for hosted invitation delivery.")

    store = "invalid"
    try:
        store = backend()
        if store == CLOUD:
            checks["qdrant_cloud"] = validate()
    except Exception:
        checks["qdrant_cloud"] = False
    if vectors and store == CLOUD:
        try:
            checks["vector_connection"] = checks["qdrant_cloud"] and validate(probe=True)
        except Exception:
            checks["vector_connection"] = False
    return {"profile": profile, "passed": all(checks.values()), "checks": checks,
            "vector_store": store, "warnings": warnings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, help="Override DOCGEMS_PROFILE for this check only")
    parser.add_argument("--database", action="store_true", help="Check backend privileges and migration 015 online")
    parser.add_argument("--vectors", action="store_true", help="Probe Qdrant Cloud when enabled")
    args = parser.parse_args()
    load_dotenv(Path(".env"))
    result = report(args.database, profile=args.profile, vectors=args.vectors)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
