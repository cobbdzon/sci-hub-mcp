import pytest
from conftest import (
    HTML_WITH_IFRAME,
    MIRROR_A,
    MIRROR_B,
    MIRROR_C,
    PDF_BODY,
    FakeClock,
    FakeResponse,
    FakeSession,
    make_settings,
)

from sci_hub_mcp.client import SciHubClient
from sci_hub_mcp.errors import AllMirrorsUnavailable, DownloadError
from sci_hub_mcp.mirrors import MirrorManager

PDF_ROUTE = "https://a.test/downloads/doc.pdf"
PDF_RESPONSE = FakeResponse(content=PDF_BODY, headers={"Content-Type": "application/pdf"})


def make_client(routes, mirrors=None, **overrides):
    clock = FakeClock()
    settings = make_settings(max_retries=0, mirrors=mirrors or (
        MIRROR_A, MIRROR_B, MIRROR_C
    ), **overrides)
    session = FakeSession(routes)
    manager = MirrorManager(
        settings.mirrors, cooldown=settings.mirror_cooldown, clock=clock.monotonic
    )
    client = SciHubClient(
        settings,
        manager=manager,
        session=session,
        clock=clock.monotonic,
        sleep=clock.sleep,
    )
    return client, session, clock, manager


def test_happy_path():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(content=HTML_WITH_IFRAME),
        PDF_ROUTE: PDF_RESPONSE,
    }
    client, _, _, _ = make_client(routes)
    paper = client.fetch("10.1/x")
    assert paper.status == "success"
    assert paper.pdf_url == PDF_ROUTE
    assert paper.title == "A Paper"
    assert paper.author == "Doe, Jane; Roe, Rick"
    assert paper.year == "2020"


def test_503_fails_over_to_next_mirror():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(status_code=503),
        f"{MIRROR_B}/10.1/x": FakeResponse(content=HTML_WITH_IFRAME),
        PDF_ROUTE: PDF_RESPONSE,
    }
    client, _, _, manager = make_client(routes)
    paper = client.fetch("10.1/x")
    assert paper.status == "success"
    assert manager.snapshot()[0]["failures"] == 1


def test_429_carries_retry_after_into_cooldown():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(
            status_code=429, headers={"Retry-After": "7"}
        ),
        f"{MIRROR_B}/10.1/x": FakeResponse(content=HTML_WITH_IFRAME),
        PDF_ROUTE: PDF_RESPONSE,
    }
    client, _, _, manager = make_client(routes)
    assert client.fetch("10.1/x").status == "success"
    assert manager.snapshot()[0]["disabled_until"] == 7.0


def test_non_pdf_payload_is_rejected():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(content=HTML_WITH_IFRAME),
        PDF_ROUTE: FakeResponse(
            content=b"<html>nope</html>", headers={"Content-Type": "text/html"}
        ),
    }
    client, _, _, _ = make_client(routes, mirrors=(MIRROR_A,))
    with pytest.raises(AllMirrorsUnavailable):
        client.fetch("10.1/x")

    valid_routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(status_code=503),
        f"{MIRROR_B}/10.1/x": FakeResponse(content=HTML_WITH_IFRAME),
        PDF_ROUTE: PDF_RESPONSE,
    }
    client, _, _, _ = make_client(valid_routes, mirrors=(MIRROR_A, MIRROR_B))
    assert client.fetch("10.1/x").status == "success"


def test_missing_pdf_link():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(
            content=b"<html><body>no pdf here</body></html>"
        )
    }
    client, _, _, manager = make_client(routes, mirrors=(MIRROR_A,))
    with pytest.raises(AllMirrorsUnavailable):
        client.fetch("10.1/x")
    assert manager.snapshot()[0]["failures"] == 1


def test_captcha_page():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(
            content=b"<html><body>please solve captcha</body></html>"
        )
    }
    client, _, _, manager = make_client(routes, mirrors=(MIRROR_A,))
    with pytest.raises(AllMirrorsUnavailable):
        client.fetch("10.1/x")
    assert manager.snapshot()[0]["failures"] == 1


def test_download_rewrites_host(tmp_path):
    routes = {
        "https://dead.test/pdfs/doc.pdf": FakeResponse(status_code=404, content=b""),
        f"{MIRROR_A}/pdfs/doc.pdf": FakeResponse(content=PDF_BODY),
        f"{MIRROR_B}/pdfs/doc.pdf": FakeResponse(status_code=404, content=b""),
        f"{MIRROR_C}/pdfs/doc.pdf": FakeResponse(status_code=404, content=b""),
    }
    client, session, _, _ = make_client(routes)
    result = client.download("https://dead.test/pdfs/doc.pdf", tmp_path / "out.pdf")
    assert result.read_bytes() == PDF_BODY
    assert (f"{MIRROR_A}/pdfs/doc.pdf",) in [(call[0],) for call in session.calls]


def test_download_failure_raises(tmp_path):
    routes = {
        "https://dead.test/pdfs/doc.pdf": FakeResponse(status_code=404, content=b""),
        f"{MIRROR_A}/pdfs/doc.pdf": FakeResponse(status_code=404, content=b""),
        f"{MIRROR_B}/pdfs/doc.pdf": FakeResponse(status_code=404, content=b""),
        f"{MIRROR_C}/pdfs/doc.pdf": FakeResponse(status_code=404, content=b""),
    }
    client, _, _, _ = make_client(routes)
    with pytest.raises(DownloadError):
        client.download("https://dead.test/pdfs/doc.pdf", tmp_path / "out.pdf")
    assert not (tmp_path / "out.pdf").exists()


def test_no_mirror_is_contacted_twice_in_one_call():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(status_code=503),
        f"{MIRROR_B}/10.1/x": FakeResponse(status_code=503),
    }
    client, session, _, _ = make_client(routes, mirrors=(MIRROR_A, MIRROR_B))
    with pytest.raises(AllMirrorsUnavailable):
        client.fetch("10.1/x")
    assert len(session.calls) == 2
