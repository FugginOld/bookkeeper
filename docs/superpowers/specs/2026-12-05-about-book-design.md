# About a book: design

## Intent

Tap a book to see a large cover and a summary, whether it is in your library or you are only looking at it in search or a series.

**Non-goals:** storing summaries; a summary on the scan result; summaries from anywhere but Open Library; changing the Library list or the printed bookmark card.

**Failure:** looking at a book loses search results or ticked series books; Add behaves differently from Add elsewhere; a missing summary breaks a page.

## Approaches

For books not yet owned: **a full-screen panel over the current screen (chosen)**, which keeps results, scroll position and ticks. A separate page would lose them on the way back.

For the summary: **looked up when the book is opened (chosen)**. Saving it with each book would need a database change and a backfill.

## Design

**Large cover.** About 200 × 300 px, centred, using Open Library's large image. The saved cover address is not changed. With no image, the coloured letter cover as today.

**Summary.** The work's description from Open Library, through one signed-in route. Open Library's source notes and link markup are removed; it is shown as plain text, long ones shortened with "Read more". With none, it says Open Library has no summary. A hand-added book has no summary section.

**Your own books.** The existing book page gets the large cover on top, and the summary below the header. The page draws first and the summary arrives after.

**Panel, from search results and series.**

- Opens on tapping a book's cover or title.
- Shows the cover, title, authors, year, series lines and summary.
- Not owned: **Add to library**, with the status chosen on the screen underneath. After adding, it becomes **Open in library** and the row behind shows the book as in your library.
- Owned: **Open in library**.
- Closes with its close button, Escape, or the phone's Back button, which returns to the screen underneath rather than leaving it.

**Change to series rows.** Today tapping anywhere on a row ticks it. Now the cover and title open the panel, and the box at the right (with the space around it) ticks.

**Check:** tests for the summary route and the text cleaning; a browser run for keeping results and ticks, Back, Add from the panel and a missing summary.

## Limits

- Some books, mostly obscure ones, have no summary on Open Library, and some summaries are in other languages.
