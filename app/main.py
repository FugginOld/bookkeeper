"""Book Keeper — a self-hosted personal library backed by Open Library."""
import asyncio
import csv
import io
import mimetypes
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db, users
from .openlibrary import SHELVES, ISBNError, OpenLibrary, is_physical, normalize_isbn, pick_edition

STATIC = Path(__file__).parent / "static"
mimetypes.add_type("application/manifest+json", ".webmanifest")

COOKIE = "bk_session"
PUBLIC_API = ("/api/health", "/api/login", "/api/setup")
SIGN_IN = "Sign in to see your library."
NO_ACCOUNTS = "No accounts yet."


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "users"):
        app.state.users = users.connect()
        app.state.libraries = {}
        app.state.throttle = users.Throttle()
    if not hasattr(app.state, "ol"):
        app.state.ol = OpenLibrary()
    yield
    await app.state.ol.close()
    for c in (app.state.users, *app.state.libraries.values()):
        c.close()


app = FastAPI(title="Book Keeper", lifespan=lifespan)


def _signed_out(accounts) -> dict:
    if users.count(accounts):
        return {"detail": SIGN_IN}
    if users.library_has_books():
        return {"detail": users.USE_CONSOLE}
    return {"detail": NO_ACCOUNTS, "setup": True}  # setup: the page offers to create one


@app.middleware("http")
async def require_sign_in(request: Request, call_next):
    path = request.scope["path"]  # what the router matches; request.url is built from the Host header
    if not path.startswith("/api/"):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-cache"  # recheck every time, so an upgrade is picked up
        return response
    user = None
    if path not in PUBLIC_API:
        user = users.session_user(request.app.state.users, request.cookies.get(COOKIE))
    if user or path in PUBLIC_API:
        request.state.user = user
        response = await call_next(request)
    else:
        response = JSONResponse(status_code=401, content=_signed_out(request.app.state.users))
    response.headers["Cache-Control"] = "no-store"  # a proxy must never replay one account's data to another
    return response


_open_library = threading.Lock()


def conn(request: Request):
    """The signed-in account's library. The only place a library file is chosen."""
    name = request.state.user["library"]
    libraries = request.app.state.libraries
    if name not in libraries:
        # a page sends several requests at once; opening one new file from two threads fails "database is locked"
        with _open_library:
            if name not in libraries:
                c = db.connect(users.library_path(name))
                db.init(c)
                libraries[name] = c  # only once the schema exists
    return libraries[name]


def ol(request: Request) -> OpenLibrary:
    return request.app.state.ol


@app.exception_handler(httpx.HTTPError)
async def ol_down(_request, exc):
    return JSONResponse(status_code=502, content={"detail": f"Couldn't reach Open Library ({exc.__class__.__name__})."})


# ---------- models ----------

class LoginIn(BaseModel):
    name: str = Field(max_length=64)
    password: str = Field(max_length=1024)


class AddISBN(BaseModel):
    isbn: str
    status: str = "to_read"
    via: str = "scan"
    force: bool = False


class AddWork(BaseModel):
    ol_work_key: str
    isbn13: str | None = None
    status: str = "to_read"
    force: bool = False


class AddManual(BaseModel):
    title: str = Field(min_length=1)
    author: str | None = None
    isbn: str | None = None
    page_count: int | None = Field(default=None, ge=1)
    genre: str | None = None
    status: str = "to_read"


class Patch(BaseModel):
    status: str | None = None
    genre: str | None = None
    rating: int | None = Field(default=None, ge=0, le=5)
    notes: str | None = None
    page_count: int | None = Field(default=None, ge=1)


class BookmarkIn(BaseModel):
    page: int | None = Field(default=None, ge=0)
    chapter: str | None = None
    note: str | None = None


class ReadingLogIn(BaseModel):
    username: str = Field(min_length=1)
    shelves: list[str] = list(SHELVES)


class ISBNListIn(BaseModel):
    isbns: str
    status: str = "to_read"


def _status(s: str) -> str:
    if s not in db.STATUSES:
        raise HTTPException(400, f"status must be one of {', '.join(db.STATUSES)}")
    return s


def _isbn(raw: str) -> str:
    try:
        return normalize_isbn(raw)
    except ISBNError as e:
        raise HTTPException(400, str(e))


def _existing(c, isbn13=None, edition_key=None, work_key=None, title=None, author=None):
    bid = db.find_existing_book(c, isbn13, edition_key, work_key)
    if not bid and title:
        bid = db.find_by_title_author(c, title, author)
    return (bid, db.owned_library_id(c, bid)) if bid else (None, None)


# ---------- sign-in ----------

@app.post("/api/login")
def login(request: Request, response: Response, body: LoginIn):
    accounts = request.app.state.users
    if not users.count(accounts):
        raise HTTPException(401, _signed_out(accounts)["detail"])
    if not request.app.state.throttle.allow(body.name):
        raise HTTPException(429, "Too many tries. Wait five minutes.")
    user_id = users.verify(accounts, body.name, body.password)
    if user_id is None:
        raise HTTPException(401, "Wrong name or password")
    request.app.state.throttle.reset(body.name)
    return _signed_in(request, response, user_id, body.name)


def _signed_in(request: Request, response: Response, user_id: int, name: str):
    response.set_cookie(COOKIE, users.create_session(request.app.state.users, user_id),
                        max_age=users.SESSION_SECONDS, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")
    return {"name": name.strip()}


@app.post("/api/setup")
def setup(request: Request, response: Response, body: LoginIn):
    """The first account, from the web page. Open to anyone until it exists, unless there are books."""
    try:
        user_id = users.add_first_user(request.app.state.users, body.name, body.password)
    except users.SetupClosed as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _signed_in(request, response, user_id, body.name)


@app.post("/api/logout")
def logout(request: Request, response: Response):
    users.delete_session(request.app.state.users, request.cookies[COOKIE])
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(request: Request):
    return {"name": request.state.user["name"]}


# ---------- library ----------

@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/stats")
def get_stats(request: Request):
    return db.stats(conn(request))


@app.get("/api/books")
def list_books(request: Request, status: str | None = None, sort: str = "title", dir: str = "asc", q: str | None = None):
    return db.list_books(conn(request), status, sort, dir, q)


@app.get("/api/books/{lib_id}")
def get_book(request: Request, lib_id: int):
    b = db.get_book(conn(request), lib_id)
    if not b:
        raise HTTPException(404, "Not in your library")
    return b


@app.patch("/api/books/{lib_id}")
def patch_book(request: Request, lib_id: int, body: Patch):
    c = conn(request)
    b = db.get_book(c, lib_id)
    if not b:
        raise HTTPException(404, "Not in your library")
    with db.tx(c):
        if body.status is not None:
            db.set_status(c, lib_id, _status(body.status))
        if body.genre is not None:
            db.set_genre(c, b["book_id"], body.genre, "user")
        if body.rating is not None:
            c.execute("UPDATE library SET rating = ? WHERE id = ?", (body.rating or None, lib_id))
        if body.notes is not None:
            c.execute("UPDATE library SET notes = ? WHERE id = ?", (body.notes or None, lib_id))
        if body.page_count is not None:
            c.execute("UPDATE books SET page_count = ? WHERE id = ?", (body.page_count, b["book_id"]))
    return db.get_book(c, lib_id)


@app.delete("/api/books/{lib_id}")
def delete_book(request: Request, lib_id: int):
    c = conn(request)
    try:
        with db.tx(c):
            db.delete_from_library(c, lib_id)
    except KeyError:
        raise HTTPException(404, "Not in your library")
    return {"deleted": lib_id}


@app.post("/api/books/{lib_id}/bookmarks")
def save_bookmark(request: Request, lib_id: int, body: BookmarkIn):
    c = conn(request)
    if body.page is None and not (body.chapter or body.note):
        raise HTTPException(400, "Give a page, chapter or note")
    try:
        with db.tx(c):
            db.add_bookmark(c, lib_id, body.page, (body.chapter or "").strip(), (body.note or "").strip())
    except KeyError:
        raise HTTPException(404, "Not in your library")
    return db.get_book(c, lib_id)


@app.get("/api/genres")
def genres(request: Request):
    return db.genre_names(conn(request))


# ---------- Open Library: lookup, search, add ----------

@app.get("/api/lookup/{isbn}")
async def lookup(request: Request, isbn: str):
    isbn13 = _isbn(isbn)
    c = conn(request)
    _, owned = _existing(c, isbn13)
    meta = await ol(request).lookup_isbn(isbn13)
    if not meta:
        raise HTTPException(404, f"Open Library has no record for ISBN {isbn13}. You can add it by hand.")
    _, owned_work = _existing(c, None, meta["ol_edition_key"], meta["ol_work_key"])
    return {"book": meta, "owned_id": owned, "same_work_id": None if owned else owned_work}


@app.post("/api/add/isbn")
async def add_isbn(request: Request, body: AddISBN):
    return await _add_isbn(request, body)


async def _add_isbn(request: Request, body: AddISBN, physical_only: bool = False):
    isbn13 = _isbn(body.isbn)
    status = _status(body.status)
    c = conn(request)
    bid, owned = _existing(c, isbn13)
    if owned and not body.force:
        with db.tx(c):
            db.log_import(c, body.via, isbn13, "duplicate", bid)
        return {"id": owned, "duplicate": True}
    if not bid:
        meta = await ol(request).lookup_isbn(isbn13)
        # the ISBN can belong to another record than the one it was picked from
        if meta and physical_only and not is_physical(meta.get("format")):
            raise HTTPException(404, f"ISBN {isbn13} is not a print edition")
        if not meta:
            with db.tx(c):
                db.log_import(c, body.via, isbn13, "not_found")
            raise HTTPException(404, f"Open Library has no record for ISBN {isbn13}. You can add it by hand.")
        bid = db.find_existing_book(c, None, meta["ol_edition_key"])
    with db.tx(c):
        if not bid:
            bid = db.insert_book(c, meta)
        lib_id = db.add_to_library(c, bid, status, body.via)
        db.log_import(c, body.via, isbn13, "found", bid)
    return {"id": lib_id, "duplicate": False}


@app.post("/api/add/work")
async def add_work(request: Request, body: AddWork):
    status = _status(body.status)
    c = conn(request)
    bid, owned = _existing(c, None, None, body.ol_work_key)
    if owned and not body.force:
        return {"id": owned, "duplicate": True}
    try:
        wanted = normalize_isbn(body.isbn13) if body.isbn13 else None
    except ISBNError:
        wanted = None
    isbn13 = pick_edition(await ol(request).editions(body.ol_work_key), wanted)  # never a not-physical one
    if isbn13:
        try:
            return await _add_isbn(request, AddISBN(isbn=isbn13, status=status, via="search", force=body.force),
                                   physical_only=True)
        except HTTPException as e:
            if e.status_code != 404:
                raise
    if not bid:
        meta = await ol(request).work(body.ol_work_key)
        if not meta:
            raise HTTPException(404, "Open Library has no record for that work")
    with db.tx(c):
        if not bid:
            bid = db.insert_book(c, meta)
        lib_id = db.add_to_library(c, bid, status, "search")
        db.log_import(c, "search", body.ol_work_key, "found", bid)
    return {"id": lib_id, "duplicate": False}


@app.post("/api/add/manual")
def add_manual(request: Request, body: AddManual):
    status = _status(body.status)
    isbn13 = _isbn(body.isbn) if body.isbn else None
    c = conn(request)
    if isbn13:
        bid, owned = _existing(c, isbn13)
        if owned:
            return {"id": owned, "duplicate": True}
    meta = {
        "title": body.title.strip(), "isbn13": isbn13, "page_count": body.page_count,
        "authors": [{"name": body.author.strip(), "key": None}] if body.author and body.author.strip() else [],
        "genre": body.genre,
    }
    with db.tx(c):
        bid = db.insert_book(c, meta)
        db.set_genre(c, bid, body.genre, "user")
        lib_id = db.add_to_library(c, bid, status, "manual")
    return {"id": lib_id, "duplicate": False}


@app.get("/api/search")
async def search(request: Request, q: str, page: int = Query(1, ge=1)):
    q = q.strip()
    if len(q) < 2:
        return {"total": 0, "results": []}
    found = await ol(request).search(q, page)
    c = conn(request)
    for r in found["results"]:
        _, owned = _existing(c, r["isbn13"], None, r["ol_work_key"])
        r["owned_id"] = owned
    return found


# ---------- about a book ----------

@app.get("/api/work/{work_key}/about")
async def about_work(request: Request, work_key: str):
    if not re.fullmatch(r"OL\d+W", work_key):  # it goes into an Open Library address
        raise HTTPException(404, "No such work")
    return {"description": await ol(request).about(work_key)}


# ---------- series ----------

@app.get("/api/series/for/{work_key}")
async def get_series_for(request: Request, work_key: str):
    if not re.fullmatch(r"OL\d+W", work_key):  # it goes into an Open Library query
        raise HTTPException(404, "No such work")
    return {"series": await ol(request).series_for(work_key)}


@app.get("/api/series/{key}")
async def get_series(request: Request, key: str):
    found = await ol(request).series(key) if re.fullmatch(r"OL\d+L", key) else None
    if not found:
        raise HTTPException(404, "Open Library has nothing for that series")
    c = conn(request)
    for b in found["books"]:
        author = b["authors"][0]["name"] if b["authors"] else None
        owned = _existing(c, None, None, b["ol_work_key"], b["title"], author)[1]
        if not owned:
            bid = db.find_authorless_by_title(c, b["title"])
            owned = db.owned_library_id(c, bid) if bid else None
        b["owned_id"] = owned
    return found


# ---------- bulk imports ----------

@app.post("/api/import/reading-log")
async def import_reading_log(request: Request, body: ReadingLogIn):
    c = conn(request)
    client = ol(request)
    summary = {"added": 0, "skipped": 0, "failed": 0, "by_shelf": {}}
    sem = asyncio.Semaphore(4)

    async def genre_for(key):
        async with sem:
            try:
                return await client.work_genre(key)
            except httpx.HTTPError:
                return None

    for shelf in body.shelves:
        if shelf not in SHELVES:
            raise HTTPException(400, f"unknown shelf {shelf}")
        try:
            entries = await client.reading_log(body.username.strip(), shelf)
        except LookupError as e:
            raise HTTPException(404, str(e))
        status = SHELVES[shelf]
        first = lambda e: (e["authors"][0]["name"] if e["authors"] else None)
        new = [e for e in entries
               if not _existing(c, None, e["ol_edition_key"], e["ol_work_key"], e["title"], first(e))[1]]
        genres = await asyncio.gather(*(genre_for(e["ol_work_key"]) for e in new if e["ol_work_key"]))
        gi = iter(genres)
        added = 0
        with db.tx(c):
            for e in entries:
                if e not in new:
                    summary["skipped"] += 1
                    db.log_import(c, "reading_log", e["ol_work_key"], "duplicate")
                    continue
                if not e["ol_work_key"]:
                    summary["failed"] += 1
                    continue
                e["genre"] = next(gi, None)
                bid = db.find_existing_book(c, None, e["ol_edition_key"], e["ol_work_key"])
                if not bid:
                    bid = db.insert_book(c, e)
                lib_id = db.add_to_library(c, bid, status, "reading_log")
                if status == "finished" and e.get("logged_date"):
                    day = str(e["logged_date"])[:10].replace("/", "-")
                    c.execute("UPDATE library SET finished_on = ? WHERE id = ?", (day, lib_id))
                db.log_import(c, "reading_log", e["ol_work_key"], "found", bid)
                added += 1
        summary["added"] += added
        summary["by_shelf"][shelf] = {"found": len(entries), "added": added}
    return summary


@app.post("/api/import/isbns")
async def import_isbns(request: Request, body: ISBNListIn):
    status = _status(body.status)
    raw = [t for t in body.isbns.replace(",", "\n").splitlines() if t.strip()]
    if len(raw) > 300:
        raise HTTPException(400, "Up to 300 ISBNs at a time")
    results = []
    for line in raw:
        item = {"input": line.strip()}
        try:
            res = await add_isbn(request, AddISBN(isbn=line, status=status, via="isbn_list"))
            item["result"] = "duplicate" if res["duplicate"] else "added"
            item["id"] = res["id"]
        except HTTPException as e:
            item["result"] = "not_found" if e.status_code == 404 else "invalid"
            item["detail"] = e.detail
        results.append(item)
        await asyncio.sleep(0.25)  # be polite to Open Library
    counts = {k: sum(1 for r in results if r["result"] == k) for k in ("added", "duplicate", "not_found", "invalid")}
    return {"counts": counts, "results": results}


# ---------- export ----------

@app.get("/api/export.csv")
def export_csv(request: Request):
    rows = db.list_books(conn(request), sort="author")
    cols = ["title", "author", "genre", "status", "isbn13", "isbn10", "publisher", "publish_year", "page_count",
            "format", "acquired_on", "started_on", "finished_on", "rating", "notes", "ol_work_key", "ol_edition_key"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols + ["bookmark_page", "bookmark_chapter", "bookmark_note"])
    for r in rows:
        bm = r["bookmark"] or {}
        w.writerow([r.get(k) for k in cols] + [bm.get("page"), bm.get("chapter"), bm.get("note")])
    return StreamingResponse(
        iter([buf.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="bookkeeper-{db.today()}.csv"'},
    )


# ---------- front end ----------

@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC), name="static")
