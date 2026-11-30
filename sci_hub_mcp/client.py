"""Sci-Hub HTTP client with mirror failover and PDF validation."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import urllib3
from bs4 import BeautifulSoup

from .config import Settings
from .errors import (
    AllMirrorsUnavailable,
    CaptchaRequiredError,
    DownloadError,
    NotFoundError,
    PdfValidationError,
    RetryableError,
)
from .mirrors import MirrorManager
from .models import Paper
from .rate_limit import RateLimiter, retry_with_backoff

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class SciHubClient:
    def __init__(
        self,
        settings: Settings,
        *,
        manager: MirrorManager | None = None,
        limiter: RateLimiter | None = None,
        session: requests.Session | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings
        self._clock = clock
        self._sleep = sleep
        self._manager = manager or MirrorManager(
            settings.mirrors, cooldown=settings.mirror_cooldown, clock=clock
        )
        self._limiter = limiter or RateLimiter(
            settings.rate_interval, clock=clock, sleep=sleep
        )
        self._mirror_limiters = {
            url: RateLimiter(settings.per_mirror_interval, clock=clock, sleep=sleep)
            for url in settings.mirrors
        }
        self._session = session or requests.Session()
        self._session.headers.update({"User-Agent": settings.user_agent})

    def fetch(self, identifier: str) -> Paper:
        tried: set[str] = set()
        last_error: Exception | None = None
        try:
            while True:
                mirror = self._manager.next(exclude=tried)
                tried.add(mirror)
                try:
                    return self._fetch_with_retries(mirror, identifier)
                except (NotFoundError, CaptchaRequiredError, PdfValidationError) as exc:
                    last_error = exc
                    self._manager.mark_failure(mirror)
                except (RetryableError, requests.RequestException) as exc:
                    last_error = exc
                    self._manager.mark_failure(
                        mirror, retry_after=getattr(exc, "retry_after", None)
                    )
        except AllMirrorsUnavailable:
            if last_error is None:
                raise
            raise AllMirrorsUnavailable(
                f"no sci-hub mirror available for {identifier}: {last_error}"
            ) from last_error

    def download(self, pdf_url: str, output_path: str | Path) -> Path:
        path = Path(output_path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path_part = urlparse(pdf_url).path
        candidates = [pdf_url]
        for mirror in self._manager.available():
            candidate = f"{mirror}{path_part}"
            if candidate not in candidates:
                candidates.append(candidate)

        for candidate in candidates:
            try:
                response = self._download_request(candidate)
            except requests.RequestException:
                continue
            if response.status_code != 200 or not self._looks_like_pdf(response):
                continue
            path.write_bytes(response.content)
            return path
        raise DownloadError(f"could not download {pdf_url} to {path}")

    def _fetch_with_retries(self, mirror: str, identifier: str) -> Paper:
        return retry_with_backoff(
            lambda: self._fetch_once(mirror, identifier),
            retries=self._settings.max_retries,
            base=self._settings.backoff_base,
            max_delay=self._settings.backoff_max,
            sleep=self._sleep,
        )

    def _fetch_once(self, mirror: str, identifier: str) -> Paper:
        url = f"{mirror}/{identifier.strip().lstrip('/')}"
        response = self._request(mirror, url)
        self._classify(response, mirror, identifier)

        if self._looks_like_pdf(response):
            return Paper(doi=identifier, pdf_url=url, status="success")

        soup = BeautifulSoup(response.content, "html.parser")
        if "captcha" in soup.get_text(" ", strip=True).lower():
            raise CaptchaRequiredError(f"{mirror} served a captcha")

        pdf_url = self._resolve_pdf_url(mirror, soup)
        if not pdf_url:
            raise NotFoundError(f"no pdf link on {mirror}")

        pdf_response = self._request(mirror, pdf_url)
        self._classify(pdf_response, mirror, identifier)
        if not self._looks_like_pdf(pdf_response):
            content_type = pdf_response.headers.get("Content-Type", "")
            raise PdfValidationError(
                f"{mirror} served {content_type or 'unknown content'}"
            )

        title, author, year = self._parse_metadata(soup)
        return Paper(
            doi=identifier,
            title=title,
            author=author,
            year=year,
            pdf_url=pdf_url,
            status="success",
        )

    def _request(self, mirror: str, url: str) -> requests.Response:
        limiter = self._mirror_limiters.get(mirror)
        if limiter is None:
            limiter = RateLimiter(
                self._settings.per_mirror_interval,
                clock=self._clock,
                sleep=self._sleep,
            )
            self._mirror_limiters[mirror] = limiter
        limiter.acquire()
        self._limiter.acquire()
        return self._session.get(
            url,
            timeout=self._settings.timeout,
            verify=self._settings.verify_tls,
            allow_redirects=True,
        )

    def _download_request(self, url: str) -> requests.Response:
        self._limiter.acquire()
        return self._session.get(
            url,
            timeout=self._settings.timeout,
            verify=self._settings.verify_tls,
            allow_redirects=True,
        )

    @staticmethod
    def _classify(response: requests.Response, mirror: str, identifier: str) -> None:
        status = response.status_code
        if status == 200:
            return
        if status == 429:
            raise RetryableError(
                f"rate limited by {mirror}", retry_after=SciHubClient._retry_after(response)
            )
        if 500 <= status <= 599:
            raise RetryableError(f"{mirror} returned HTTP {status}")
        if status == 403:
            raise CaptchaRequiredError(f"{mirror} returned HTTP 403")
        if status in (404, 410):
            raise NotFoundError(f"{mirror} has no record for {identifier}")
        raise NotFoundError(f"{mirror} returned HTTP {status}")

    @staticmethod
    def _retry_after(response: requests.Response) -> float | None:
        raw = response.headers.get("Retry-After")
        if raw is None:
            return None
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return None
        return value if value >= 0 else None

    @staticmethod
    def _looks_like_pdf(response: requests.Response) -> bool:
        content_type = response.headers.get("Content-Type", "")
        return "application/pdf" in content_type or response.content.startswith(b"%PDF")

    @staticmethod
    def _resolve_pdf_url(mirror: str, soup: BeautifulSoup) -> str | None:
        candidate: str | None = None
        iframe = soup.find("iframe")
        if iframe is not None:
            candidate = iframe.get("src")
        if not candidate:
            embed = soup.find("embed")
            if embed is not None:
                candidate = embed.get("src")
        if not candidate:
            for anchor in soup.find_all("a"):
                href = anchor.get("href", "")
                if ".pdf" in href:
                    candidate = href
                    break
        if not candidate:
            return None
        if candidate.startswith("//"):
            return "https:" + candidate
        if candidate.startswith(("http://", "https://")):
            return candidate
        return urljoin(f"{mirror}/", candidate)

    @staticmethod
    def _parse_metadata(soup: BeautifulSoup) -> tuple[str, str, str]:
        def meta(name: str) -> str:
            tag = soup.find("meta", attrs={"name": name})
            return tag.get("content", "") if tag is not None else ""

        title = meta("citation_title")
        authors = [
            tag.get("content", "")
            for tag in soup.find_all("meta", attrs={"name": "citation_author"})
        ]
        author = "; ".join(value for value in authors if value)
        raw_year = meta("citation_publication_date")
        year = raw_year[:4] if raw_year[:4].isdigit() else ""
        return title, author, year
