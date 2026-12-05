import asyncio

import httpx

from app.openlibrary import OpenLibrary, is_physical, pick_edition

PRINT, AUDIO, EBOOK, TYPED = "9780553418026", "9780804139021", "9780804139038", "9780306406157"


def ed(isbn, fmt=None, lang="eng", year="2014", cover=True):
    e = {"isbn_13": [isbn], "publish_date": year}
    if fmt:
        e["physical_format"] = fmt
    if lang:
        e["languages"] = [{"key": f"/languages/{lang}"}]
    if cover:
        e["covers"] = [1]
    return e


def test_is_physical():
    for label in (None, "", "Paperback", "School & Library Binding", "Unknown Binding", "Turtleback", "De poche"):
        assert is_physical(label), label
    for label in ("Audio CD", "audio cassette", "mp3 cd", "Compact Disc", "Audible eAudiobook", "Digital Audio",
                  "eBook", "E-book", "Epub", "Kindle Edition", "[electronic resource] /", "Microform", "Playaway"):
        assert not is_physical(label), label


def test_pick_edition():
    assert pick_edition([ed(AUDIO, "Audio CD"), ed(EBOOK, "eBook")]) is None
    assert pick_edition([ed(AUDIO, "Audio CD"), ed(PRINT, "Paperback")]) == PRINT
    assert pick_edition([ed(TYPED, "Paperback", lang="ger"), ed(PRINT, lang=None, cover=False)]) == PRINT
    assert pick_edition([ed(TYPED), ed(PRINT, "Hardcover", year="1999")]) == PRINT
    assert pick_edition([ed(TYPED, "Paperback", cover=False), ed(PRINT, "Paperback", year="1999")]) == PRINT
    assert pick_edition([ed(TYPED, "Paperback", year="1999"), ed(PRINT, "Paperback", year="2020")]) == PRINT
    assert pick_edition([ed(PRINT, "Paperback"), ed(TYPED, "Paperback", lang="ger")], wanted=TYPED) == TYPED
    assert pick_edition([ed(PRINT, "Paperback"), ed(AUDIO, "Audio CD")], wanted=AUDIO) == PRINT
    assert pick_edition([{"isbn_10": ["0553418025"]}]) == PRINT
    assert pick_edition([{"isbn_13": ["junk"]}, {}]) is None


def test_search_pages_and_hides_only_all_non_physical_works():
    docs = [{"key": f"/works/{k}", "title": k, **({"format": f} if f else {})} for k, f in (
        ("OL1W", ["Audio CD"]),               # every edition audio: hidden
        ("OL2W", ["Audio CD"]),               # has an unlabelled edition: kept
        ("OL3W", ["Audio CD", "Paperback"]),  # no edition fetch needed
        ("OL4W", None),
        ("OL5W", ["eBook"]),                  # editions unreachable: kept
    )]
    editions = {"OL1W": [ed(AUDIO, "Audio CD")], "OL2W": [ed(AUDIO, "Audio CD"), ed(PRINT)]}
    seen = []

    def handler(request):
        path = request.url.path
        if path == "/search.json":
            assert request.url.params["page"] == "3" and "format" in request.url.params["fields"]
            return httpx.Response(200, json={"numFound": 45, "docs": docs})
        key = path.split("/")[2]
        seen.append(key)
        if key == "OL5W":
            return httpx.Response(500)
        return httpx.Response(200, json={"entries": editions[key]})

    client = OpenLibrary(httpx.AsyncClient(base_url="https://openlibrary.org", transport=httpx.MockTransport(handler)))
    got = asyncio.run(client.search("x", page=3))
    assert got["total"] == 45
    assert [r["title"] for r in got["results"]] == ["OL2W", "OL3W", "OL4W", "OL5W"]
    assert sorted(seen) == ["OL1W", "OL2W", "OL5W"]


def test_pick_edition_doubts_an_english_tag_on_a_foreign_isbn():
    french = "9782266320481"  # a real record: a French "Dune - tome 1" that Open Library tags as English
    got = pick_edition([ed(french, "paperback", year="2021"), ed(PRINT, "paperback", year="1999")])
    assert got == PRINT
    assert pick_edition([ed(french, "paperback")]) == french  # still better than nothing


def test_pick_edition_skips_an_isbn_shared_with_an_ebook():
    shared = [ed(PRINT, "Paperback"), ed(PRINT, "Ebook")]  # real: The Martian, 9780804139038
    assert pick_edition(shared) is None and pick_edition(shared, wanted=PRINT) is None
    assert pick_edition(shared + [ed(TYPED, year="1999")]) == TYPED
    assert pick_edition(shared + [ed(TYPED)], wanted=PRINT) == TYPED


def test_a_print_book_sold_with_a_disc_is_physical():
    for label in ("Paperback with CD", "Book and CD", "Hardcover + DVD", "Paperback & Audio CD", "Board book with CD"):
        assert is_physical(label), label
    for label in ("Audiobook and CD", "Audio book and CD", "E-book with CD", "Audio CD library binding", "Digital Audio"):
        assert not is_physical(label), label
