"""SQLite storage for Book Keeper.

Schema matches the mockup: book data (books, authors, genres) comes from
Open Library; reading data (library, bookmarks) is yours.
"""
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

DB_PATH = os.environ.get("BOOKKEEPER_DB", "/data/bookkeeper.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id              INTEGER PRIMARY KEY,
    isbn13          TEXT UNIQUE,
    isbn10          TEXT,
    ol_edition_key  TEXT UNIQUE,
    ol_work_key     TEXT,
    title           TEXT NOT NULL,
    subtitle        TEXT,
    publisher       TEXT,
    publish_year    INTEGER,
    page_count      INTEGER,
    format          TEXT,
    cover_url       TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
CREATE INDEX IF NOT EXISTS idx_books_work ON books(ol_work_key);

CREATE TABLE IF NOT EXISTS authors (
    id              INTEGER PRIMARY KEY,
    ol_author_key   TEXT UNIQUE,
    name            TEXT NOT NULL,
    sort_name       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_authors_sort ON authors(sort_name);

CREATE TABLE IF NOT EXISTS book_authors (
    book_id   INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    author_id INTEGER NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
    position  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (book_id, author_id)
);

CREATE TABLE IF NOT EXISTS genres (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL UNIQUE COLLATE NOCASE,
    source TEXT NOT NULL DEFAULT 'user' CHECK (source IN ('openlibrary', 'user'))
);

CREATE TABLE IF NOT EXISTS book_genres (
    book_id  INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    genre_id INTEGER NOT NULL REFERENCES genres(id) ON DELETE CASCADE,
    PRIMARY KEY (book_id, genre_id)
);

CREATE TABLE IF NOT EXISTS library (
    id          INTEGER PRIMARY KEY,
    book_id     INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    status      TEXT NOT NULL DEFAULT 'to_read' CHECK (status IN ('to_read', 'reading', 'finished')),
    acquired_on TEXT NOT NULL DEFAULT (date('now', 'localtime')),
    added_via   TEXT NOT NULL DEFAULT 'manual',
    started_on  TEXT,
    finished_on TEXT,
    rating      INTEGER CHECK (rating BETWEEN 1 AND 5),
    notes       TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_library_status ON library(status, acquired_on);

CREATE TABLE IF NOT EXISTS bookmarks (
    id          INTEGER PRIMARY KEY,
    library_id  INTEGER NOT NULL REFERENCES library(id) ON DELETE CASCADE,
    page        INTEGER,
    chapter     TEXT,
    percent     REAL,
    note        TEXT,
    is_current  INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_bookmarks_lib ON bookmarks(library_id, created_at);

CREATE TABLE IF NOT EXISTS import_jobs (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,
    input       TEXT,
    result      TEXT NOT NULL CHECK (result IN ('found', 'not_found', 'duplicate', 'error')),
    book_id     INTEGER REFERENCES books(id) ON DELETE SET NULL,
    detail      TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
"""

STATUSES = ("to_read", "reading", "finished")


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or DB_PATH
    if path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


@contextmanager
def tx(conn: sqlite3.Connection):
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def today() -> str:
    return date.today().isoformat()


def sort_name(name: str) -> str:
    """'Andy Weir' -> 'Weir, Andy'. Leaves 'Weir, Andy' and single names alone."""
    name = " ".join(name.split())
    if "," in name or " " not in name:
        return name
    suffixes = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv"}
    parts = name.split(" ")
    suffix = ""
    if parts[-1].lower() in suffixes and len(parts) > 2:
        suffix = ", " + parts.pop()
    return f"{parts[-1]}, {' '.join(parts[:-1])}{suffix}"


def title_key(title: str) -> str:
    return re.sub(r"^(the|a|an)\s+", "", (title or "").strip(), flags=re.I).lower()


# ---------- writes ----------

def find_existing_book(conn, isbn13=None, edition_key=None, work_key=None):
    """Return a books.id already held for this ISBN / edition / work, if any."""
    if isbn13:
        row = conn.execute("SELECT id FROM books WHERE isbn13 = ?", (isbn13,)).fetchone()
        if row:
            return row["id"]
    if edition_key:
        row = conn.execute("SELECT id FROM books WHERE ol_edition_key = ?", (edition_key,)).fetchone()
        if row:
            return row["id"]
    if work_key:
        row = conn.execute("SELECT id FROM books WHERE ol_work_key = ?", (work_key,)).fetchone()
        if row:
            return row["id"]
    return None


def find_by_title_author(conn, title, author):
    """Fallback match for books added by hand (no Open Library keys)."""
    if not title:
        return None
    rows = conn.execute(
        """SELECT b.id, b.title, (SELECT a.name FROM book_authors ba JOIN authors a ON a.id = ba.author_id
                  WHERE ba.book_id = b.id ORDER BY ba.position LIMIT 1) AS author FROM books b""").fetchall()
    for r in rows:
        if title_key(r["title"]) == title_key(title) and (r["author"] or "").lower() == (author or "").lower():
            return r["id"]
    return None


def find_authorless_by_title(conn, title):
    """A book added by hand with no author can only be matched on its title."""
    rows = conn.execute("""SELECT id, title FROM books b
        WHERE NOT EXISTS (SELECT 1 FROM book_authors ba WHERE ba.book_id = b.id)""").fetchall()
    return next((r["id"] for r in rows if title_key(r["title"]) == title_key(title)), None)


def owned_library_id(conn, book_id):
    row = conn.execute("SELECT id FROM library WHERE book_id = ? ORDER BY id LIMIT 1", (book_id,)).fetchone()
    return row["id"] if row else None


def upsert_author(conn, name: str, key: str | None) -> int:
    if key:
        row = conn.execute("SELECT id FROM authors WHERE ol_author_key = ?", (key,)).fetchone()
        if row:
            return row["id"]
    row = conn.execute("SELECT id FROM authors WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
    if row:
        if key:
            conn.execute("UPDATE authors SET ol_author_key = COALESCE(ol_author_key, ?) WHERE id = ?", (key, row["id"]))
        return row["id"]
    cur = conn.execute(
        "INSERT INTO authors (ol_author_key, name, sort_name) VALUES (?, ?, ?)", (key, name, sort_name(name))
    )
    return cur.lastrowid


def upsert_genre(conn, name: str, source: str = "user") -> int:
    name = name.strip()
    row = conn.execute("SELECT id FROM genres WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    return conn.execute("INSERT INTO genres (name, source) VALUES (?, ?)", (name, source)).lastrowid


def set_genre(conn, book_id: int, genre: str | None, source: str = "user") -> None:
    conn.execute("DELETE FROM book_genres WHERE book_id = ?", (book_id,))
    if genre and genre.strip():
        gid = upsert_genre(conn, genre, source)
        conn.execute("INSERT OR IGNORE INTO book_genres (book_id, genre_id) VALUES (?, ?)", (book_id, gid))


def insert_book(conn, meta: dict) -> int:
    """meta: keys from openlibrary.py (title, authors=[{name,key}], genre, ...)."""
    cur = conn.execute(
        """INSERT INTO books (isbn13, isbn10, ol_edition_key, ol_work_key, title, subtitle, publisher,
                              publish_year, page_count, format, cover_url)
           VALUES (:isbn13, :isbn10, :ol_edition_key, :ol_work_key, :title, :subtitle, :publisher,
                   :publish_year, :page_count, :format, :cover_url)""",
        {k: meta.get(k) for k in (
            "isbn13", "isbn10", "ol_edition_key", "ol_work_key", "title", "subtitle", "publisher",
            "publish_year", "page_count", "format", "cover_url")},
    )
    book_id = cur.lastrowid
    for pos, a in enumerate(meta.get("authors") or []):
        if a.get("name"):
            aid = upsert_author(conn, a["name"], a.get("key"))
            conn.execute(
                "INSERT OR IGNORE INTO book_authors (book_id, author_id, position) VALUES (?, ?, ?)",
                (book_id, aid, pos),
            )
    set_genre(conn, book_id, meta.get("genre"), "openlibrary")
    return book_id


def add_to_library(conn, book_id: int, status: str = "to_read", added_via: str = "manual") -> int:
    if status not in STATUSES:
        raise ValueError(f"bad status {status!r}")
    started = today() if status in ("reading", "finished") else None
    finished = today() if status == "finished" else None
    cur = conn.execute(
        "INSERT INTO library (book_id, status, added_via, started_on, finished_on) VALUES (?, ?, ?, ?, ?)",
        (book_id, status, added_via, started, finished),
    )
    return cur.lastrowid


def set_status(conn, lib_id: int, status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"bad status {status!r}")
    row = conn.execute("SELECT started_on FROM library WHERE id = ?", (lib_id,)).fetchone()
    if not row:
        raise KeyError(lib_id)
    started = row["started_on"]
    if status == "to_read":
        conn.execute("UPDATE library SET status = ?, finished_on = NULL WHERE id = ?", (status, lib_id))
    elif status == "reading":
        conn.execute(
            "UPDATE library SET status = ?, started_on = ?, finished_on = NULL WHERE id = ?",
            (status, started or today(), lib_id),
        )
    else:
        conn.execute(
            "UPDATE library SET status = ?, started_on = ?, finished_on = ? WHERE id = ?",
            (status, started or today(), today(), lib_id),
        )
        conn.execute("UPDATE bookmarks SET is_current = 0 WHERE library_id = ?", (lib_id,))


def add_bookmark(conn, lib_id: int, page=None, chapter=None, note=None) -> int:
    row = conn.execute(
        "SELECT l.status, b.page_count FROM library l JOIN books b ON b.id = l.book_id WHERE l.id = ?", (lib_id,)
    ).fetchone()
    if not row:
        raise KeyError(lib_id)
    percent = None
    if page and row["page_count"]:
        percent = round(min(100.0, 100.0 * int(page) / int(row["page_count"])), 1)
    conn.execute("UPDATE bookmarks SET is_current = 0 WHERE library_id = ?", (lib_id,))
    cur = conn.execute(
        "INSERT INTO bookmarks (library_id, page, chapter, percent, note, is_current) VALUES (?, ?, ?, ?, ?, 1)",
        (lib_id, page, chapter or None, percent, note or None),
    )
    if row["status"] == "to_read":
        set_status(conn, lib_id, "reading")
    return cur.lastrowid


def delete_from_library(conn, lib_id: int) -> None:
    row = conn.execute("SELECT book_id FROM library WHERE id = ?", (lib_id,)).fetchone()
    if not row:
        raise KeyError(lib_id)
    conn.execute("DELETE FROM library WHERE id = ?", (lib_id,))
    still = conn.execute("SELECT 1 FROM library WHERE book_id = ?", (row["book_id"],)).fetchone()
    if not still:
        conn.execute("DELETE FROM books WHERE id = ?", (row["book_id"],))


def log_import(conn, source, input_, result, book_id=None, detail=None):
    conn.execute(
        "INSERT INTO import_jobs (source, input, result, book_id, detail) VALUES (?, ?, ?, ?, ?)",
        (source, input_, result, book_id, detail),
    )


# ---------- reads ----------

LIST_SQL = """
SELECT l.id, l.status, l.acquired_on, l.added_via, l.started_on, l.finished_on, l.rating, l.notes, l.created_at,
       b.id AS book_id, b.isbn13, b.isbn10, b.ol_edition_key, b.ol_work_key, b.title, b.subtitle, b.publisher,
       b.publish_year, b.page_count, b.format, b.cover_url,
       (SELECT group_concat(a.name, ', ') FROM (SELECT a.name FROM book_authors ba JOIN authors a ON a.id = ba.author_id
            WHERE ba.book_id = b.id ORDER BY ba.position) a) AS author,
       (SELECT a.sort_name FROM book_authors ba JOIN authors a ON a.id = ba.author_id
            WHERE ba.book_id = b.id ORDER BY ba.position LIMIT 1) AS author_sort,
       (SELECT min(g.name) FROM book_genres bg JOIN genres g ON g.id = bg.genre_id WHERE bg.book_id = b.id) AS genre,
       bm.page AS bm_page, bm.chapter AS bm_chapter, bm.percent AS bm_percent, bm.note AS bm_note,
       bm.created_at AS bm_created_at
FROM library l
JOIN books b ON b.id = l.book_id
LEFT JOIN bookmarks bm ON bm.library_id = l.id AND bm.is_current = 1
"""


def _shape(row: sqlite3.Row) -> dict:
    d = dict(row)
    bm = None
    if d.get("bm_created_at"):
        bm = {
            "page": d["bm_page"], "chapter": d["bm_chapter"], "percent": d["bm_percent"],
            "note": d["bm_note"], "created_at": d["bm_created_at"],
        }
    for k in ("bm_page", "bm_chapter", "bm_percent", "bm_note", "bm_created_at"):
        d.pop(k, None)
    d["bookmark"] = bm
    d["author"] = d.get("author") or "Unknown author"
    d["genre"] = d.get("genre") or "Uncategorized"
    return d


def list_books(conn, status=None, sort="title", direction="asc", q=None) -> list[dict]:
    rows = [_shape(r) for r in conn.execute(LIST_SQL).fetchall()]
    if status in STATUSES:
        rows = [r for r in rows if r["status"] == status]
    if q:
        needle = q.lower().strip()
        digits = re.sub(r"[^0-9Xx]", "", q)
        rows = [
            r for r in rows
            if needle in (r["title"] or "").lower()
            or needle in (r["author"] or "").lower()
            or needle in (r["genre"] or "").lower()
            or (digits and len(digits) >= 4 and (digits in (r["isbn13"] or "") or digits in (r["isbn10"] or "")))
        ]
    keys = {
        "title": lambda r: (title_key(r["title"]),),
        "author": lambda r: ((r["author_sort"] or "~").lower(), title_key(r["title"])),
        "genre": lambda r: (r["genre"].lower(), title_key(r["title"])),
        "added": lambda r: (r["acquired_on"] or "", r["created_at"] or ""),
        "finished": lambda r: (r["finished_on"] or "", title_key(r["title"])),
    }
    rows.sort(key=keys.get(sort, keys["title"]), reverse=(direction == "desc"))
    return rows


def get_book(conn, lib_id: int) -> dict | None:
    row = conn.execute(LIST_SQL + " WHERE l.id = ?", (lib_id,)).fetchone()
    if not row:
        return None
    d = _shape(row)
    d["history"] = [
        dict(r) for r in conn.execute(
            "SELECT id, page, chapter, percent, note, is_current, created_at FROM bookmarks "
            "WHERE library_id = ? ORDER BY created_at DESC, id DESC LIMIT 50", (lib_id,)
        ).fetchall()
    ]
    return d


def stats(conn) -> dict:
    out = {"total": 0, "to_read": 0, "reading": 0, "finished": 0}
    for r in conn.execute("SELECT status, count(*) AS n FROM library GROUP BY status"):
        out[r["status"]] = r["n"]
        out["total"] += r["n"]
    return out


def genre_names(conn) -> list[str]:
    return [r["name"] for r in conn.execute("SELECT name FROM genres ORDER BY name COLLATE NOCASE")]


def now_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
