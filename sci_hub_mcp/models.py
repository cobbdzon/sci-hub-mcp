"""Stable result shapes returned by the package."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Paper:
    doi: str = ""
    title: str = ""
    author: str = ""
    year: str = ""
    pdf_url: str = ""
    status: str = "success"  # "success" | "metadata_only" | "not_found" | "blocked"
    error: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "doi": self.doi,
            "title": self.title,
            "author": self.author,
            "year": self.year,
            "pdf_url": self.pdf_url,
            "status": self.status,
            "error": self.error,
        }

    @classmethod
    def not_found(
        cls, identifier: str, error: str = "", *, doi: bool = True
    ) -> Paper:
        return cls(doi=identifier if doi else "", status="not_found", error=error)

    @classmethod
    def blocked(cls, identifier: str, error: str = "") -> Paper:
        return cls(doi=identifier, status="blocked", error=error)


@dataclass(frozen=True)
class DownloadResult:
    path: Path
    url: str
    mirror: str
