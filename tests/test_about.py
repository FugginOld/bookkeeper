import time

from app.openlibrary import clean_description


def test_clean_description():
    raw = {"type": "/type/text", "value": "A **desert** planet, [Arrakis](https://x.test/a).\r\n\r\n\r\n\r\n"
           "See [the sequel][2] <br/>too. ([source][1])\r\n\r\n[1]: https://x.test/s\r\n[2]: https://x.test/t\r\n"
           "----------\r\nAlso contained in: a box set"}
    assert clean_description(raw) == "A desert planet, Arrakis.\n\nSee the sequel too."
    assert clean_description("Plain [1] text - with a dash.") == "Plain [1] text - with a dash."
    for empty in (None, "", "   ", {"value": ""}, {}, "----------\nonly notes"):
        assert clean_description(empty) is None, empty


def test_clean_description_keeps_real_text():
    assert clean_description("[Book One]: The Awakening\n[Book Two]: The Return") == "[Book One]: The Awakening\n[Book Two]: The Return"
    assert clean_description("[Dune](https://x.test/wiki/Dune_(novel)) is a novel.") == "Dune is a novel."
    assert clean_description("Tom &amp; Jerry &mdash; friends.") == "Tom & Jerry \u2014 friends."


def test_clean_description_stays_fast_on_hostile_text():
    for piece in ("\n", "[a", "[a\n", " \n", "[a](", "<a"):
        started = time.perf_counter()
        got = clean_description(piece * 40000)
        assert time.perf_counter() - started < 1, repr(piece)
        assert got is None or len(got) <= 20000
