# Separate libraries: design

## Intent

Two people (Joe and a family member) use one Book Keeper. Each has their own library, and neither can see or change the other's through the app.

**Non-goals:** shared or combined views, roles or an admin screen, self-service sign-up, password change or reset in the browser, removing accounts, protection from whoever administers the server.

**Failure:** any app route that returns or changes another person's data, or existing books lost or altered.

## Approaches

1. **Sign-in in the app, one database file per person. Chosen.** The files give the separation, so no query needs an owner filter and no schema changes. Backups cover more than one file.
2. Sign-in in the app, one shared database with an owner column. Allows shared features later, but needs a data conversion, and one missed filter leaks.
3. One container per person, password at the reverse proxy. No code, but two containers to maintain and direct ports to block.

## Design

**Files**, all in the folder holding `BOOKKEEPER_DB`:

- `bookkeeper.db`: unchanged. It belongs to the first account created.
- `library-<user id>.db`: one per later account, same schema, starts empty.
- `users.db`: accounts (name, password hash, library file) and sessions.

**Accounts** are managed from the server only: `python -m app.users add <name>` and `python -m app.users password <name>`, run with `docker exec -it bookkeeper`. Both prompt for the password; it is never a command argument. Names are case-insensitive. Setting a password signs that account out everywhere.

**Sign-in**

- Passwords are hashed with `hashlib.scrypt` and a per-user salt. No new dependency.
- A session is a random token in an `HttpOnly`, `SameSite=Lax` cookie, `Secure` when the request is HTTPS. Only the token's hash is stored. It lasts 90 days.
- Five wrong passwords for a name block that name for five minutes (held in memory).
- New routes: `POST /api/login`, `POST /api/logout`.
- Every other `/api/` route requires a session and answers 401 without one, except `/api/health`. Static files stay public.
- The library connection is chosen from the session in one place (`conn()` in `main.py`). Nothing from the request picks the file.

**Front end**

- Any 401 shows a sign-in screen (name, password). After sign-in, the page that was asked for loads, so bookmark QR links still work.
- The Import tab gets a "Signed in as <name>" card with Sign out.
- With no accounts yet, the sign-in screen's error says to create one on the server.
- Appearance and view preferences stay per device.

**Upgrading:** after the rebuild, the app asks for sign-in and nothing is reachable until the first account exists. Create yours first, since it takes the existing books. Back up `bookkeeper.db` before upgrading.

**Tests:** two accounts, each adds a book; the other's list, detail, patch, delete, bookmark, search "owned" flag, stats, genres and export show nothing of it. Every `/api/` route except health and login returns 401 without a session. The first account sees pre-existing data. Existing tests sign in first. README gets the account commands and the new files.

## Limits

- Over plain `http://`, the password crosses the network unencrypted. Use the HTTPS address.
- Book ids are per library, so a printed bookmark card opened by the other person shows "not in your library" or one of their own books, never yours.
- Anyone with access to the server's files can read both libraries.

## Left to the builder

Function and table names, sign-in screen styling (reuse existing card and button styles), how connections are cached.
