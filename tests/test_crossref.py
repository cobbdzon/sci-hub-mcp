import pytest
from conftest import FakeResponse, FakeSession, make_settings

from sci_hub_mcp.crossref import CROSSREF_API, CrossrefClient
from sci_hub_mcp.errors import RetryableError

ITEM_A = {
    "DOI": "10.1000/a",
    "title": ["Alpha study"],
    "author": [
        {"family": "Doe", "given": "Jane"},
        {"family": "Roe", "given": "Rick"},
    ],
    "published-print": {"date-parts": [[2019, 4, 2]]},
}
ITEM_B = {
    "DOI": "10.1000/b",
    "title": ["Beta study"],
    "author": [{"family": "Poe", "given": "Ann"}],
    "issued": {"date-parts": [[2021]]},
}


def make_client(routes, **overrides):
    return CrossrefClient(make_settings(**overrides), session=FakeSession(routes))


def payload(items):
    return FakeResponse(json_data={"message": {"items": items}})


def test_lookup_title_parses_item():
    client = make_client({CROSSREF_API: payload([ITEM_A])})
    item = client.lookup_title("alpha")
    assert item is not None
    assert item.doi == "10.1000/a"
    assert item.title == "Alpha study"
    assert item.author == "Doe, Jane; Roe, Rick"
    assert item.year == "2019"


def test_lookup_title_sends_expected_params():
    session = FakeSession({CROSSREF_API: payload([ITEM_A])})
    client = CrossrefClient(make_settings(), session=session)
    client.lookup_title("some title")
    url, kwargs = session.calls[0]
    assert url == CROSSREF_API
    assert kwargs["params"]["query.title"] == "some title"
    assert kwargs["params"]["rows"] == 1
    assert "select" in kwargs["params"]
    assert kwargs["timeout"] == 1.0


def test_lookup_title_without_hits_returns_none():
    client = make_client({CROSSREF_API: payload([])})
    assert client.lookup_title("nothing") is None


def test_keyword_search_drops_items_without_doi():
    client = make_client({CROSSREF_API: payload([ITEM_A, ITEM_B, {"title": ["No doi"]}])})
    results = client.search("study")
    assert [item.doi for item in results] == ["10.1000/a", "10.1000/b"]


def test_keyword_search_forwards_rows_and_query():
    session = FakeSession({CROSSREF_API: payload([ITEM_A])})
    client = CrossrefClient(make_settings(), session=session)
    client.search("medicine", rows=5)
    params = session.calls[0][1]["params"]
    assert params["rows"] == 5
    assert params["query"] == "medicine"


def test_mailto_only_when_configured():
    session = FakeSession({CROSSREF_API: payload([ITEM_A])})
    CrossrefClient(make_settings(), session=session).search("x")
    assert "mailto" not in session.calls[0][1]["params"]

    session = FakeSession({CROSSREF_API: payload([ITEM_A])})
    CrossrefClient(
        make_settings(crossref_mailto="me@x.test"), session=session
    ).search("x")
    assert session.calls[0][1]["params"]["mailto"] == "me@x.test"


def test_http_error_is_retryable():
    client = make_client({CROSSREF_API: FakeResponse(status_code=500)})
    with pytest.raises(RetryableError):
        client.lookup_title("alpha")


def test_year_fallback_and_missing_year():
    client = make_client(
        {
            CROSSREF_API: payload(
                [
                    ITEM_B,
                    {"DOI": "10.1000/c", "title": ["Undated"]},
                ]
            )
        }
    )
    results = client.search("x")
    assert results[0].year == "2021"
    assert results[1].year == ""


def test_lookup_doi_parses_item():
    url = f"{CROSSREF_API}/10.1000/a"
    client = make_client({url: FakeResponse(json_data={"message": ITEM_A})})
    item = client.lookup_doi("10.1000/a")
    assert item is not None
    assert item.doi == "10.1000/a"
    assert item.title == "Alpha study"
    assert item.author == "Doe, Jane; Roe, Rick"
    assert item.year == "2019"


def test_lookup_doi_returns_none_for_unknown():
    url = f"{CROSSREF_API}/10.1000/unknown"
    client = make_client({url: FakeResponse(status_code=404)})
    assert client.lookup_doi("10.1000/unknown") is None
