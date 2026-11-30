import pytest

from sci_hub_mcp.downloads import DownloadTarget, parse_download_input
from sci_hub_mcp.errors import DownloadError


@pytest.mark.parametrize(
    ("raw", "doi"),
    [
        ("10.1016/j.retrec.2020.100839", "10.1016/j.retrec.2020.100839"),
        (
            "https://doi.org/10.1016/j.retrec.2020.100839",
            "10.1016/j.retrec.2020.100839",
        ),
        (
            "https://dx.doi.org/10.1016/j.retrec.2020.100839",
            "10.1016/j.retrec.2020.100839",
        ),
        (
            "https://sci-hub.st/10.1016/j.retrec.2020.100839",
            "10.1016/j.retrec.2020.100839",
        ),
        (
            "https://sci-hub.se/10.1016/j.retrec.2020.100839",
            "10.1016/j.retrec.2020.100839",
        ),
        (
            "https://sci-net.xyz/10.1016/j.retrec.2020.100839",
            "10.1016/j.retrec.2020.100839",
        ),
        (
            "sci-hub.st/10.1016/j.retrec.2020.100839",
            "10.1016/j.retrec.2020.100839",
        ),
        ("  10.1016/j.retrec.2020.100839  ", "10.1016/j.retrec.2020.100839"),
    ],
)
def test_doi_inputs(raw, doi):
    assert parse_download_input(raw) == DownloadTarget("doi", doi)


@pytest.mark.parametrize(
    "raw",
    [
        "https://sci-hub.red/storage/triplet/8098/x.pdf",
        "https://sci-hub.st/download/zero/8098/x.pdf",
        "https://sci-net.xyz/storage/1/a.pdf#view=FitH",
        "sci-hub.st/download/zero/8098/x.pdf",
        "https://example.test/paper.pdf",
        "//sci-hub.st/download/zero/8098/x.pdf",
    ],
)
def test_pdf_inputs(raw):
    target = parse_download_input(raw)
    assert target.kind == "pdf"
    assert target.value.startswith("http")


@pytest.mark.parametrize(
    "raw", ["", "   ", "not a doi", "https://example.test/paper"]
)
def test_unknown_inputs(raw):
    with pytest.raises(DownloadError) as info:
        parse_download_input(raw)
    assert info.value.stage == "input"
