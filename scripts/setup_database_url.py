"""Verify and save a session pooler connection without displaying credentials."""
import getpass
import re
import sys
import warnings
from pathlib import Path
from urllib.parse import quote, urlencode

import psycopg
from dotenv import dotenv_values
from setup_db_password import ROLE, connection_options, verify


def configure(root):
    env = root / ".env"
    settings = dotenv_values(env, interpolate=False)
    project = re.fullmatch(r"https://([a-z0-9]+)\.supabase\.co/?", settings.get("SUPABASE_URL") or "")
    if not project:
        raise ValueError("Check SUPABASE_URL in .env.")
    if "DATABASE_URL" in settings:
        raise ValueError("DATABASE_URL already exists. No changes made.")
    ref = project[1]
    host = input("Session pooler host only (no port): ").strip().lower()
    ca = (root / ".rag/certs/supabase.crt").resolve().as_posix()
    connection_options(host, "postgres." + ref, ca)
    password = getpass.getpass("Newly configured docgems_app password: ")
    if not password:
        raise ValueError("A password is required.")
    query = urlencode({"sslmode": "verify-full", "sslrootcert": ca}, quote_via=quote)
    uri = f"postgresql://{ROLE}.{ref}:{quote(password, safe='')}@{host}:5432/postgres?{query}"
    with psycopg.connect(uri, connect_timeout=12, prepare_threshold=None) as db:
        verify(db)
    with env.open("a", encoding="utf-8") as f:
        f.write(f"\nDATABASE_URL='{uri}'\n")
    print("Database verified. DATABASE_URL saved to .env.")


if __name__ == "__main__":
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        sys.exit("Use the interactive VS Code terminal.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    try:
        configure(Path(__file__).resolve().parents[1])
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        sys.exit("Stopped. Hidden terminal input is required.")
    except psycopg.Error:
        sys.exit("Connection or permission check failed. Check host, certificate and app password.")
    except ValueError as exc:
        sys.exit(str(exc))
    except OSError:
        sys.exit("Check the local .env and certificate file permissions.")
