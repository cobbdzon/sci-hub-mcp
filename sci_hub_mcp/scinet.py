"""Sci-Net article parsing. Sci-Net PDFs live on open storage URLs."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urljoin

from bs4 import BeautifulSoup


@dataclass(frozen=True)
class SciNetArticle:
    title: str
    pdf_url: str


def parse_article(html: bytes | str, page_url: str) -> SciNetArticle | None:
    """Return the article title and PDF URL, or None for the sci-net homepage."""
    soup = BeautifulSoup(html, "html.parser")
    title_tag = soup.find("title")
    title = title_tag.get_text(" ", strip=True) if title_tag is not None else ""
    if not title.startswith("Sci-Net:"):
        return None
    for tag_name, attribute in (
        ("iframe", "src"),
        ("object", "data"),
        ("embed", "src"),
    ):
        node = soup.find(tag_name)
        if node is None:
            continue
        value = node.get(attribute)
        if value:
            return SciNetArticle(
                title=title.removeprefix("Sci-Net:").strip(),
                pdf_url=urljoin(page_url, value.split("#", 1)[0]),
            )
    return None
