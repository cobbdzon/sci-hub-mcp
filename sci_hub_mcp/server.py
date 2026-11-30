"""FastMCP tools exposed to MCP clients."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import service
from .errors import DownloadError

logger = logging.getLogger(__name__)

mcp = FastMCP("scihub")


@mcp.tool()
async def search_scihub_by_doi(doi: str) -> dict[str, Any]:
    """
    Search for a paper on Sci-Hub using its DOI (Digital Object Identifier).

    Args:
        doi (str): The Digital Object Identifier of the paper, a unique alphanumeric string
             that identifies academic, professional, and scientific content
             (e.g., "10.1038/nature09492").

    Returns:
        Dict[str, Any]: Dictionary containing paper information including:
            - title: The title of the paper
            - author: The author(s) of the paper
            - year: Publication year
            - pdf_url: URL to download the PDF if available
            - status: success, metadata_only, or not_found
            - error: Error message if the search failed
    """
    logger.info("Searching for paper with DOI: %s", doi)
    try:
        return await asyncio.to_thread(service.search_by_doi, doi)
    except Exception as exc:
        return {"error": f"An error occurred while searching by DOI: {exc}"}


@mcp.tool()
async def search_scihub_by_title(title: str) -> dict[str, Any]:
    """
    Search for a paper on Sci-Hub using its title.

    Args:
        title (str): The full or partial title of the academic paper to search for.
               More specific and complete titles will yield more accurate results.

    Returns:
        Dict[str, Any]: Dictionary containing paper information including:
            - title: The title of the paper
            - author: The author(s) of the paper
            - year: Publication year
            - pdf_url: URL to download the PDF if available
            - status: success, metadata_only, or not_found
            - error: Error message if the search failed
    """
    logger.info("Searching for paper with title: %s", title)
    try:
        return await asyncio.to_thread(service.search_by_title, title)
    except Exception as exc:
        return {"error": f"An error occurred while searching by title: {exc}"}


@mcp.tool()
async def search_scihub_by_keyword(
    keyword: str, num_results: int = 10
) -> list[dict[str, Any]]:
    """
    Search for papers on Sci-Hub using a keyword.

    Args:
        keyword (str): The keyword or search term to use for finding relevant papers.
                 Can be a subject, concept, or any term related to the research area.
        num_results (int, optional): Maximum number of search results to return.
                      Defaults to 10. Higher values may increase search time.

    Returns:
        List[Dict[str, Any]]: A list of dictionaries, each containing information about a paper:
            - title: The title of the paper
            - author: The author(s) of the paper
            - year: Publication year
            - doi: Digital Object Identifier if available
            - pdf_url: URL to download the PDF if available
            - status: success, metadata_only, or not_found
            - error: Error message if the search failed
    """
    logger.info("Searching for papers with keyword: %s, number of results: %s", keyword, num_results)
    try:
        return await asyncio.to_thread(service.search_by_keyword, keyword, num_results)
    except Exception as exc:
        return [{"error": f"An error occurred while searching by keyword: {exc}"}]


@mcp.tool()
async def download_scihub_pdf(pdf_url: str, output_path: str) -> dict[str, Any]:
    """
    Download a paper PDF from Sci-Hub.

    Args:
        pdf_url (str): A DOI (e.g. "10.1038/nature09492"), a
            https://doi.org/... URL, a Sci-Hub article URL, or a direct PDF
            URL from a search result. A DOI is resolved through the same
            Sci-Net and mirror path as search_scihub_by_doi.
        output_path (str): The file path where the downloaded PDF should be
            saved. Should include the filename with a .pdf extension.

    Returns:
        Dict[str, Any]: On success, {"ok": True, "path": ..., "pdf_url": ...,
        "mirror": ..., "input": ..., "message": ...}. On failure,
        {"ok": False, "stage": "input" | "resolve" | "download" | "write" |
        "unexpected", "error": ..., "status": ..., "attempts": [...],
        "input": ..., "output_path": ...}.
    """
    logger.info("Attempting to download PDF from %s to %s", pdf_url, output_path)
    try:
        return await asyncio.to_thread(service.download_pdf, pdf_url, output_path)
    except DownloadError as exc:
        return {
            "ok": False,
            "stage": exc.stage,
            "error": str(exc),
            "status": exc.status,
            "attempts": exc.attempts,
            "input": pdf_url,
            "output_path": output_path,
        }
    except Exception as exc:
        logger.exception("Unexpected download failure")
        return {
            "ok": False,
            "stage": "unexpected",
            "error": f"{type(exc).__name__}: {exc}",
            "input": pdf_url,
            "output_path": output_path,
        }


@mcp.tool()
async def get_paper_metadata(doi: str) -> dict[str, Any]:
    """
    Get metadata information for a paper using its DOI.

    Args:
        doi (str): The Digital Object Identifier of the academic paper
             (e.g., "10.1038/nature09492").

    Returns:
        Dict[str, Any]: Dictionary containing paper metadata including:
            - doi: The DOI of the paper
            - title: The title of the paper
            - author: The author(s) of the paper
            - year: Publication year
            - pdf_url: URL to download the PDF if available
            - status: success, metadata_only, or not_found
            - error: Error message if retrieval failed
    """
    logger.info("Getting metadata for paper with DOI: %s", doi)
    try:
        return await asyncio.to_thread(service.get_paper_metadata, doi)
    except Exception as exc:
        return {"error": f"An error occurred while getting metadata: {exc}"}
