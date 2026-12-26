"""Production browser credentials and single-worker session state."""

import getpass
import hashlib
import hmac
import json
import re
import secrets
import time
from collections import OrderedDict, deque


COOKIE = "__Host-rag-session"
LIFETIME = 3600


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000)
    return salt + ":" + digest.hex()


class Sessions:
    """All state mutations run on the API event loop."""

    def __init__(self, config, tenants):
        users = json.loads(config)
        if not isinstance(users, dict) or not users:
            raise ValueError("RAG_USERS must contain at least one user.")
        self.users = {}
        for username, user in users.items():
            if (not re.fullmatch(r"[A-Za-z0-9_.@-]{1,128}", username)
                    or not isinstance(user, dict)
                    or not isinstance(user.get("tenant"), str) or user["tenant"] not in tenants
                    or not isinstance(user.get("password_hash"), str)
                    or not re.fullmatch("[a-f0-9]{32}:[a-f0-9]{64}", user["password_hash"])):
                raise ValueError("Invalid user, tenant or password hash in RAG_USERS.")
            self.users[username] = (user["password_hash"], tenants[user["tenant"]])
        self.tokens = OrderedDict()
        self.attempts = OrderedDict()

    def allow_login(self, address):
        now = time.monotonic()
        recent = self.attempts.setdefault(address, deque())
        self.attempts.move_to_end(address)
        if len(self.attempts) > 1024:
            self.attempts.popitem(last=False)
        while recent and recent[0] <= now - 60:
            recent.popleft()
        if len(recent) >= 10:
            return False
        recent.append(now)
        return True

    def verify(self, username, password):
        # Unknown usernames incur the same password hashing work.
        stored, tenant = self.users.get(username, ("0" * 32 + ":" + "0" * 64, None))
        candidate = password_hash(password, stored.split(":")[0])
        return tenant if hmac.compare_digest(candidate, stored) else None

    def issue(self, tenant, username):
        token = secrets.token_urlsafe(32)
        self.tokens[token] = (tenant, time.monotonic() + LIFETIME, username, secrets.token_hex(16))
        if len(self.tokens) > 4096:
            self.tokens.popitem(last=False)
        return token

    def resolve(self, token):
        entry = self.tokens.get(token)
        if entry and entry[1] > time.monotonic():
            return entry[0]
        self.tokens.pop(token, None)
        return None


if __name__ == "__main__":
    password = getpass.getpass("New password (12-256 characters): ")
    if not 12 <= len(password) <= 256 or password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords must match and meet the length requirement.")
    print(password_hash(password))
