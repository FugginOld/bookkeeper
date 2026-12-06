import asyncio

import httpx

from app.openlibrary import OpenLibrary


def doc(n, title, position, key="OL5L", year=2000, **extra):
    d = {"key": f"/works/OL{n}W", "title": title, "author_name": ["Frank Herbert"], "author_key": ["OL1A"],
         "series_key": [key], "series_name": ["Dune"], "first_publish_year": year, **extra}
    if position is not None:
        d["series_position"] = [position]
    return d


def client_for(docs, sent=None):
    def handler(request):
        if request.url.path == "/search.json":
            if sent is not None:
                sent.append(request.url.params["q"])
            return httpx.Response(200, json={"numFound": len(docs), "docs": docs})
        return httpx.Response(200, json={"entries": [{"physical_format": "Audio CD"}]})

    return OpenLibrary(httpx.AsyncClient(base_url="https://openlibrary.org", transport=httpx.MockTransport(handler)))


def test_series_is_ordered_and_leaves_out_box_sets_and_audio_only_works():
    sent = []
    ol = client_for([
        doc(1, "Ten", "10"), doc(2, "Two", "2"), doc(3, "Box", "1-3"), doc(4, "Later extra", None, year=2010),
        doc(5, "Early extra", None, year=1999), doc(6, "Half", "2.5"), doc(7, "Audio only", "3", format=["Audio CD"]),
        doc(8, "List", "1,2"),
    ], sent)
    got = asyncio.run(ol.series("OL5L"))
    assert sent == ["series_key:OL5L"] and got["name"] == "Dune"
    assert [b["title"] for b in got["books"]] == ["Two", "Half", "Ten", "Early extra", "Later extra"]
    assert got["books"][0]["position"] == "2" and got["books"][0]["ol_work_key"] == "OL2W"
    assert asyncio.run(client_for([]).series("OL5L")) is None


def test_series_for_and_search_results():
    sent = []
    two = doc(1, "Dune", "1", series_key=["OL5L", "OL6L"])
    two["series_name"], two["series_position"] = ["Dune", "Universe"], ["1", "4"]
    ol = client_for([two], sent)
    want = [{"key": "OL5L", "name": "Dune", "position": "1"}, {"key": "OL6L", "name": "Universe", "position": "4"}]
    assert asyncio.run(ol.series_for("OL1W")) == want and sent == ["key:/works/OL1W"]
    assert asyncio.run(ol.search("dune"))["results"][0]["series"] == want
    two["series_position"] = ["1"]  # cannot tell which series it belongs to
    assert [s["position"] for s in asyncio.run(ol.series_for("OL1W"))] == [None, None]
