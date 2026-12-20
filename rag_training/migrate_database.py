"""Offline conversion and key rotation for DocGems database payloads."""
import argparse
import base64
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .database_crypto import CHECK, DatabaseCrypto, DocumentKeyError, seal


def convert(db, crypto, *, apply=False, verify=False):
    """Run in a single transaction using the application's backend role."""
    if not crypto.ring:
        raise ValueError("Set DOCGEMS_DATABASE_KEYS before running conversion.")
    if apply and verify:
        raise ValueError("Choose conversion or verification.")
    encrypted = crypto.check(db, migrating=not verify)
    db.execute("SELECT set_config('docgems.workspace','',true)")
    checked = changed = 0
    has_preferences = db.execute("SELECT to_regclass('docgems.user_preferences') AS prefs").fetchone()["prefs"]
    with db.cursor(name="migration_owners") as owners:
        owners.execute("SELECT id FROM docgems.profiles ORDER BY id")
        for owner in owners:
            uid = owner["id"]
            db.execute("SELECT set_config('docgems.account',%s,true)", (str(uid),))
            for table, pk, query in [
                *([("user_preferences", "user_id", "SELECT user_id,settings,protected "
                    "FROM docgems.user_preferences WHERE user_id=%s")] if has_preferences else []),
                ("profiles", "id", "SELECT id,email,display_name,protected FROM docgems.profiles WHERE id=%s"),
                ("sessions", "session_id", "SELECT session_id,device,protected FROM docgems.sessions WHERE user_id=%s"),
                ("conversations", "id", "SELECT id,title,protected FROM docgems.conversations WHERE user_id=%s"),
                ("turns", "id", "SELECT id,conversation_id,question,response,revision,protected "
                                "FROM docgems.turns WHERE user_id=%s"),
            ]:
                with db.cursor(name="migration_rows") as rows:
                    rows.itersize = 100
                    rows.execute(query, (uid,))
                    for row in rows:
                        checked += 1
                        key = row[pk]
                        identity = f"{row['conversation_id']}/{key}" if table == "turns" else key
                        payload = row["protected"]
                        if encrypted or payload is not None:
                            if table == "profiles":
                                crypto.profile(row)
                            else:
                                crypto.reveal(table, uid, identity, row)
                            if crypto.active(payload):
                                continue
                        changed += 1
                        if apply:
                            fields = crypto.protect(table, uid, identity, row)
                            if table == "turns":
                                fields["response"] = Jsonb(fields["response"])
                            assignments = ",".join(f"{name}=%s" for name in fields)
                            result = db.execute(f"UPDATE docgems.{table} SET {assignments} WHERE {pk}=%s",
                                                (*fields.values(), key))
                            if result.rowcount != 1:
                                raise DocumentKeyError("Database changed during conversion.")
    if verify and changed:
        raise DocumentKeyError("Rows still require key rotation.")
    if apply:
        result = db.execute("UPDATE docgems.encryption_state SET verifier=%s", (seal(CHECK, CHECK, crypto.ring),))
        if result.rowcount != 1:
            raise DocumentKeyError("Could not activate database encryption.")
    return checked, changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--apply", action="store_true", help="Commit conversion while all API workers are stopped")
    options.add_argument("--verify", action="store_true", help="Check activation and authenticate every row")
    options.add_argument("--generate-key", action="store_true", help="Print a secret on a private terminal")
    args = parser.parse_args()
    if args.generate_key:
        print(base64.b64encode(os.urandom(32)).decode())
        return
    load_dotenv(Path(".env"))
    if not os.getenv("DATABASE_URL"):
        parser.error("Configure DATABASE_URL.")
    try:
        crypto = DatabaseCrypto()
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, prepare_threshold=None) as db:
            checked, changed = convert(db, crypto, apply=args.apply, verify=args.verify)
    except (DocumentKeyError, ValueError, psycopg.Error):
        parser.error("Database check failed. Check connection, migration 009, permissions, keys and data integrity.")
    if args.verify:
        print(f"Encryption active. Verified {checked} rows with the current key.")
        return
    print(f"Checked {checked} rows. {changed} {'rewritten' if args.apply else 'would be rewritten (dry run)'}.")


if __name__ == "__main__":
    main()
