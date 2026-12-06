# <img src="app/static/icon-192.png" width="40" height="40" alt=""> Book Keeper

A self-hosted tracker for the books you own and read. Each person signs in to
their own separate library. Scan a barcode, and the book's details come from
[Open Library](https://openlibrary.org). Mark books finished, save a bookmark
where you stopped, and sort your shelf by title, author, genre, date added or
date finished.

- **Scan** with your phone camera, a USB/Bluetooth barcode scanner, or by typing an ISBN
- **Import** by searching Open Library, from your public Open Library reading log, or by pasting a list of ISBNs
- **Series** in reading order, showing what you own
- **Bookmarks** with page, chapter and a note; history is kept, and each one has a printable 2 × 6 in bookmark card with a QR code back to the book
- **Mark finished** records the date and clears the bookmark
- **Backup**: one SQLite file per account, plus CSV export from the Import tab

## Install on Unraid

1. Open the **Apps** tab and search for `bookkeeper`.
2. Install. The defaults are port `8090` and data in `/mnt/user/appdata/bookkeeper`.
3. Open `http://<server>:8090`.

## Create the first account

A new install shows **Create your account**. Enter a name and a password of at
least 8 characters.

**Do this right after installing, before you make Book Keeper reachable from the
internet.** Until an account exists, whoever opens the page can create it.

The web page never offers this when the library already has books. Create that
account on the server instead, with the `add` command below.

## More accounts and passwords

Further accounts are made on the server, not on the web page. On Unraid, open the
Docker tab, click the `bookkeeper` icon, choose **Console** and run:

```bash
python -m app.users add <name>
python -m app.users password <name>   # reset; signs that account out everywhere
```

From a host terminal, put `docker exec -it bookkeeper` in front of either command.

A sign-in lasts 90 days per device. Sign out from the Import tab. Five wrong
passwords block that name for five minutes.

## HTTPS and the camera

Browsers only allow camera access on HTTPS (or `localhost`). Over plain
`http://192.168…` the scan page still works with a USB/Bluetooth scanner or typed
ISBNs, but the camera won't start. For camera scanning, put Book Keeper behind a
reverse proxy (Nginx Proxy Manager, SWAG, Caddy, Traefik…) with a certificate,
e.g. `https://books.yourdomain`. The bookmark QR codes use whatever address you
opened the app on, so print them from the HTTPS address.

Have the proxy send `X-Forwarded-Proto`, so the sign-in cookie is marked
HTTPS-only. Over plain `http://` the password crosses the network unencrypted.

## Other Docker hosts

The image runs here as user `99:100` (Unraid's `nobody:users`). Create the data
folder and give it to that user first, or remove the user setting.

With Docker Compose, edit the data path in [docker-compose.yml](docker-compose.yml), then:

```bash
docker compose up -d
```

Or with `docker run`:

```bash
sudo mkdir -p /srv/bookkeeper && sudo chown 99:100 /srv/bookkeeper
docker run -d --name bookkeeper --restart unless-stopped --user 99:100 \
  -p 8090:8080 -v /srv/bookkeeper:/data ghcr.io/fugginold/bookkeeper:latest
```

## Settings

| Variable | Default | Purpose |
|---|---|---|
| `BOOKKEEPER_DB` | `/data/bookkeeper.db` | Database path |
| `TZ` | container default (Unraid sets it) | Used for "finished on" dates and bookmark times |
| `OL_CONTACT` | empty | Email added to the User-Agent sent to Open Library, as they ask of API users |

## Backup and updating

**Back up the whole data folder**: `bookkeeper.db` (first account's library),
`library-<n>.db` (each later account's) and `users.db` (accounts). Stop the
container first for a clean copy. CSV export covers only the signed-in library.

If `users.db` is lost, recreate the accounts on the server with the `add` command,
**in their original order**: the first gets `bookkeeper.db`, the second
`library-2.db`, and so on. Another order gives one person another's library.

**Update** on Unraid from the Docker tab (check for updates, then apply). With
Compose, run `docker compose pull && docker compose up -d`.

If you used a version without accounts, back up `bookkeeper.db` first, then create
your own account on the server. The first account takes over that library; later
accounts start empty.

## Using it

**Search matches titles and authors.** Every word you type has to be in a book's
title (in any edition or language) or an author's name. Put quotes around a phrase
to send it exactly as typed. Summaries and study guides, exam-prep ones included,
are hidden unless your search says summary, guide, workbook, quiz or trivia.

**Search adds print editions.** Audiobook and e-book editions are skipped, going by
Open Library's format labels; an edition with no label counts as print.

**Series.** A book that Open Library places in a series shows a line such as
"Dune · Book 1" on its page and in search results. It opens the series in reading
order with what you own, and you can add several books at once. Box sets are left
out. Some books have no series on Open Library, and hand-added books show none.

**About a book.** Your book pages show a large cover and Open Library's summary.
In search results and series, tap a cover or title to read about a book before
adding it. Not every book has a summary.

**Scanning.** On a touch screen, tap the ISBN box before using a scanner;
computers select it for you. Camera scanning uses the browser's built-in barcode
detector where it exists (Chrome on Android) and falls back to the bundled ZXing
library elsewhere (iPhone Safari, Firefox).

**Reading-log imports** need your Open Library reading log set to public. Books on
"Already Read" keep the date you logged them as their finished date.

**Duplicates** are caught by ISBN, Open Library edition/work, or title + author, so
re-running an import is safe. Scanning a book you own warns you and offers
"Add another copy".

**Genres** are picked from Open Library's subject list ("Science fiction",
"Fantasy", "Memoir"…). Change any book's genre on its page.

## Known limits

- Anyone with access to the server's files can read every library.
- The five-tries block is per name, so someone else's wrong guesses lock you out too.
- Signing in again does not end older sessions; resetting the password does.
- An audiobook that Open Library has not labelled can appear in search.

## Development

Run without Docker:

```bash
pip install -r requirements.txt
BOOKKEEPER_DB=./bookkeeper.db uvicorn app.main:app --host 0.0.0.0 --port 8080
```

Build the image with `docker build -t bookkeeper .`. Run the tests with:

```bash
pip install pytest && python -m pytest -q
node tests/test_theme.js
```

```
app/
  main.py         FastAPI routes (/api/...) and the static front end
  db.py           SQLite schema and queries
  users.py        accounts, sessions and the add/password command
  openlibrary.py  ISBN lookup, search, reading-log import, genre mapping (GENRE_RULES)
  static/         index.html, app.js, styles.css (no build step), vendored ZXing + QR libraries
tests/            pytest suite with Open Library mocked
```

**Tables:** `books` (one per edition) · `authors` + `book_authors` · `genres` + `book_genres` ·
`library` (your copies: status, dates, rating, notes) · `bookmarks` (history, one `is_current`) ·
`import_jobs` (log of every scan/import).

### Main API routes

All `/api/` routes except `/api/health`, `/api/login` and `/api/setup` need a sign-in.

| Method | Path | |
|---|---|---|
| POST | `/api/setup` | Create the first account `{name, password}`; refused once one exists or if the library has books |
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

## Licence and support

[MIT](LICENSE). Vendored: `@zxing/browser` (MIT) and `qrcode-generator` by Kazuhiko
Arase (MIT); see `app/static/vendor/`. Book data and covers: Open Library (Internet
Archive).

Questions and bugs: [GitHub issues](https://github.com/FugginOld/bookkeeper/issues).

Book Keeper is not affiliated with, endorsed by, or sponsored by Lime Technology or Unraid.
