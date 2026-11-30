"""Normalise the input shapes accepted by download_scihub_pdf."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

from .errors import DownloadError

_DOI = re.compile(r"10\.\d{4,9}/[^\s?#\"'<>]+", re.IGNORECASE)
_PDF_PATH = re.compile(r"\.pdf$|/download/|/storage/", re.IGNORECASE)
_BARE_HOSTS = (
    "sci-hub.",
    "www.sci-hub.",
    "sci-net.",
    "www.sci-net.",
    "doi.org/",
    "dx.doi.org/",
    "www.doi.org/",
)


@dataclass(frozen=True)
class DownloadTarget:
    kind: str  # "doi" | "pdf"
    value: str


def parse_download_input(raw: str) -> DownloadTarget:
    """Return a DOI or direct PDF URL from common caller inputs."""
    text = (raw or "").strip()
    if not text:
        raise DownloadError(
            "input is empty; pass a DOI, a https://doi.org/... URL, a Sci-Hub "
            "article URL, or a direct PDF URL",
            stage="input",
        )

    if text.startswith("//"):
        text = "https:" + text
    elif text.lower().startswith(_BARE_HOSTS):
        text = "https://" + text

    parsed = urlparse(text)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        path = unquote(parsed.path)
        if _PDF_PATH.search(path):
            return DownloadTarget("pdf", text)
        if parsed.netloc.lower() in ("doi.org", "www.doi.org", "dx.doi.org"):
            doi = path.lstrip("/").rstrip("/.,;")
            if _DOI.fullmatch(doi):
                return DownloadTarget("doi", doi)
        match = _DOI.search(path)
        if match is not None:
            return DownloadTarget("doi", match.group(0).rstrip("/.,;"))
        raise DownloadError(
            f"could not find a DOI or a PDF link in {raw!r}; pass a DOI, a "
            "https://doi.org/... URL, a Sci-Hub article URL, or a direct PDF URL",
            stage="input",
        )

    match = _DOI.search(text)
    if match is not None:
        return DownloadTarget("doi", match.group(0).rstrip("/.,;"))
    raise DownloadError(
        f"{raw!r} is not a DOI or a PDF URL; pass a DOI, a https://doi.org/... "
        "URL, a Sci-Hub article URL, or a direct PDF URL",
        stage="input",
    )
