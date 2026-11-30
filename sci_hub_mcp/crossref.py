"""DOI and metadata lookups against the CrossRef REST API."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

import requests

from .config import Settings
from .errors import RetryableError
from .rate_limit import RateLimiter

CROSSREF_API = "https://api.crossref.org/works"


@dataclass
class CrossrefItem:
    doi: str
    title: str = ""
    author: str = ""
    year: str = ""


class CrossrefClient:
    def __init__(
        self,
        settings: Settings,
        *,
        limiter: RateLimiter | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self._settings = settings
        self._limiter = limiter or RateLimiter(settings.rate_interval)
        self._session = session or requests.Session()
        self._session.headers.update({"User-Agent": settings.user_agent})

    def lookup_doi(self, doi: str) -> CrossrefItem | None:
        self._limiter.acquire()
        params: dict[str, object] = {}
        if self._settings.crossref_mailto:
            params["mailto"] = self._settings.crossref_mailto
        response = self._session.get(
            f"{CROSSREF_API}/{quote(doi.strip(), safe='/')}",
            params=params,
            timeout=self._settings.crossref_timeout,
        )
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise RetryableError(f"crossref returned HTTP {response.status_code}")
        return self._parse_item(response.json().get("message", {}))

    def lookup_title(self, title: str) -> CrossrefItem | None:
        items = self._get(
            {
                "query.title": title,
                "rows": 1,
                "select": "DOI,title,author,issued,published-print",
            }
        )
        for item in items:
            parsed = self._parse_item(item)
            if parsed is not None:
                return parsed
        return None

    def search(self, keyword: str, rows: int = 10) -> list[CrossrefItem]:
        items = self._get(
            {
                "query": keyword,
                "rows": max(1, rows),
                "select": "DOI,title,author,issued,published-print",
            }
        )
        results: list[CrossrefItem] = []
        for item in items:
            parsed = self._parse_item(item)
            if parsed is not None and parsed.doi:
                results.append(parsed)
        return results

    def _get(self, params: dict[str, object]) -> list[dict]:
        self._limiter.acquire()
        query = dict(params)
        if self._settings.crossref_mailto:
            query["mailto"] = self._settings.crossref_mailto
        response = self._session.get(
            CROSSREF_API,
            params=query,
            timeout=self._settings.crossref_timeout,
        )
        if response.status_code != 200:
            raise RetryableError(f"crossref returned HTTP {response.status_code}")
        return response.json().get("message", {}).get("items", [])

    @staticmethod
    def _parse_item(item: dict) -> CrossrefItem | None:
        doi = item.get("DOI", "")
        if not doi:
            return None

        raw_title = item.get("title", "")
        if isinstance(raw_title, list):
            title = raw_title[0] if raw_title else ""
        else:
            title = raw_title or ""

        names: list[str] = []
        for author in item.get("author", []) or []:
            family = author.get("family", "")
            given = author.get("given", "")
            name = f"{family}, {given}".strip(", ")
            if name:
                names.append(name)

        year = ""
        for key in ("published-print", "issued", "published-online"):
            date_parts = item.get(key, {}).get("date-parts", [])
            if date_parts and date_parts[0] and date_parts[0][0] is not None:
                year = str(date_parts[0][0])
                break

        return CrossrefItem(
            doi=doi,
            title=title,
            author="; ".join(names),
            year=year,
        )
