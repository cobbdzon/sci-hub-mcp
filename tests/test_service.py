from pathlib import Path

import pytest
import requests
from conftest import make_settings

from sci_hub_mcp.crossref import CrossrefItem
from sci_hub_mcp.errors import (
    AllMirrorsUnavailable,
    BlockedError,
    DownloadError,
    NotFoundError,
)
from sci_hub_mcp.models import DownloadResult, Paper
from sci_hub_mcp.service import Service


class StubClient:
    def __init__(self, papers=None, error=None):
        self.papers = papers or {}
        self.error = error
        self.calls = []
        self.downloads = []

    def fetch(self, doi):
        self.calls.append(doi)
        if self.error is not None:
            raise self.error
        return self.papers[doi]

    def download(self, pdf_url, output_path):
        self.downloads.append((pdf_url, output_path))
        return Path(output_path)

    def download_result(self, pdf_url, output_path):
        self.downloads.append((pdf_url, output_path))
        return DownloadResult(
            path=Path(output_path), url=pdf_url, mirror="a.test"
        )


class StubCrossref:
    def __init__(self, items=None, title_item=None, doi_item=None, error=None):
        self.items = items or []
        self.title_item = title_item
        self.doi_item = doi_item
        self.error = error
        self.calls = []

    def lookup_doi(self, doi):
        self.calls.append(("doi", doi))
        if self.error is not None:
            raise self.error
        return self.doi_item

    def lookup_title(self, title):
        self.calls.append(("title", title))
        if self.error is not None:
            raise self.error
        return self.title_item

    def search(self, keyword, rows=10):
        self.calls.append(("search", keyword, rows))
        if self.error is not None:
            raise self.error
        return self.items


def test_doi_success_passes_dict_through():
    client = StubClient(
        papers={"10.1/x": Paper(doi="10.1/x", title="T", pdf_url="http://a/x.pdf")}
    )
    result = Service(make_settings(), client=client).search_by_doi("10.1/x")
    assert result["status"] == "success"
    assert set(result) == {
        "doi",
        "title",
        "author",
        "year",
        "pdf_url",
        "status",
        "error",
    }


def test_doi_not_found():
    client = StubClient(error=AllMirrorsUnavailable("nope"))
    result = Service(make_settings(), client=client).search_by_doi("10.1/x")
    assert result["status"] == "not_found"
    assert result["error"] == "nope"
    assert result["doi"] == "10.1/x"


def test_title_search_prefers_crossref_metadata():
    crossref = StubCrossref(
        title_item=CrossrefItem("10.1/x", "Real Title", "Doe, Jane", "2019")
    )
    client = StubClient(papers={"10.1/x": Paper(doi="10.1/x", title="Scraped")})
    result = Service(make_settings(), crossref=crossref, client=client).search_by_title(
        "Some title"
    )
    assert result["title"] == "Real Title"
    assert result["author"] == "Doe, Jane"
    assert result["year"] == "2019"
    assert result["status"] == "success"


def test_title_search_without_doi():
    result = Service(
        make_settings(), crossref=StubCrossref(title_item=None)
    ).search_by_title("Unknown")
    assert result["status"] == "not_found"
    assert result["doi"] == ""
    assert "CrossRef" in result["error"]


def test_keyword_search_caps_pdf_fetches():
    items = [CrossrefItem(f"10.1/{i}", f"Title {i}") for i in range(5)]
    papers = {item.doi: Paper(doi=item.doi, title=item.title) for item in items}
    crossref = StubCrossref(items=items)
    client = StubClient(papers=papers)
    service = Service(
        make_settings(keyword_pdf_limit=1), crossref=crossref, client=client
    )
    result = service.search_by_keyword("topic")
    assert len(result) == 5
    assert len(client.calls) == 1
    assert result[0]["status"] == "success"
    assert [item["status"] for item in result[1:]] == ["metadata_only"] * 4


def test_keyword_pdf_failure_degrades_to_metadata_only():
    item = CrossrefItem("10.1/x", "Title", "Doe, Jane", "2019")
    client = StubClient(error=NotFoundError("no pdf"))
    service = Service(
        make_settings(keyword_pdf_limit=1),
        crossref=StubCrossref(items=[item]),
        client=client,
    )
    result = service.search_by_keyword("topic")
    assert result[0]["status"] == "metadata_only"
    assert result[0]["error"] == "no pdf"
    assert result[0]["title"] == "Title"
    assert result[0]["author"] == "Doe, Jane"
    assert result[0]["year"] == "2019"


def test_keyword_crossref_outage_returns_empty_list():
    crossref = StubCrossref(error=requests.RequestException("down"))
    assert Service(make_settings(), crossref=crossref).search_by_keyword("topic") == []


def test_keyword_respects_num_results():
    items = [CrossrefItem(f"10.1/{i}", f"Title {i}") for i in range(5)]
    crossref = StubCrossref(items=items)
    service = Service(
        make_settings(keyword_pdf_limit=0),
        crossref=crossref,
        client=StubClient(),
    )
    result = service.search_by_keyword("topic", num_results=2)
    assert len(result) == 2
    assert crossref.calls == [("search", "topic", 2)]


def test_download_pdf_resolves_doi_and_returns_result():
    client = StubClient(
        papers={
            "10.1000/x": Paper(
                doi="10.1000/x", pdf_url="https://a.test/x.pdf", status="success"
            )
        }
    )
    result = Service(make_settings(), client=client).download_pdf(
        "10.1000/x", "/tmp/x.pdf"
    )
    assert result["ok"] is True
    assert result["path"] == "/tmp/x.pdf"
    assert result["pdf_url"] == "https://a.test/x.pdf"
    assert result["mirror"] == "a.test"
    assert result["input"] == "10.1000/x"
    assert client.calls == ["10.1000/x"]
    assert client.downloads == [("https://a.test/x.pdf", "/tmp/x.pdf")]


def test_get_metadata_mirrors_search_by_doi():
    client = StubClient(papers={"10.1/x": Paper(doi="10.1/x", title="T")})
    service = Service(make_settings(), client=client)
    assert service.get_metadata("10.1/x") == service.search_by_doi("10.1/x")


def test_blocked_error_maps_to_blocked_status():
    client = StubClient(error=BlockedError("ddos", mirror="a", kind="ddos-guard"))
    result = Service(make_settings(), client=client).search_by_doi("10.1/x")
    assert result["status"] == "blocked"
    assert "ddos" in result["error"]


def test_all_mirrors_unavailable_with_blocked_cause():
    error = AllMirrorsUnavailable("no mirror")
    error.__cause__ = BlockedError("ddos", mirror="a", kind="ddos-guard")
    client = StubClient(error=error)
    result = Service(make_settings(), client=client).search_by_doi("10.1/x")
    assert result["status"] == "blocked"


def test_get_metadata_falls_back_to_crossref():
    client = StubClient(error=BlockedError("ddos", mirror="a", kind="ddos-guard"))
    crossref = StubCrossref(
        doi_item=CrossrefItem("10.1/x", "Real Title", "Doe, Jane", "2020")
    )
    result = Service(
        make_settings(), crossref=crossref, client=client
    ).get_metadata("10.1/x")
    assert result["status"] == "metadata_only"
    assert result["title"] == "Real Title"
    assert result["author"] == "Doe, Jane"
    assert result["year"] == "2020"
    assert "ddos" in result["error"]


def test_download_pdf_accepts_direct_pdf_url():
    client = StubClient()
    result = Service(make_settings(), client=client).download_pdf(
        "https://a.test/x.pdf", "/tmp/x.pdf"
    )
    assert result["ok"] is True
    assert client.calls == []
    assert client.downloads == [("https://a.test/x.pdf", "/tmp/x.pdf")]


def test_download_pdf_reports_resolve_failure():
    client = StubClient(error=AllMirrorsUnavailable("no mirror"))
    with pytest.raises(DownloadError) as info:
        Service(make_settings(), client=client).download_pdf(
            "10.1000/x", "/tmp/x.pdf"
        )
    assert info.value.stage == "resolve"
    assert info.value.status == "not_found"


def test_download_pdf_rejects_unknown_input():
    with pytest.raises(DownloadError) as info:
        Service(make_settings(), client=StubClient()).download_pdf(
            "not a doi", "/tmp/x.pdf"
        )
    assert info.value.stage == "input"
