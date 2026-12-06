# Series: design

## Intent

From a book that belongs to a series, see the series in reading order, which books you have and which you're missing, and add several at once.

**Non-goals:** storing series in the database; series on the Library list; typing in a series Open Library doesn't have; a wishlist separate from the library.

**Failure:** a book you own shows as missing and gets added twice; Add saves an audiobook or e-book; a series problem stops a book page or search from working.

## Approaches

**Look the series up when it is opened (chosen).** Nothing new is stored and it works for books already added, but it needs Open Library and takes a moment. The alternative, saving the series with each book, would allow grouping on the Library list but needs a database change and a backfill.

## Design

**Where it starts.** A line such as "Dune · Book 1" on:

- a **search result**, from fields the search already returns;
- a **book page**, looked up after the page has drawn. Hand-added books have no Open Library record and show no line.

A book in two series shows both lines.

**Series screen** (`#/series/<key>`):

- the series name and "You have N of M";
- "Add as" To read / Reading / Finished, remembered like the Import choice;
- books ordered by number, each with title, year and cover, then either "In library" (opens the book) or a tick box;
- "Select all missing" and "Add N selected".

**Which books are listed.** Works Open Library places in the series. Entries numbered as a range or list ("1-7") are box sets and are left out. Entries with no number come last. Works with no print edition are left out, as in search.

**Owned** uses the same match as search and import: the same Open Library work, or the same title and author. A book added by hand with no author matches on title alone.

**Adding** runs one book at a time through the existing add-from-search path, so it picks a print edition and warns about duplicates the same way. Each row shows added or failed; one failure does not stop the rest. Leaving the screen stops the books not yet added.

**Server.** Two signed-in routes: one gives the series a work belongs to (key, name, number), one gives a series with its books and your matching library ids.

**If Open Library fails:** the book page simply has no series line; the series screen shows the error.

**Check:** tests with mocked Open Library for ownership, ordering, box sets and failures; a real series in the browser.

## Limits

- Open Library has no structured series for some books (*The Way of Kings*), and its lists can be incomplete or misnumbered.
- A long series takes a while to add.
