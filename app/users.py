"""Accounts, sessions and the sign-in limit. Each account has its own library file.

On the server:  python -m app.users add <name>  |  python -m app.users password <name>
"""
import argparse
import getpass
import hashlib
import hmac
import os
import secrets
import sqlite3
import sys
import threading
import time

from . import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id       INTEGER PRIMARY KEY,
    name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password TEXT NOT NULL,
    library  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at REAL NOT NULL
);
"""

SESSION_SECONDS = 90 * 86400
MIN_PASSWORD = 8


def library_path(file_name: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(db.DB_PATH)), file_name)


def connect() -> sqlite3.Connection:
    conn = db.connect(library_path("users.db"))
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def _hash(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"The password needs at least {MIN_PASSWORD} characters.")
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def count(conn) -> int:
    return conn.execute("SELECT count(*) FROM users").fetchone()[0]


def add_user(conn, name: str, password: str, first_only: bool = False) -> int:
    name = name.strip()
    if not 1 <= len(name) <= 64:
        raise ValueError("The name needs 1 to 64 characters.")
    stored = _hash(password)
    try:
        with conn:
            uid = conn.execute("INSERT INTO users (name, password, library) VALUES (?, ?, '')",
                               (name, stored)).lastrowid
            # the insert holds the write lock, so this also catches the console command in its own process
            if first_only and count(conn) != 1:
                raise SetupClosed(ALREADY_SET_UP)
            # the first account takes over the library that existed before accounts did
            library = os.path.basename(db.DB_PATH) if count(conn) == 1 else f"library-{uid}.db"
            conn.execute("UPDATE users SET library = ? WHERE id = ?", (library, uid))
    except sqlite3.IntegrityError:
        raise ValueError(f"There is already an account called {name}.")
    return uid


_first = threading.Lock()

ALREADY_SET_UP = "There is already an account. Reload to sign in."
USE_CONSOLE = "This library already has books. Create the account from the server console; see the README."


class SetupClosed(Exception):
    """The web page may not create the first account; the message says why."""


def library_has_books() -> bool:
    """Whether the library the first account would take over already holds anything."""
    path = library_path(os.path.basename(db.DB_PATH))
    if not os.path.exists(path):
        return False
    conn = db.connect(path)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'library'").fetchone():
            return False
        return conn.execute("SELECT 1 FROM library LIMIT 1").fetchone() is not None
    finally:
        conn.close()


def add_first_user(conn, name: str, password: str) -> int:
    """For the setup screen: only while there are no accounts and no books to hand over."""
    with _first:
        if count(conn):
            raise SetupClosed(ALREADY_SET_UP)
        if library_has_books():
            raise SetupClosed(USE_CONSOLE)
        return add_user(conn, name, password, first_only=True)


def set_password(conn, name: str, password: str) -> None:
    row = conn.execute("SELECT id FROM users WHERE name = ?", (name.strip(),)).fetchone()
    if not row:
        raise KeyError(name)
    stored = _hash(password)
    with conn:
        conn.execute("UPDATE users SET password = ? WHERE id = ?", (stored, row["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],))


def verify(conn, name: str, password: str) -> int | None:
    row = conn.execute("SELECT id, password FROM users WHERE name = ?", (name.strip(),)).fetchone()
    # unknown names are hashed too, so response time does not reveal which names exist
    salt, want = row["password"].split("$") if row else ("00" * 16, "")
    got = _scrypt(password, bytes.fromhex(salt)).hex()
    return row["id"] if hmac.compare_digest(got, want) else None


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                     (_token_hash(token), user_id, now + SESSION_SECONDS))
    return token


def session_user(conn, token: str | None) -> sqlite3.Row | None:
    if not token:
        return None
    return conn.execute(
        "SELECT u.id, u.name, u.library FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?", (_token_hash(token), time.time())).fetchone()


def delete_session(conn, token: str) -> None:
    with conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


class Throttle:
    """Five attempts per name, then blocked for five minutes. Held in memory."""

    LIMIT = 5
    WINDOW = 300

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._tries: dict[str, tuple[int, float]] = {}  # name -> (attempts, last counted at)

    def allow(self, name: str) -> bool:
        """Count the attempt before the password is checked, so parallel guesses cannot slip past."""
        key = name.strip().lower()
        with self._lock:
            now = self._clock()
            self._tries = {k: v for k, v in self._tries.items() if now - v[1] < self.WINDOW}
            attempts = self._tries.get(key, (0, now))[0]
            if attempts >= self.LIMIT:
                return False
            self._tries[key] = (attempts + 1, now)
            return True

    def reset(self, name: str) -> None:
        with self._lock:
            self._tries.pop(name.strip().lower(), None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.users", description="Manage Book Keeper accounts.")
    parser.add_argument("command", choices=("add", "password"))
    parser.add_argument("name")
    args = parser.parse_args(argv)
    password = getpass.getpass("Password: ")
    if getpass.getpass("Again: ") != password:
        print("The passwords don't match.", file=sys.stderr)
        return 1
    conn = connect()
    try:
        (add_user if args.command == "add" else set_password)(conn, args.name, password)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    except KeyError:
        print(f"There is no account called {args.name}.", file=sys.stderr)
        return 1
    finally:
        conn.close()
    print("Account added." if args.command == "add" else "Password changed; signed out everywhere.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
