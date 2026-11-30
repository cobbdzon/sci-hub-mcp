"""High-level operations used by the MCP tools."""

from __future__ import annotations

import logging

import requests

from .client import SciHubClient
from .config import Settings
from .crossref import CrossrefClient
from .downloads import parse_download_input
from .errors import (
    AllMirrorsUnavailable,
    BlockedError,
    DownloadError,
    RetryableError,
    SciHubError,
)
from .models import Paper

logger = logging.getLogger(__name__)


class Service:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        crossref: CrossrefClient | None = None,
        client: SciHubClient | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.crossref = crossref or CrossrefClient(self.settings)
        self.client = client or SciHubClient(self.settings)

    def search_by_doi(self, doi: str) -> dict[str, str]:
        try:
            return self.client.fetch(doi).to_dict()
        except AllMirrorsUnavailable as exc:
            logger.warning("DOI search failed for %s: %s", doi, exc)
            if isinstance(exc.__cause__, BlockedError):
                return Paper.blocked(doi, str(exc)).to_dict()
            return Paper.not_found(doi, str(exc)).to_dict()
        except BlockedError as exc:
            logger.warning("DOI search blocked for %s: %s", doi, exc)
            return Paper.blocked(doi, str(exc)).to_dict()
        except SciHubError as exc:
            logger.warning("DOI search failed for %s: %s", doi, exc)
            return Paper.not_found(doi, str(exc)).to_dict()
        except Exception as exc:
            logger.exception("Unexpected DOI search failure for %s", doi)
            return Paper.not_found(doi, f"unexpected error: {exc}").to_dict()

    def get_metadata(self, doi: str) -> dict[str, str]:
        result = self.search_by_doi(doi)
        if result["status"] == "success":
            return result
        try:
            item = self.crossref.lookup_doi(doi)
        except (requests.RequestException, RetryableError):
            return result
        if item is None:
            return result
        return Paper(
            doi=item.doi or doi,
            title=item.title,
            author=item.author,
            year=item.year,
            status="metadata_only",
            error=result["error"],
        ).to_dict()

    def search_by_title(self, title: str) -> dict[str, str]:
        item = self.crossref.lookup_title(title)
        if item is None:
            return Paper.not_found(
                title, "no DOI found on CrossRef", doi=False
            ).to_dict()
        result = self.search_by_doi(item.doi)
        for key, value in (
            ("title", item.title),
            ("author", item.author),
            ("year", item.year),
        ):
            if value:
                result[key] = value
        return result

    def search_by_keyword(
        self, keyword: str, num_results: int = 10
    ) -> list[dict[str, str]]:
        limit = max(1, int(num_results))
        try:
            items = self.crossref.search(keyword, rows=limit)
        except (requests.RequestException, RetryableError) as exc:
            logger.warning("CrossRef keyword search failed: %s", exc)
            return []

        papers: list[Paper] = []
        for index, item in enumerate(items[:limit]):
            paper = Paper(
                doi=item.doi,
                title=item.title,
                author=item.author,
                year=item.year,
                status="metadata_only",
            )
            if index < self.settings.keyword_pdf_limit:
                try:
                    paper = self.client.fetch(item.doi)
                    for key, value in (
                        ("title", item.title),
                        ("author", item.author),
                        ("year", item.year),
                    ):
                        if value:
                            setattr(paper, key, value)
                except Exception as exc:
                    logger.warning("PDF fetch failed for %s: %s", item.doi, exc)
                    paper.error = str(exc)
            papers.append(paper)
        return [paper.to_dict() for paper in papers]

    def download_pdf(self, pdf_url: str, output_path: str) -> dict[str, object]:
        target = parse_download_input(pdf_url)
        if target.kind == "doi":
            resolved = self.search_by_doi(target.value)
            if resolved["status"] != "success" or not resolved["pdf_url"]:
                raise DownloadError(
                    f"could not resolve {target.value}: "
                    f"{resolved['status']}: {resolved['error']}",
                    stage="resolve",
                    status=resolved["status"],
                )
            resolved_url = resolved["pdf_url"]
        else:
            resolved_url = target.value

        result = self.client.download_result(resolved_url, output_path)
        return {
            "ok": True,
            "path": str(result.path),
            "pdf_url": result.url,
            "mirror": result.mirror,
            "input": pdf_url,
            "message": f"PDF successfully downloaded to {result.path}",
        }


_service: Service | None = None


def get_service() -> Service:
    global _service
    if _service is None:
        _service = Service()
    return _service


def search_by_doi(doi: str) -> dict[str, str]:
    return get_service().search_by_doi(doi)


def search_by_title(title: str) -> dict[str, str]:
    return get_service().search_by_title(title)


def search_by_keyword(keyword: str, num_results: int = 10) -> list[dict[str, str]]:
    return get_service().search_by_keyword(keyword, num_results)


def get_paper_metadata(doi: str) -> dict[str, str]:
    return get_service().get_metadata(doi)


def download_pdf(pdf_url: str, output_path: str) -> dict[str, object]:
    return get_service().download_pdf(pdf_url, output_path)
