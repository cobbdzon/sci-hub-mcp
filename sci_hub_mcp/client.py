"""Sci-Hub HTTP client with mirror failover, anti-bot handling and PDF validation."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import urllib3
from bs4 import BeautifulSoup

from . import altcha
from .config import Settings
from .errors import (
    AllMirrorsUnavailable,
    AltchaError,
    BlockedError,
    DownloadError,
    NotFoundError,
    PdfValidationError,
    RetryableError,
)
from .mirrors import MirrorManager
from .models import DownloadResult, Paper
from .rate_limit import RateLimiter, retry_with_backoff
from .scinet import parse_article

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_DDOS_GUARD_MARKERS = (
    "/.well-known/ddos-guard/",
    "<title>ddos-guard</title>",
)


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
        identifier = identifier.strip()
        scinet_paper = self._fetch_scinet(identifier)
        if scinet_paper is not None:
            return scinet_paper

        tried: set[str] = set()
        last_error: Exception | None = None
        try:
            while True:
                mirror = self._manager.next(exclude=tried)
                tried.add(mirror)
                try:
                    paper = self._fetch_with_retries(mirror, identifier)
                except BlockedError as exc:
                    last_error = exc
                    self._manager.mark_failure(
                        mirror,
                        retry_after=self._settings.blocked_cooldown,
                    )
                except (NotFoundError, PdfValidationError) as exc:
                    last_error = exc
                    self._manager.mark_failure(mirror)
                except (RetryableError, requests.RequestException) as exc:
                    last_error = exc
                    self._manager.mark_failure(
                        mirror, retry_after=getattr(exc, "retry_after", None)
                    )
                else:
                    self._manager.mark_success(mirror)
                    return paper
        except AllMirrorsUnavailable:
            if last_error is None:
                raise
            raise AllMirrorsUnavailable(
                f"no sci-hub mirror available for {identifier}: {last_error}"
            ) from last_error

    def download(self, pdf_url: str, output_path: str | Path) -> Path:
        return self.download_result(pdf_url, output_path).path

    def download_result(
        self, pdf_url: str, output_path: str | Path
    ) -> DownloadResult:
        path = Path(output_path).expanduser()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DownloadError(
                f"could not create {path.parent}: {exc}", stage="write"
            ) from exc

        attempts: list[dict[str, object]] = []
        for candidate in self._download_candidates(pdf_url):
            try:
                response = self._download_request(candidate)
            except requests.RequestException as exc:
                attempts.append(
                    {"url": candidate, "error": f"{type(exc).__name__}: {exc}"}
                )
                continue
            content_type = response.headers.get("Content-Type", "")
            if response.status_code not in (200, 206):
                attempts.append(
                    {
                        "url": candidate,
                        "status": response.status_code,
                        "content_type": content_type,
                    }
                )
                continue
            if not self._looks_like_pdf(response):
                attempts.append(
                    {
                        "url": candidate,
                        "status": response.status_code,
                        "content_type": content_type,
                        "error": "response is not a PDF",
                    }
                )
                continue
            try:
                path.write_bytes(response.content)
            except OSError as exc:
                raise DownloadError(
                    f"could not write {path}: {exc}",
                    stage="write",
                    attempts=attempts,
                ) from exc
            return DownloadResult(
                path=path,
                url=candidate,
                mirror=urlparse(candidate).netloc,
            )

        message = f"could not download {pdf_url}; tried {len(attempts)} URL(s)"
        if not self._manager.available():
            message += "; all mirrors are cooling down"
        raise DownloadError(message, stage="download", attempts=attempts)

    def _download_candidates(self, pdf_url: str) -> list[str]:
        parsed = urlparse(pdf_url)
        path = parsed.path
        if path and not path.startswith("/"):
            path = "/" + path
        paths = [path]
        if "/storage/" in path:
            paths.append(path.replace("/storage/", "/download/", 1))

        candidates: list[str] = []
        seen: set[str] = set()

        def add(url: str) -> None:
            if url not in seen:
                seen.add(url)
                candidates.append(url)

        add(pdf_url)
        for candidate_path in paths[1:]:
            add(parsed._replace(path=candidate_path, fragment="").geturl())

        if parsed.netloc.endswith("sci-net.xyz"):
            return candidates

        for mirror in self._manager.available():
            for candidate_path in paths:
                add(f"{mirror}{candidate_path}")
        return candidates

    def _fetch_scinet(self, identifier: str) -> Paper | None:
        if not self._settings.scinet_enabled:
            return None
        url = f"{self._settings.scinet_base}/{identifier.lstrip('/')}"
        try:
            self._limiter.acquire()
            response = self._session.get(
                url,
                timeout=self._settings.timeout,
                verify=self._settings.verify_tls,
            )
            if response.status_code != 200:
                return None
            article = parse_article(response.content, response.url or url)
            if article is None:
                return None
            if not self._validate_pdf(article.pdf_url):
                return None
        except requests.RequestException:
            return None
        return Paper(
            doi=identifier,
            title=article.title,
            pdf_url=article.pdf_url,
            status="success",
        )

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
        self._raise_if_blocked(mirror, response)
        self._classify(response, mirror, identifier)
        response = self._unlock(mirror, url, response)

        if self._looks_like_pdf(response):
            return Paper(doi=identifier, pdf_url=url, status="success")

        soup = BeautifulSoup(response.content, "html.parser")
        pdf_url = self._resolve_pdf_url(response.url or url, soup)
        if not pdf_url:
            raise NotFoundError(f"no pdf link on {mirror}")

        if not self._validate_pdf(pdf_url):
            raise PdfValidationError(f"{mirror} served a non-PDF response")

        title, author, year = self._parse_metadata(soup)
        return Paper(
            doi=identifier,
            title=title,
            author=author,
            year=year,
            pdf_url=pdf_url,
            status="success",
        )

    def _unlock(
        self, mirror: str, url: str, response: requests.Response
    ) -> requests.Response:
        urls = altcha.parse_challenge_urls(response.text, response.url or url)
        if urls is None:
            return response
        if not self._settings.solve_captcha:
            raise BlockedError(
                f"{mirror} requires an altcha challenge",
                mirror=mirror,
                kind="altcha",
            )
        challenge_url, solution_url = urls
        challenge_response = self._raw_get(mirror, challenge_url)
        try:
            payload = challenge_response.json()
            encoded = altcha.solve(payload, deadline=self._settings.captcha_deadline)
        except (ValueError, AltchaError) as exc:
            raise BlockedError(
                f"{mirror} altcha failed: {exc}", mirror=mirror, kind="altcha"
            ) from exc
        submitted = self._raw_post(mirror, solution_url, json={"captcha": encoded})
        try:
            success = bool(submitted.json().get("success"))
        except ValueError:
            success = False
        if submitted.status_code != 200 or not success:
            raise BlockedError(
                f"{mirror} rejected the altcha solution",
                mirror=mirror,
                kind="altcha",
            )
        return self._request(mirror, url)

    def _request(self, mirror: str, url: str) -> requests.Response:
        self._acquire(mirror)
        return self._session.get(
            url,
            timeout=self._settings.timeout,
            verify=self._settings.verify_tls,
            allow_redirects=True,
        )

    def _raw_get(self, mirror: str, url: str) -> requests.Response:
        self._acquire(mirror)
        return self._session.get(
            url,
            timeout=self._settings.timeout,
            verify=self._settings.verify_tls,
            allow_redirects=True,
        )

    def _raw_post(self, mirror: str, url: str, **kwargs: object) -> requests.Response:
        self._acquire(mirror)
        return self._session.post(
            url,
            timeout=self._settings.timeout,
            verify=self._settings.verify_tls,
            allow_redirects=False,
            **kwargs,
        )

    def _acquire(self, mirror: str) -> None:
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

    def _download_request(self, url: str) -> requests.Response:
        self._limiter.acquire()
        return self._session.get(
            url,
            timeout=self._settings.timeout,
            verify=self._settings.verify_tls,
            allow_redirects=True,
        )

    def _validate_pdf(self, pdf_url: str) -> bool:
        self._limiter.acquire()
        response = self._session.get(
            pdf_url,
            headers={"Range": "bytes=0-4"},
            timeout=self._settings.timeout,
            verify=self._settings.verify_tls,
            allow_redirects=True,
        )
        return response.status_code in (200, 206) and response.content.startswith(b"%PDF")

    @staticmethod
    def _raise_if_blocked(mirror: str, response: requests.Response) -> None:
        html = response.text.lower()
        if any(marker in html for marker in _DDOS_GUARD_MARKERS):
            raise BlockedError(
                f"{mirror} is behind a DDoS-Guard JS challenge",
                mirror=mirror,
                kind="ddos-guard",
            )
        if response.status_code == 403:
            raise BlockedError(
                f"{mirror} returned HTTP 403",
                mirror=mirror,
                kind="http-403",
            )

    @staticmethod
    def _classify(response: requests.Response, mirror: str, identifier: str) -> None:
        status = response.status_code
        if status == 200:
            return
        if status == 429:
            raise RetryableError(
                f"rate limited by {mirror}",
                retry_after=SciHubClient._retry_after(response),
            )
        if 500 <= status <= 599:
            raise RetryableError(f"{mirror} returned HTTP {status}")
        if status == 403:
            raise BlockedError(
                f"{mirror} returned HTTP 403", mirror=mirror, kind="http-403"
            )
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
    def _resolve_pdf_url(base_url: str, soup: BeautifulSoup) -> str | None:
        candidate: str | None = None
        meta = soup.find("meta", attrs={"name": "citation_pdf_url"})
        if meta is not None:
            candidate = meta.get("content")
        if not candidate:
            obj = soup.find("object")
            if obj is not None:
                candidate = obj.get("data")
        if not candidate:
            embed = soup.find("embed")
            if embed is not None:
                candidate = embed.get("src")
        if not candidate:
            iframe = soup.find("iframe")
            if iframe is not None:
                candidate = iframe.get("src")
        if not candidate:
            for anchor in soup.find_all("a"):
                href = anchor.get("href", "")
                if "/download/" in href or ".pdf" in href.lower():
                    candidate = href
                    break
        if not candidate:
            return None
        candidate = candidate.split("#", 1)[0]
        if candidate.startswith("//"):
            return "https:" + candidate
        if candidate.startswith(("http://", "https://")):
            return candidate
        return urljoin(base_url, candidate)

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
