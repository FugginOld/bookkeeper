import asyncio
import unicodedata

import httpx

from app.openlibrary import OpenLibrary, is_physical, pick_edition, search_query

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


def test_search_query_requires_every_word_in_a_title_or_author():
    q = search_query("The Stranger, Camus")
    assert q == ("(title:(stranger) OR subtitle:(stranger) OR alternative_title:(stranger) OR author_name:(stranger))"
                 " AND (title:(camus) OR subtitle:(camus) OR alternative_title:(camus) OR author_name:(camus))")
    assert "title:(salem's)" in search_query("salem's lot")
    assert "AND" not in search_query("catch (AND) OR : * ~")  # operators and symbols never reach Open Library
    for as_typed in ("9780553418026", "978-0-553-41802-6", "080442957X", '"project hail mary"', "the a of"):
        assert search_query(as_typed) == as_typed


def test_search_hides_summaries_and_study_guides():
    titles = [("Project Hail Mary", "Andy Weir"), ("SUMMARY and REVIEW : PROJECT HAIL MARY", "Unique Summary"),
              ("Summary of Andy Weir's Project Hail Mary", "Irb Media"), ("WorkBook For", "Anis Idire"),
              ("Study Guide -- The Other Wes Moore by Wes Moore", "SuperSummary"), ("Project Hail Mary", "SuperSummary"),
              ("ClassicNotes GradeSaver on The Alchemist", "Anthony Arroyo"), ("Trivia", "Logan Pearsall Smith"),
              ("The Analysis of Beauty", "William Hogarth"), ("A Study in Scarlet", "Arthur Conan Doyle")]
    sent = []

    def handler(request):
        sent.append(request.url.params["q"])
        return httpx.Response(200, json={"numFound": len(titles), "docs": [
            {"key": f"/works/OL{i}W", "title": t, "author_name": [a]} for i, (t, a) in enumerate(titles)]})

    client = OpenLibrary(httpx.AsyncClient(base_url="https://openlibrary.org", transport=httpx.MockTransport(handler)))
    got = asyncio.run(client.search("mary"))
    assert [r["title"] for r in got["results"]] == ["Project Hail Mary", "Trivia", "The Analysis of Beauty", "A Study in Scarlet"]
    assert sent == [search_query("mary")]
    # asking for one shows them
    assert len(asyncio.run(client.search("mary study guide"))["results"]) == len(titles)


def test_search_query_keeps_words_whole_in_every_script():
    for word in ("हिन्दी", "หนังสือ", "বাংলা", "தமிழ்"):
        assert f"title:({word})" in search_query(word) and "AND" not in search_query(word), word
    decomposed = unicodedata.normalize("NFD", "años")
    assert "title:(años)" in search_query(decomposed) and "AND" not in search_query(decomposed)


def test_search_query_accepts_phone_quotes():
    assert search_query("“project hail mary”") == '"project hail mary"'
