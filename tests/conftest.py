from __future__ import annotations

from sci_hub_mcp.config import Settings

MIRROR_A = "https://a.test"
MIRROR_B = "https://b.test"
MIRROR_C = "https://c.test"

HTML_WITH_IFRAME = (
    b'<html><head>'
    b'<meta name="citation_title" content="A Paper"/>'
    b'<meta name="citation_author" content="Doe, Jane"/>'
    b'<meta name="citation_author" content="Roe, Rick"/>'
    b'<meta name="citation_publication_date" content="2020-05-01"/>'
    b'</head><body><iframe src="//a.test/downloads/doc.pdf"></iframe></body></html>'
)

PDF_BODY = b"%PDF-1.4\n%fake pdf body\n"


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def monotonic(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


class FakeResponse:
    def __init__(self, status_code=200, content=b"", headers=None, json_data=None):
        self.status_code = status_code
        self.content = content
        self.text = content.decode("utf-8", "replace")
        self.headers = headers or {}
        self._json = json_data

    def json(self):
        if self._json is None:
            raise ValueError("response has no json body")
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Route GETs to canned responses.

    routes: dict mapping an exact URL or URL prefix to either a FakeResponse,
    a callable(url, kwargs) -> FakeResponse, or a list consumed in order.
    """

    def __init__(self, routes):
        self.routes = routes
        self.calls = []
        self.headers = {}

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        for key, value in self.routes.items():
            if url == key or url.startswith(key):
                if callable(value):
                    return value(url, kwargs)
                if isinstance(value, list):
                    if not value:
                        raise AssertionError(f"route {key} exhausted")
                    return value.pop(0)
                return value
        raise AssertionError(f"unexpected GET {url}")


def make_settings(**overrides) -> Settings:
    values = dict(
        mirrors=(MIRROR_A, MIRROR_B, MIRROR_C),
        timeout=1.0,
        max_retries=0,
        backoff_base=1.0,
        backoff_max=10.0,
        rate_interval=0.0,
        per_mirror_interval=0.0,
        mirror_cooldown=100.0,
        verify_tls=False,
        crossref_timeout=1.0,
        crossref_mailto="",
        keyword_pdf_limit=3,
    )
    values.update(overrides)
    return Settings(**values)
