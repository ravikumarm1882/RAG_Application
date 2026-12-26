"""Authenticated, row-bound payloads for account and conversation data."""
import hashlib
import json

from .document_crypto import DocumentKeyError, MAGIC, keys, seal, unlock

CHECK = b"docgems/database/v1"
FIELDS = {
    "user_preferences": ("settings",),
    "profiles": ("email", "display_name"),
    "sessions": ("device",),
    "conversations": ("title",),
    "turns": ("question", "response", "revision"),
}


class DatabaseCrypto:
    def __init__(self):
        self.ring = keys("DOCGEMS_DATABASE_KEYS")
        if self.ring.keys() & keys().keys():
            raise ValueError("Use separate database and document keys.")

    def check(self, db, *, migrating=False):
        lock = "FOR UPDATE" if migrating else "FOR SHARE"
        row = db.execute("SELECT verifier FROM docgems.encryption_state " + lock).fetchone()
        if not row:
            raise DocumentKeyError("Missing database encryption state.")
        value = row["verifier"]
        if value is None:
            if self.ring and not migrating:
                raise DocumentKeyError("Run database conversion first.")
            return False
        if unlock(value, CHECK, self.ring) != CHECK:
            raise DocumentKeyError("Invalid database verifier.")
        if not migrating and not self.active(value):
            raise DocumentKeyError("Complete database key rotation before startup.")
        return True

    def active(self, value):
        return value is not None and value.startswith(MAGIC + next(iter(self.ring)))

    def protect(self, table, uid, identity, row):
        fields = {k: row[k] for k in FIELDS[table]}
        if table == "turns" and row.get("selected_files"):
            fields["response"] = {"selected_files": row["selected_files"], "payload": fields["response"]}
        if not self.ring:
            return dict(fields, protected=None)
        data = json.dumps(fields, ensure_ascii=False, allow_nan=False).encode()
        payload = seal(data, self.context(table, uid, identity), self.ring)
        result = {k: "-" for k in fields}
        if table == "profiles":
            result["email"] = hashlib.sha256(fields["email"].encode()).hexdigest()
        elif table == "turns":
            result.update(response={}, revision=None)
        return dict(result, protected=payload)

    @staticmethod
    def context(table, uid, identity):
        return f"db/v1/{table}/{uid}/{identity}".encode()

    def reveal(self, table, uid, identity, row):
        value = row.pop("protected")
        if self.ring:
            if value is None:
                raise DocumentKeyError("Unexpected plaintext database row.")
            row.update(json.loads(unlock(value, self.context(table, uid, identity), self.ring)))
        elif value is not None:
            raise DocumentKeyError("Database key required.")
        return row

    def profile(self, row):
        stored = row["email"]
        self.reveal("profiles", row["id"], row["id"], row)
        if self.ring and stored != hashlib.sha256(row["email"].encode()).hexdigest():
            raise DocumentKeyError("Account email digest mismatch.")
        return row

    def turn(self, uid, chat_id, row):
        self.reveal("turns", uid, f"{chat_id}/{row['id']}", row)
        response = row.get("response")
        if isinstance(response, dict) and "selected_files" in response and "payload" in response:
            row["selected_files"] = response["selected_files"]
            row["response"] = response["payload"]
        return row
