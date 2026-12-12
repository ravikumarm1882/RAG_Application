"""Interactive one-time setup for the DocGems PostgreSQL runtime login."""
import getpass
import re
import sys
import warnings
from pathlib import Path

import certifi
import psycopg
from psycopg import pq

ROLE = "docgems_app"


def connection_options(host, username, ca):
    if not re.fullmatch(r"[a-z0-9-]+\.pooler\.supabase\.com", host):
        raise ValueError("Use the Supabase session pooler hostname only, without port or URI.")
    if not re.fullmatch(r"postgres\.[a-z0-9]+", username):
        raise ValueError("Use the session pooler username postgres.PROJECT_REF.")
    if not Path(ca).is_file():
        raise ValueError("Certificate bundle not found.")
    return dict(host=host, port=5432, dbname="postgres", sslmode="verify-full",
                sslrootcert=ca, connect_timeout=12, autocommit=True, prepare_threshold=None)


def check_role(db):
    row = db.execute("""
        SELECT current_user, rolcanlogin, rolinherit, rolsuper, rolcreatedb,
               rolcreaterole, rolreplication, rolbypassrls,
               pg_has_role(oid,'docgems_backend','USAGE'),
               has_schema_privilege(oid,'docgems','USAGE'),
               has_table_privilege(oid,'docgems.profiles','SELECT')
        FROM pg_roles WHERE rolname='docgems_app'
    """).fetchone()
    if row != ("postgres", True, True, False, False, False, False, False, True, True, True):
        raise ValueError("Role checks failed. Verify the migration and docgems_backend grant.")


def verify(db):
    if db.execute("SELECT current_user").fetchone()[0] != ROLE:
        raise ValueError("Unexpected runtime identity.")
    for name in ("profiles", "sessions", "audit_logs"):
        db.execute(f"SELECT 1 FROM docgems.{name} LIMIT 0")


def main():
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError("Run this utility directly in an interactive terminal.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    if pq.version() < 170000 or not hasattr(pq.PGconn, "change_password"):
        raise ValueError("Use the project virtual environment with psycopg 3.3 and libpq 17+.")
    host = input("Session pooler host: ").strip().lower()
    user = input("Session pooler user (postgres.PROJECT_REF): ").strip()
    ca = input("CA certificate path (Enter for public CA bundle): ").strip().strip('"')
    options = connection_options(host, user, ca or certifi.where())
    admin = getpass.getpass("Current postgres database password: ")
    if not admin:
        raise ValueError("Current database password is required.")
    with psycopg.connect(**options, user=user, password=admin) as db:
        check_role(db)
        print("Verified database connection and role permissions.")
        password = getpass.getpass("New docgems_app password (at least 20 characters): ")
        if len(password) < 20 or password == admin or not password.strip() or "\x00" in password:
            raise ValueError("Choose a distinct password of at least 20 characters.")
        if password != getpass.getpass("Repeat new password: "):
            raise ValueError("Passwords did not match. No change made.")
        if input(f"Type SET to replace only {ROLE}'s password for {user} at {host}: ") != "SET":
            print("Cancelled. No change made.")
            return
        db.execute("SET password_encryption = 'scram-sha-256'")
        db.pgconn.change_password(ROLE.encode(), password.encode("utf-8"))
    print("Password changed. Checking a new connection...")
    runtime = ROLE + "." + user.split(".", 1)[1]
    with psycopg.connect(**options, user=runtime, password=password) as db:
        verify(db)
    print("Success: docgems_app login and access to all three tables verified.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        sys.exit("Stopped. Use a terminal that supports hidden input.")
    except ValueError as error:
        sys.exit(str(error))
    except psycopg.Error as error:
        # Avoid exposing connection strings, raw database errors or password hashes.
        reason = "Check host, project reference, database password and role permissions."
        if "certificate" in str(error).lower():
            reason = "TLS verification failed. Check the pooler host and trusted CA bundle."
        sys.exit(f"Database operation failed ({error.sqlstate or 'connection'}). {reason}")
