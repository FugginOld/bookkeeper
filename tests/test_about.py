from app.openlibrary import clean_description


def test_clean_description():
    raw = {"type": "/type/text", "value": "A **desert** planet, [Arrakis](https://x.test/a).\r\n\r\n\r\n\r\n"
           "See [the sequel][2] <br/>too. ([source][1])\r\n\r\n[1]: https://x.test/s\r\n[2]: https://x.test/t\r\n"
           "----------\r\nAlso contained in: a box set"}
    assert clean_description(raw) == "A desert planet, Arrakis.\n\nSee the sequel too."
    assert clean_description("Plain [1] text - with a dash.") == "Plain [1] text - with a dash."
    for empty in (None, "", "   ", {"value": ""}, {}, "----------\nonly notes"):
        assert clean_description(empty) is None, empty
