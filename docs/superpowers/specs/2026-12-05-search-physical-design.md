# Import search: physical books and more results

## Intent

Searching in Import should find physical books only, and should reach every match, not just the first 20.

**Non-goals:** choosing an edition by hand; changing scan, ISBN list, reading-log import or manual add (they use the ISBN or edition given); changing books already in a library.

**Failure:** Add saves an edition labelled as audio or electronic, or a book with a real print edition disappears from results.

## Approaches

On Add: **the app picks a physical edition (chosen)**, one tap, though it may not match the copy in hand. The alternative, a list of editions to pick from, is exact but adds a step to every book.

## Design

**What counts as not physical:** an edition whose Open Library format label names audio (audio CD, cassette, MP3, Audible, Playaway, DAISY), an electronic book (e-book, EPUB, Kindle, electronic resource, digital, online) or microform. Matched on whole words, ignoring case. An edition with no label counts as physical. A print label (paperback, hardcover, softcover, board book, "book and ...") still counts when it also names a disc. An ISBN also used by a non-physical edition is not picked, and a looked-up edition that turns out non-physical is not saved.

**Picking the edition on Add.** The server reads the work's editions, drops the non-physical ones, and takes the best of the rest, in this order:

1. has an ISBN
2. English, then language not stated, then other languages; within each, an ISBN from an English-language group (978-0, 978-1, 979-8) first, because Open Library tags some foreign editions as English
3. labelled as a print format, ahead of unlabelled
4. has a cover, then the newest

If no physical edition has an ISBN, the book is added from the work, as today for books without one. The server ignores the ISBN the search result carried. The duplicate warning for a work already owned stays.

**Results.** A work is hidden only when every one of its editions is labelled non-physical. The editions are fetched to confirm this only when all the labels in the search result are non-physical.

**More results.** `GET /api/search?q=&page=` returns `{total, results}`, 20 works per page. The screen shows "Showing N of TOTAL" and a **Show more** button that appends the next page. Hidden works make a page shorter than 20.

**Check:** tests with mocked Open Library for each failure above and for paging; a real search on the running app.

**Added after first use: relevance.** Open Library's general search matched unrelated books. The query now requires every word (except the, a, an, and, of, or, not) in `title`, `subtitle`, `alternative_title` or `author_name`; ISBNs and quoted text are sent as typed. This is done by Open Library, so counts and paging stay right, and translated originals are still found through their other edition titles. Summaries and study guides are dropped by title or publisher-as-author, unless the search asks for one. A filter in the app on the shown title was tried first and dropped: it hid originals such as *Cien años de soledad*. The count reads "N results" once nothing more is left to load.

## Limits

- An audiobook or e-book that Open Library left unlabelled can still be picked.
- The total is Open Library's count and includes any hidden works.
- Add makes one more request to Open Library than before.
