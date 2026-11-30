import hashlib

import pytest
from conftest import (
    ALTCHA_HTML,
    DDOS_GUARD_HTML,
    HTML_WITH_CITATION_PDF,
    HTML_WITH_IFRAME,
    HTML_WITH_OBJECT,
    MIRROR_A,
    MIRROR_B,
    MIRROR_C,
    PDF_BODY,
    SCINET_HOME,
    SCINET_HTML,
    FakeClock,
    FakeResponse,
    FakeSession,
    make_settings,
)

from sci_hub_mcp.client import SciHubClient
from sci_hub_mcp.errors import AllMirrorsUnavailable, BlockedError, DownloadError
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


def altcha_payload(number=7, max_number=5000):
    salt = "abc?expires=1&"
    target = hashlib.sha256(f"{salt}{number}".encode()).hexdigest()
    return {
        "algorithm": "SHA-256",
        "challenge": target,
        "salt": salt,
        "signature": "sig",
        "maxNumber": max_number,
    }


def test_ddos_guard_is_blocked_and_cooldown_is_long():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(status_code=403, content=DDOS_GUARD_HTML),
        f"{MIRROR_B}/10.1/x": FakeResponse(content=HTML_WITH_IFRAME),
        PDF_ROUTE: PDF_RESPONSE,
    }
    client, _, clock, manager = make_client(routes)
    assert client.fetch("10.1/x").status == "success"
    assert manager.snapshot()[0]["disabled_until"] == clock.t + 3600.0


def test_altcha_is_solved_and_request_retried():
    payload = altcha_payload()
    routes = {
        f"{MIRROR_A}/10.1/x": [
            FakeResponse(content=ALTCHA_HTML, url=f"{MIRROR_A}/10.1/x"),
            FakeResponse(content=HTML_WITH_IFRAME, url=f"{MIRROR_A}/10.1/x"),
        ],
        f"{MIRROR_A}/captcha/challenge/77": FakeResponse(json_data=payload),
        f"{MIRROR_A}/captcha/solution/77": FakeResponse(json_data={"success": True}),
        PDF_ROUTE: PDF_RESPONSE,
    }
    client, session, _, _ = make_client(routes, mirrors=(MIRROR_A,))
    paper = client.fetch("10.1/x")
    assert paper.status == "success"
    assert paper.pdf_url == PDF_ROUTE
    posted = [url for url, _ in session.calls if url.endswith("/captcha/solution/77")]
    assert posted == [f"{MIRROR_A}/captcha/solution/77"]


def test_altcha_disabled_raises_blocked():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(
            content=ALTCHA_HTML, url=f"{MIRROR_A}/10.1/x"
        ),
    }
    client, _, _, _ = make_client(
        routes, mirrors=(MIRROR_A,), solve_captcha=False
    )
    with pytest.raises(AllMirrorsUnavailable) as info:
        client.fetch("10.1/x")
    assert isinstance(info.value.__cause__, BlockedError)


def test_altcha_rejected_raises_blocked():
    payload = altcha_payload()
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(
            content=ALTCHA_HTML, url=f"{MIRROR_A}/10.1/x"
        ),
        f"{MIRROR_A}/captcha/challenge/77": FakeResponse(json_data=payload),
        f"{MIRROR_A}/captcha/solution/77": FakeResponse(json_data={"success": False}),
    }
    client, _, _, _ = make_client(routes, mirrors=(MIRROR_A,))
    with pytest.raises(AllMirrorsUnavailable) as info:
        client.fetch("10.1/x")
    assert isinstance(info.value.__cause__, BlockedError)


def test_scinet_hit_returns_pdf_without_contacting_mirrors():
    scinet = "https://sci-net.test"
    routes = {
        f"{scinet}/10.1/x": FakeResponse(content=SCINET_HTML, url=f"{scinet}/10.1/x"),
        f"{scinet}/storage/1/a.pdf": PDF_RESPONSE,
    }
    client, session, _, _ = make_client(
        routes,
        mirrors=(MIRROR_A,),
        scinet_enabled=True,
        scinet_base=scinet,
    )
    paper = client.fetch("10.1/x")
    assert paper.status == "success"
    assert paper.title == "A Paper"
    assert paper.pdf_url == f"{scinet}/storage/1/a.pdf"
    assert all(not url.startswith(MIRROR_A) for url, _ in session.calls)


def test_scinet_homepage_falls_through_to_mirrors():
    scinet = "https://sci-net.test"
    routes = {
        f"{scinet}/10.1/x": FakeResponse(content=SCINET_HOME, url=f"{scinet}/10.1/x"),
        f"{MIRROR_A}/10.1/x": FakeResponse(content=HTML_WITH_IFRAME),
        PDF_ROUTE: PDF_RESPONSE,
    }
    client, _, _, _ = make_client(
        routes,
        mirrors=(MIRROR_A,),
        scinet_enabled=True,
        scinet_base=scinet,
    )
    assert client.fetch("10.1/x").status == "success"


def test_citation_pdf_url_is_used():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(
            content=HTML_WITH_CITATION_PDF, url=f"{MIRROR_A}/10.1/x"
        ),
        f"{MIRROR_A}/storage/moscow/x.pdf": PDF_RESPONSE,
    }
    client, _, _, _ = make_client(routes, mirrors=(MIRROR_A,))
    assert (
        client.fetch("10.1/x").pdf_url
        == f"{MIRROR_A}/storage/moscow/x.pdf"
    )


def test_object_data_is_used():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(
            content=HTML_WITH_OBJECT, url=f"{MIRROR_A}/10.1/x"
        ),
        f"{MIRROR_A}/storage/moscow/x.pdf": PDF_RESPONSE,
    }
    client, _, _, _ = make_client(routes, mirrors=(MIRROR_A,))
    assert (
        client.fetch("10.1/x").pdf_url
        == f"{MIRROR_A}/storage/moscow/x.pdf"
    )


def test_pdf_link_resolves_against_redirected_url():
    routes = {
        f"{MIRROR_A}/10.1/x": FakeResponse(
            content=b'<html><body><iframe src="/storage/x.pdf"></iframe></body></html>',
            url="https://sci-net.test/10.1/x",
        ),
        "https://sci-net.test/storage/x.pdf": PDF_RESPONSE,
    }
    client, _, _, _ = make_client(routes, mirrors=(MIRROR_A,))
    assert (
        client.fetch("10.1/x").pdf_url
        == "https://sci-net.test/storage/x.pdf"
    )


def test_download_accepts_partial_content(tmp_path):
    routes = {PDF_ROUTE: FakeResponse(status_code=206, content=PDF_BODY)}
    client, _, _, _ = make_client(routes)
    result = client.download(PDF_ROUTE, tmp_path / "out.pdf")
    assert result.read_bytes() == PDF_BODY


def test_download_result_reports_url_and_mirror(tmp_path):
    routes = {f"{MIRROR_A}/storage/x.pdf": FakeResponse(content=PDF_BODY)}
    client, _, _, _ = make_client(routes)
    result = client.download_result(
        f"{MIRROR_A}/storage/x.pdf", tmp_path / "out.pdf"
    )
    assert result.path.read_bytes() == PDF_BODY
    assert result.url == f"{MIRROR_A}/storage/x.pdf"
    assert result.mirror == "a.test"


def test_download_result_falls_back_to_download_path(tmp_path):
    routes = {
        f"{MIRROR_A}/storage/x.pdf": FakeResponse(
            status_code=403, content=DDOS_GUARD_HTML
        ),
        f"{MIRROR_A}/download/x.pdf": FakeResponse(content=PDF_BODY),
    }
    client, _, _, _ = make_client(routes, mirrors=(MIRROR_A,))
    result = client.download_result(
        f"{MIRROR_A}/storage/x.pdf", tmp_path / "out.pdf"
    )
    assert result.url == f"{MIRROR_A}/download/x.pdf"


def test_download_result_reports_attempts(tmp_path):
    routes = {
        f"{MIRROR_A}/x.pdf": FakeResponse(
            status_code=403, content=DDOS_GUARD_HTML
        ),
        f"{MIRROR_B}/x.pdf": FakeResponse(status_code=404),
        f"{MIRROR_C}/x.pdf": FakeResponse(status_code=404),
    }
    client, _, _, _ = make_client(routes)
    with pytest.raises(DownloadError) as info:
        client.download_result(f"{MIRROR_A}/x.pdf", tmp_path / "out.pdf")
    assert info.value.stage == "download"
    assert info.value.attempts[0]["status"] == 403
    assert any(attempt.get("status") == 404 for attempt in info.value.attempts)


def test_download_result_reports_write_failure(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    routes = {f"{MIRROR_A}/x.pdf": FakeResponse(content=PDF_BODY)}
    client, _, _, _ = make_client(routes, mirrors=(MIRROR_A,))
    with pytest.raises(DownloadError) as info:
        client.download_result(f"{MIRROR_A}/x.pdf", blocker / "out.pdf")
    assert info.value.stage == "write"
