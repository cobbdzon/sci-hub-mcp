"""Stable result shape returned by every MCP tool."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Paper:
    doi: str = ""
    title: str = ""
    author: str = ""
    year: str = ""
    pdf_url: str = ""
    status: str = "success"  # "success" | "metadata_only" | "not_found"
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
