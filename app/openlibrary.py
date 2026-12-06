"""Open Library client: ISBN lookup, search, and public reading-log import."""
import asyncio
import html
import os
import re
import unicodedata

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


# Open Library format labels are free text. No label counts as physical: many real books have none.
NOT_PHYSICAL = re.compile(
    r"\b(audio\w*|e[- ]?audio\w*|cassettes?|mp3|cds?|cd-rom|compact dis[ck]s?|sound recording|audible|playaway|"
    r"daisy|dvd|e[- ]?books?|epub|kindle|electronic|digital|online|micro(form|film|fiche)s?)\b", re.I)
PRINT_LABEL = re.compile(r"paper ?back|hard ?cover|hard ?back|soft ?cover|binding|pocket|board book|turtleback", re.I)


# a disc packed with a print book does not make it an audiobook
PRINT_WITH_EXTRAS = re.compile(r"paper ?back|hard ?cover|hard ?back|soft ?cover|board book|^\s*book (and|with|\+)", re.I)


MATCH_FIELDS = ("title", "subtitle", "alternative_title", "author_name")
STOP_WORDS = {"the", "a", "an", "and", "of", "or", "not"}

# books about a book; shown only when the search asks for them
SECONDARY_TITLE = re.compile(
    r"^\s*summary\b|\bsummary (of|and|&)|\bstudy guide\b|\breading guide\b|\bwork ?book (for|on)\b|"
    r"\bconversation starters\b|\bkey takeaways\b|\b(trivia|quiz) (quiz|book)\b|\b(sparknotes|cliffs ?notes|classicnotes)\b",
    re.I)
SECONDARY_AUTHOR = re.compile(r"supersummary|sparknotes|cliffs ?notes|bookrags|instaread|quickread|gradesaver", re.I)
ASKS_FOR_SECONDARY = re.compile(
    r"\b(summary|guide|workbook|work book|trivia|quiz|sparknotes|cliffs ?notes|classicnotes)\b", re.I)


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


def is_physical(label: str | None) -> bool:
    label = label or ""
    return bool(PRINT_WITH_EXTRAS.search(label)) or not NOT_PHYSICAL.search(label)


def _isbn13s(edition: dict) -> list[str]:
    found = []
    for raw in (edition.get("isbn_13") or []) + (edition.get("isbn_10") or []):
        try:
            found.append(normalize_isbn(raw))
        except ISBNError:
            pass
    return found


def pick_edition(entries: list[dict], wanted: str | None = None) -> str | None:
    """ISBN-13 of the physical edition to add: `wanted` if it is one, else the best of them."""
    # one ISBN often sits on a paperback and an e-book record, and looking it up can return the e-book
    shared = {i for e in entries if not is_physical(e.get("physical_format")) for i in _isbn13s(e)}
    physical = [(e, [i for i in _isbn13s(e) if i not in shared])
                for e in entries if is_physical(e.get("physical_format"))]
    physical = [(e, isbns) for e, isbns in physical if isbns]
    if any(wanted in isbns for _, isbns in physical):
        return wanted

    def rank(item):
        e, isbns = item
        languages = [_key(lang.get("key")) for lang in e.get("languages") or []]
        return (
            0 if "eng" in languages else 1 if not languages else 2,
            # Open Library tags some foreign editions "eng"; the ISBN group says where it was registered
            0 if isbns[0].startswith(("9780", "9781", "9798")) else 1,
            0 if PRINT_LABEL.search(e.get("physical_format") or "") else 1,
            0 if any(isinstance(c, int) and c > 0 for c in e.get("covers") or []) else 1,
            -(_year(e.get("publish_date")) or 0),
        )

    return min(physical, key=rank)[1][0] if physical else None


def _words(text: str) -> list[str]:
    """Letters, digits and apostrophes, plus the vowel marks and joiners many scripts put inside a word."""
    text = unicodedata.normalize("NFC", text.lower())
    kept = "".join(c if c.isalnum() or c in "'’\u200c\u200d" or unicodedata.category(c)[0] == "M" else " " for c in text)
    return [w for w in (part.strip("'’") for part in kept.split()) if w]


def search_query(q: str) -> str:
    """Every word must be in a title (any edition's) or an author name. ISBNs and quoted searches go as typed."""
    q = q.replace("“", '"').replace("”", '"')  # phones type curly quotes
    if '"' in q or re.fullmatch(r"\d{9}[\dXx]|\d{13}", re.sub(r"[\s-]", "", q)):
        return q
    words = [w for w in _words(q) if w not in STOP_WORDS]
    if not words:
        return q
    return " AND ".join("(" + " OR ".join(f"{f}:({w})" for f in MATCH_FIELDS) + ")" for w in words)


def _is_secondary(doc: dict) -> bool:
    return bool(SECONDARY_TITLE.search(doc.get("title") or "")
                or any(SECONDARY_AUTHOR.search(a) for a in doc.get("author_name") or []))


SERIES_FIELDS = "series_key,series_name,series_position"


def _series_of(doc: dict) -> list[dict]:
    """A search doc's series; the three fields are parallel lists."""
    keys, names = doc.get("series_key") or [], doc.get("series_name") or []
    positions = doc.get("series_position") or []
    return [{"key": k, "name": names[i], "position": str(positions[i]) if len(positions) == len(keys) else None}
            for i, k in enumerate(keys) if i < len(names)]


def _authors(doc: dict) -> list[dict]:
    keys = doc.get("author_key") or []
    return [{"name": n, "key": keys[i] if i < len(keys) else None} for i, n in enumerate(doc.get("author_name") or [])]


def clean_description(raw) -> str | None:
    """Open Library descriptions carry Markdown links and source notes; return the readable text."""
    if isinstance(raw, dict):
        raw = raw.get("value")
    # anyone can edit a description: cap it, and keep every pattern from running across lines
    text = str(raw or "")[:20000].replace("\r\n", "\n")
    text = re.split(r"(?m)^[ \t]*-{5,}", text)[0]  # below the rule: "also contained in" and the like
    link = r"\((?:[^()\s]|\([^()\s]{0,200}\)){0,500}\)"  # an address, which may hold one pair of parentheses
    text = re.sub(r"\(\[source\](?:\[[^\]\n]{0,100}\]|" + link + r")\)", "", text)
    text = re.sub(r"(?m)^[ \t]*\[\d{1,4}\]:[ \t]*https?://\S+[ \t]*$", "", text)
    text = re.sub(r"\[([^\[\]\n]{1,300})\](?:" + link + r"|\[[^\[\]\n]{0,100}\])", r"\1", text)
    text = html.unescape(re.sub(r"</?[a-zA-Z][^<>\n]{0,200}>", " ", text)).replace("**", "")
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"(?<![ \t])[ \t]+$", "", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip() or None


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

    async def editions(self, work_key: str) -> list[dict]:
        data = await self._get(f"/works/{work_key}/editions.json", {"limit": 1000})
        return (data or {}).get("entries") or []

    async def _no_physical_edition(self, doc: dict) -> bool:
        labels = doc.get("format") or []
        if not labels or any(is_physical(f) for f in labels):
            return False
        # the search result only lists labels, so unlabelled editions have to be looked for
        try:
            entries = await self.editions(_key(doc.get("key")))
        except httpx.HTTPError:
            return False
        return bool(entries) and not any(is_physical(e.get("physical_format")) for e in entries)

    async def search(self, q: str, page: int = 1, limit: int = 20) -> dict:
        """One page of works: {"total": Open Library's count, "results": [...]}."""
        data = await self._get(
            "/search.json",
            {
                "q": search_query(q),
                "page": page,
                "limit": limit,
                "fields": "key,title,author_name,author_key,first_publish_year,isbn,cover_i,cover_edition_key,subject,format," + SERIES_FIELDS,
            },
        ) or {}
        docs = data.get("docs") or []
        if not ASKS_FOR_SECONDARY.search(q):
            docs = [d for d in docs if not _is_secondary(d)]
        hidden = await asyncio.gather(*(self._no_physical_edition(d) for d in docs))
        out = []
        for d, hide in zip(docs, hidden):
            if hide:
                continue
            isbns = [i for i in (d.get("isbn") or []) if len(i) == 13 and i.startswith(("978", "979"))]
            out.append({
                "ol_work_key": _key(d.get("key")),
                "ol_edition_key": d.get("cover_edition_key"),
                "title": d.get("title") or "Untitled",
                "authors": _authors(d),
                "series": _series_of(d),
                "first_publish_year": d.get("first_publish_year"),
                "isbn13": isbns[0] if isbns else None,
                "cover_url": _cover_id_url(d.get("cover_i")),
                "genre": pick_genre(d.get("subject")),
            })
        total = data.get("numFound")
        return {"total": total if isinstance(total, int) else len(out), "results": out}

    async def series_for(self, work_key: str) -> list[dict]:
        data = await self._get("/search.json", {"q": f"key:/works/{work_key}", "fields": SERIES_FIELDS}) or {}
        return [s for d in (data.get("docs") or [])[:1] for s in _series_of(d)]

    async def series(self, key: str) -> dict | None:
        """The works of one series in reading order, or None if there is nothing to show."""
        data = await self._get("/search.json", {
            "q": f"series_key:{key}", "limit": 200,
            "fields": "key,title,author_name,author_key,first_publish_year,cover_i,format," + SERIES_FIELDS}) or {}
        name, listed = None, []
        for d in data.get("docs") or []:
            entry = next((s for s in _series_of(d) if s["key"] == key), None)
            # a range or list of numbers ("1-7") is a box set
            if not entry or (entry["position"] is not None and not re.fullmatch(r"\d+(\.\d+)?", entry["position"])):
                continue
            name = name or entry["name"]
            listed.append((d, entry["position"]))
        hidden = await asyncio.gather(*(self._no_physical_edition(d) for d, _ in listed))
        books = [{
            "ol_work_key": _key(d.get("key")),
            "title": d.get("title") or "Untitled",
            "position": position,
            "first_publish_year": d.get("first_publish_year"),
            "authors": _authors(d),
            "cover_url": _cover_id_url(d.get("cover_i")),
        } for (d, position), hide in zip(listed, hidden) if not hide]
        books.sort(key=lambda b: (0, float(b["position"]), "") if b["position"] is not None
                   else (1, b["first_publish_year"] or 9999, b["title"]))
        return {"name": name, "books": books} if books else None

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

    async def about(self, work_key: str) -> str | None:
        w = await self._get(f"/works/{work_key}.json")
        return clean_description((w or {}).get("description"))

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
