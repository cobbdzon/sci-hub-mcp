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

HTML_WITH_CITATION_PDF = (
    b'<html><head>'
    b'<meta name="citation_title" content="A Paper"/>'
    b'<meta name="citation_pdf_url" content="/storage/moscow/x.pdf"/>'
    b'</head><body></body></html>'
)

HTML_WITH_OBJECT = (
    b'<html><body>'
    b'<object type="application/pdf" data="/storage/moscow/x.pdf"></object>'
    b'</body></html>'
)

DDOS_GUARD_HTML = (
    b'<html><head><title>DDoS-Guard</title></head><body>'
    b'<script src="/.well-known/ddos-guard/js-challenge/index.js"></script>'
    b'</body></html>'
)

ALTCHA_HTML = (
    b'<html><head><title>Sci-Hub: are you a robot?</title></head><body>'
    b'<altcha-widget challengeurl="/captcha/challenge/77"></altcha-widget>'
    b"<script>fetch('/captcha/solution/77', {method: 'POST'})</script>"
    b'</body></html>'
)

SCINET_HTML = (
    b'<html><head><title>Sci-Net: A Paper</title></head><body>'
    b'<iframe src="/storage/1/a.pdf#view=FitH&navpanes=0"></iframe>'
    b'</body></html>'
)

SCINET_HOME = b'<html><head><title>Sci-Net</title></head><body>home</body></html>'

PDF_BODY = b"%PDF-1.4\n%fake pdf body\n"


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def monotonic(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


class FakeResponse:
    def __init__(
        self,
        status_code=200,
        content=b"",
        headers=None,
        json_data=None,
        url="",
    ):
        self.status_code = status_code
        self.content = content
        self.text = content.decode("utf-8", "replace")
        self.headers = headers or {}
        self.url = url
        self._json = json_data

    def json(self):
        if self._json is None:
            raise ValueError("response has no json body")
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Route calls to canned responses.

    routes: dict mapping an exact URL or URL prefix to either a FakeResponse,
    a callable(url, kwargs) -> FakeResponse, or a list consumed in order.
    """

    def __init__(self, routes):
        self.routes = routes
        self.calls = []
        self.headers = {}

    def _route(self, method, url, kwargs):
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
        raise AssertionError(f"unexpected {method} {url}")

    def get(self, url, **kwargs):
        return self._route("GET", url, kwargs)

    def post(self, url, **kwargs):
        return self._route("POST", url, kwargs)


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
        blocked_cooldown=3600.0,
        solve_captcha=True,
        captcha_deadline=10.0,
        scinet_enabled=False,
        scinet_base="https://sci-net.test",
        verify_tls=False,
        crossref_timeout=1.0,
        crossref_mailto="",
        keyword_pdf_limit=3,
    )
    values.update(overrides)
    return Settings(**values)
