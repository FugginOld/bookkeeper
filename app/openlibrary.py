"""Open Library client: ISBN lookup, search, and public reading-log import."""
import asyncio
import os
import re

import httpx

BASE = "https://openlibrary.org"
COVERS = "https://covers.openlibrary.org"
CONTACT = os.environ.get("OL_CONTACT", "")
USER_AGENT = f"BookKeeper/1.0 (self-hosted personal library{'; ' + CONTACT if CONTACT else ''})"

SHELVES = {
    "want-to-read": "to_read",
    "currently-reading": "reading",
    "already-read": "finished",
}

# First match wins, so more specific genres come before broad ones.
GENRE_RULES = [
    ("Science fiction", ("science fiction", "sci-fi", "space opera", "dystopia")),
    ("Fantasy", ("fantasy", "magic", "dragons")),
    ("Horror", ("horror",)),
    ("Mystery", ("mystery", "detective")),
    ("Thriller", ("thriller", "suspense")),
    ("Romance", ("romance", "love stories")),
    ("Historical fiction", ("historical fiction", "fiction, historical")),
    ("Graphic novel", ("graphic novel", "comic")),
    ("Young adult", ("young adult",)),
    ("Children's", ("juvenile", "children's")),
    ("Poetry", ("poetry", "poems")),
    ("True crime", ("true crime",)),
    ("Memoir", ("memoir", "autobiograph")),
    ("Biography", ("biography",)),
    ("Self-help", ("self-help", "self-actualization", "habit", "personal development", "success")),
    ("Business", ("business", "economics", "management", "finance", "leadership")),
    ("Psychology", ("psychology",)),
    ("Philosophy", ("philosophy",)),
    ("Religion", ("religion", "christian", "bible", "spiritual")),
    ("Politics", ("politic", "government")),
    ("Technology", ("computer", "programming", "software", "technology")),
    ("Science", ("science", "physics", "biology", "astronomy", "chemistry", "evolution")),
    ("Health", ("health", "fitness", "nutrition")),
    ("Cooking", ("cooking", "recipes", "cookbook")),
    ("Travel", ("travel",)),
    ("Humor", ("humor", "humour")),
    ("History", ("history",)),
    ("Fiction", ("fiction", "novel")),
]


class ISBNError(ValueError):
    pass


def normalize_isbn(raw: str) -> str:
    """Return a valid ISBN-13 from ISBN-10/13 text (dashes/spaces ok). Raises ISBNError."""
    s = re.sub(r"[^0-9Xx]", "", raw or "").upper()
    if len(s) == 10:
        if not re.fullmatch(r"\d{9}[\dX]", s):
            raise ISBNError("ISBN-10 must be 9 digits plus a digit or X")
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(s))
        if total % 11:
            raise ISBNError("ISBN-10 check digit doesn't match")
        core = "978" + s[:9]
        return core + _isbn13_check(core)
    if len(s) == 13 and s.isdigit():
        if not s.startswith(("978", "979")):
            raise ISBNError("Not a book barcode (ISBNs start with 978 or 979)")
        if _isbn13_check(s[:12]) != s[12]:
            raise ISBNError("ISBN-13 check digit doesn't match")
        return s
    raise ISBNError("An ISBN has 10 or 13 digits")


def _isbn13_check(first12: str) -> str:
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(first12))
    return str((10 - total % 10) % 10)


def isbn13_to_10(isbn13: str) -> str | None:
    if not isbn13.startswith("978"):
        return None
    core = isbn13[3:12]
    total = sum((10 - i) * int(c) for i, c in enumerate(core))
    check = (11 - total % 11) % 11
    return core + ("X" if check == 10 else str(check))


def pick_genre(subjects) -> str | None:
    subs = [str(s).lower() for s in (subjects or [])][:60]
    for genre, keys in GENRE_RULES:
        for s in subs:
            if any(k in s for k in keys):
                return genre
    return None


def _year(text) -> int | None:
    m = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", str(text or ""))
    return int(m.group(1)) if m else None


def _cover_id_url(cover_id) -> str | None:
    try:
        cid = int(cover_id)
    except (TypeError, ValueError):
        return None
    return f"{COVERS}/b/id/{cid}-M.jpg" if cid > 0 else None


def _key(path: str | None) -> str | None:
    """'/works/OL1W' -> 'OL1W'."""
    return path.rstrip("/").split("/")[-1] if path else None


class OpenLibrary:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(
            base_url=BASE,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=httpx.Timeout(20.0),
            follow_redirects=True,
        )

    async def close(self):
        await self.client.aclose()

    async def _get(self, path: str, params: dict | None = None):
        r = await self.client.get(path, params=params)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    async def _author_names(self, keys: list[str]) -> list[dict]:
        async def one(k):
            data = await self._get(f"/authors/{k}.json")
            name = (data or {}).get("name") or (data or {}).get("personal_name")
            return {"key": k, "name": name} if name else None

        found = await asyncio.gather(*(one(k) for k in keys[:5]), return_exceptions=True)
        return [a for a in found if isinstance(a, dict)]

    async def lookup_isbn(self, isbn13: str) -> dict | None:
        """Full edition metadata for one ISBN, or None if Open Library doesn't have it."""
        ed = await self._get(f"/isbn/{isbn13}.json")
        if not ed:
            return None
        work_key = _key((ed.get("works") or [{}])[0].get("key"))
        work = await self._get(f"/works/{work_key}.json") if work_key else None
        work = work or {}

        author_keys = [_key(a.get("key")) for a in ed.get("authors") or [] if a.get("key")]
        if not author_keys:
            author_keys = [
                _key((a.get("author") or {}).get("key"))
                for a in work.get("authors") or []
                if (a.get("author") or {}).get("key")
            ]
        authors = await self._author_names([k for k in author_keys if k])
        if not authors and ed.get("by_statement"):
            authors = [{"key": None, "name": ed["by_statement"].strip(" .")}]

        subjects = (work.get("subjects") or []) + (ed.get("subjects") or [])
        covers = [c for c in (ed.get("covers") or []) if isinstance(c, int) and c > 0]
        isbn10s = ed.get("isbn_10") or []
        return {
            "isbn13": isbn13,
            "isbn10": isbn10s[0] if isbn10s else isbn13_to_10(isbn13),
            "ol_edition_key": _key(ed.get("key")),
            "ol_work_key": work_key,
            "title": ed.get("title") or work.get("title") or "Untitled",
            "subtitle": ed.get("subtitle") or work.get("subtitle"),
            "publisher": (ed.get("publishers") or [None])[0],
            "publish_year": _year(ed.get("publish_date")),
            "first_publish_year": _year(work.get("first_publish_date")),
            "page_count": ed.get("number_of_pages"),
            "format": ed.get("physical_format"),
            "cover_url": _cover_id_url(covers[0]) if covers else None,
            "authors": authors,
            "genre": pick_genre(subjects),
            "subjects": [str(s) for s in subjects[:8]],
        }

    async def search(self, q: str, limit: int = 20) -> list[dict]:
        data = await self._get(
            "/search.json",
            {
                "q": q,
                "limit": limit,
                "fields": "key,title,author_name,author_key,first_publish_year,isbn,cover_i,cover_edition_key,subject",
            },
        ) or {}
        out = []
        for d in data.get("docs") or []:
            isbns = [i for i in (d.get("isbn") or []) if len(i) == 13 and i.startswith(("978", "979"))]
            names = d.get("author_name") or []
            keys = d.get("author_key") or []
            out.append({
                "ol_work_key": _key(d.get("key")),
                "ol_edition_key": d.get("cover_edition_key"),
                "title": d.get("title") or "Untitled",
                "authors": [{"name": n, "key": keys[i] if i < len(keys) else None} for i, n in enumerate(names)],
                "first_publish_year": d.get("first_publish_year"),
                "isbn13": isbns[0] if isbns else None,
                "cover_url": _cover_id_url(d.get("cover_i")),
                "genre": pick_genre(d.get("subject")),
            })
        return out

    async def work(self, work_key: str) -> dict | None:
        """Metadata for a work when no ISBN is known (e.g. from a reading log)."""
        w = await self._get(f"/works/{work_key}.json")
        if not w:
            return None
        keys = [_key((a.get("author") or {}).get("key")) for a in w.get("authors") or []]
        authors = await self._author_names([k for k in keys if k])
        covers = [c for c in (w.get("covers") or []) if isinstance(c, int) and c > 0]
        return {
            "ol_work_key": work_key,
            "title": w.get("title") or "Untitled",
            "subtitle": w.get("subtitle"),
            "publish_year": _year(w.get("first_publish_date")),
            "cover_url": _cover_id_url(covers[0]) if covers else None,
            "authors": authors,
            "genre": pick_genre(w.get("subjects")),
        }

    async def work_genre(self, work_key: str) -> str | None:
        w = await self._get(f"/works/{work_key}.json")
        return pick_genre((w or {}).get("subjects"))

    async def reading_log(self, username: str, shelf: str, max_pages: int = 50) -> list[dict]:
        """All entries on one public shelf. Raises LookupError if the user/shelf isn't public."""
        if shelf not in SHELVES:
            raise ValueError(f"unknown shelf {shelf!r}")
        user = re.sub(r"[^A-Za-z0-9_.\-]", "", username)
        entries = []
        for page in range(1, max_pages + 1):
            data = await self._get(f"/people/{user}/books/{shelf}.json", {"page": page})
            if data is None:
                raise LookupError(f"Open Library user '{user}' not found or reading log is private")
            batch = data.get("reading_log_entries") or []
            if not batch:
                break
            for e in batch:
                w = e.get("work") or {}
                names = w.get("author_names") or []
                keys = w.get("author_keys") or []
                ed_key = _key(e.get("logged_edition")) or w.get("cover_edition_key")
                entries.append({
                    "ol_work_key": _key(w.get("key")),
                    "ol_edition_key": ed_key,
                    "title": w.get("title") or "Untitled",
                    "authors": [{"name": n, "key": _key(keys[i]) if i < len(keys) else None}
                                for i, n in enumerate(names)],
                    "publish_year": w.get("first_publish_year"),
                    "cover_url": _cover_id_url(w.get("cover_id")),
                    "logged_date": e.get("logged_date"),
                })
            found = data.get("numFound")
            if isinstance(found, int) and len(entries) >= found:
                break
        return entries
