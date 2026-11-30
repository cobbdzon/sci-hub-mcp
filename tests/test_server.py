import asyncio

from sci_hub_mcp import server
from sci_hub_mcp.errors import DownloadError


def test_download_tool_returns_structured_success(monkeypatch):
    def fake(pdf_url, output_path):
        return {
            "ok": True,
            "path": output_path,
            "pdf_url": "https://a.test/x.pdf",
            "mirror": "a.test",
            "input": pdf_url,
            "message": f"PDF successfully downloaded to {output_path}",
        }

    monkeypatch.setattr(server.service, "download_pdf", fake)
    result = asyncio.run(server.download_scihub_pdf("10.1/x", "/tmp/x.pdf"))
    assert result["ok"] is True
    assert result["path"] == "/tmp/x.pdf"
    assert result["input"] == "10.1/x"


def test_download_tool_reports_resolve_failure(monkeypatch):
    def fake(pdf_url, output_path):
        raise DownloadError(
            "no mirror", stage="resolve", status="not_found", attempts=[]
        )

    monkeypatch.setattr(server.service, "download_pdf", fake)
    result = asyncio.run(server.download_scihub_pdf("10.1/x", "/tmp/x.pdf"))
    assert result["ok"] is False
    assert result["stage"] == "resolve"
    assert result["status"] == "not_found"
    assert result["input"] == "10.1/x"
    assert result["output_path"] == "/tmp/x.pdf"


def test_download_tool_reports_unexpected_failure(monkeypatch):
    def fake(pdf_url, output_path):
        raise RuntimeError("boom")

    monkeypatch.setattr(server.service, "download_pdf", fake)
    result = asyncio.run(server.download_scihub_pdf("10.1/x", "/tmp/x.pdf"))
    assert result["ok"] is False
    assert result["stage"] == "unexpected"
    assert "boom" in result["error"]
