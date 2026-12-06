# Book Keeper

A self-hosted tracker for the books you own and read. Each person signs in to
their own separate library. Scan a barcode, and the
book's details come from [Open Library](https://openlibrary.org). Mark books
finished, save a bookmark where you stopped, and sort your shelf by title,
author, genre, date added or date finished.

- **Scan** with your phone camera, a USB/Bluetooth barcode scanner, or by typing an ISBN
- **Import** by searching Open Library, from your public Open Library reading log, or by pasting a list of ISBNs
- **Bookmarks** with page, chapter and a note; history is kept, and each one has a printable 2 × 6 in bookmark card with a QR code back to the book
- **Mark finished** records the date and clears the bookmark
- **Backup**: one SQLite file per account, plus CSV export from the Import tab

## Run on Unraid (or any Docker host)

```bash
# copy this folder to the server, then:
docker compose up -d --build
```

Open `http://<server>:8080`. Data lives in `/mnt/user/appdata/bookkeeper/bookkeeper.db`
(change the volume in `docker-compose.yml` for other hosts, and remove `user: "99:100"` if you're not on Unraid).

### Accounts

There is no sign-up page. Create each person's account on the server; both commands ask for the
password (at least 8 characters):

```bash
docker exec -it bookkeeper python -m app.users add <name>
docker exec -it bookkeeper python -m app.users password <name>   # reset; signs that account out everywhere
```

**The first account created gets the library that existed before accounts did.** Every later account
starts empty. When upgrading: back up `bookkeeper.db`, rebuild, then create your own account first.

A sign-in lasts 90 days per device. Five wrong passwords block that name for five minutes. Anyone
with access to the server's files can read every library.

Behind a reverse proxy, serve HTTPS and have the proxy send `X-Forwarded-Proto`, so the sign-in
cookie is marked HTTPS-only. Over plain `http://` the password crosses the network unencrypted.

### The camera needs HTTPS

Browsers only allow camera access on HTTPS (or `localhost`). Over plain
`http://192.168…` the scan page still works with a USB/Bluetooth scanner or typed ISBNs,
but the camera won't start. For camera scanning, put Book Keeper behind your reverse
proxy (Nginx Proxy Manager, SWAG, Caddy, Traefik…) with a certificate, e.g.
`https://books.yourdomain`. The bookmark QR codes use whatever address you opened the app on,
so print them from the HTTPS address.

On a touch screen, tap the ISBN box before using a scanner; computers select it for you.

Camera scanning uses the browser's built-in barcode detector where it exists (Chrome on
Android) and falls back to the bundled ZXing library elsewhere (iPhone Safari, Firefox).

### Settings

| Variable | Default | Purpose |
|---|---|---|
| `BOOKKEEPER_DB` | `/data/bookkeeper.db` | Database path |
| `TZ` | container default | Used for "finished on" dates and bookmark times |
| `OL_CONTACT` | empty | Email added to the User-Agent sent to Open Library, as they ask of API users |

## Run without Docker

```bash
pip install -r requirements.txt
BOOKKEEPER_DB=./bookkeeper.db uvicorn app.main:app --host 0.0.0.0 --port 8080
```

## How it fits together

```
app/
  main.py         FastAPI routes (/api/...) and the static front end
  db.py           SQLite schema and queries
  users.py        accounts, sessions and the add/password command
  openlibrary.py  ISBN lookup, search, reading-log import, genre mapping
  static/         index.html, app.js, styles.css (no build step), vendored ZXing + QR libraries
tests/            pytest suite with Open Library mocked
```

**Tables:** `books` (one per edition) · `authors` + `book_authors` · `genres` + `book_genres` ·
`library` (your copies: status, dates, rating, notes) · `bookmarks` (history, one `is_current`) ·
`import_jobs` (log of every scan/import).

**Backup:** copy the whole data folder: `bookkeeper.db` (first account's library), `library-<n>.db`
(each later account's) and `users.db` (accounts). CSV export covers only the signed-in library.

**Genres** are picked from Open Library's subject list ("Science fiction", "Fantasy", "Memoir"…,
see `GENRE_RULES` in `openlibrary.py`). Change any book's genre on its page.

**Duplicates** are caught by ISBN, Open Library edition/work, or title + author, so re-running an
import is safe. Scanning a book you own warns you and offers "Add another copy".

**Search matches titles and authors.** Every word you type has to be in a book's title (in any
edition or language) or an author's name. Put quotes around a phrase to send it exactly as typed.
Summaries and study guides, exam-prep ones included, are hidden unless your search says
summary, guide, workbook, quiz or trivia.

**Search adds print editions.** Audiobook and e-book editions are skipped, going by Open Library's
format labels; an edition with no label counts as print, so one can occasionally slip through.

**Series.** A book that Open Library places in a series shows a line such as "Dune · Book 1" on its
page and in search results. It opens the series in reading order with what you own, and you can add
several books at once. Box sets are left out. Some books have no series on Open Library, and
hand-added books show none.

**About a book.** Your book pages show a large cover and Open Library's summary. In search results
and series, tap a cover or title to read about a book before adding it. Not every book has a summary.

**Reading-log imports** need your Open Library reading log set to public. Books on
"Already Read" keep the date you logged them as their finished date.

### Main API routes

All `/api/` routes except `/api/health` and `/api/login` need a sign-in.

| Method | Path | |
|---|---|---|
| POST | `/api/login`, `/api/logout` | Sign in `{name, password}`, sign out |
| GET | `/api/me` | Who is signed in |
| GET | `/api/books?status=&sort=title\|author\|genre\|added\|finished&dir=&q=` | List |
| GET / PATCH / DELETE | `/api/books/{id}` | Detail, update status/genre/rating/notes/pages, remove |
| POST | `/api/books/{id}/bookmarks` | Save bookmark `{page, chapter, note}` |
| GET | `/api/lookup/{isbn}` | Preview from Open Library |
| GET | `/api/work/{work}/about` | A work's summary |
| GET | `/api/series/for/{work}`, `/api/series/{key}` | A work's series; a series with what you own |
| POST | `/api/add/isbn`, `/api/add/work`, `/api/add/manual` | Add |
| GET | `/api/search?q=&page=` | Search Open Library, 20 books per page: `{total, results}` |
| POST | `/api/import/reading-log`, `/api/import/isbns` | Bulk import |
| GET | `/api/export.csv` | Backup |

## Tests

```bash
pip install pytest && python -m pytest -q
```

## Licences

Vendored: `@zxing/browser` (MIT) and `qrcode-generator` by Kazuhiko Arase (MIT); see `app/static/vendor/`.
Book data and covers: Open Library (Internet Archive).
