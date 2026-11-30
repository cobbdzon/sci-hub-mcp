import base64
import hashlib
import json

import pytest
from conftest import ALTCHA_HTML

from sci_hub_mcp import altcha, scinet
from sci_hub_mcp.errors import AltchaError


def test_parse_challenge_urls():
    urls = altcha.parse_challenge_urls(
        ALTCHA_HTML.decode(), "https://a.test/10.1/x"
    )
    assert urls == (
        "https://a.test/captcha/challenge/77",
        "https://a.test/captcha/solution/77",
    )


def test_parse_challenge_urls_returns_none_for_plain_page():
    assert (
        altcha.parse_challenge_urls("<html>no widget</html>", "https://a.test")
        is None
    )


def test_solve_known_challenge():
    salt = "abc?expires=1&"
    target = hashlib.sha256(f"{salt}42".encode()).hexdigest()
    payload = {
        "algorithm": "SHA-256",
        "challenge": target,
        "salt": salt,
        "signature": "sig",
        "maxNumber": 1000,
    }
    encoded = altcha.solve(payload)
    solution = json.loads(base64.b64decode(encoded))
    assert solution["number"] == 42
    assert solution["salt"] == salt
    assert solution["challenge"] == target
    assert solution["signature"] == "sig"
    assert solution["took"] >= 0


def test_solve_rejects_unknown_algorithm():
    with pytest.raises(AltchaError):
        altcha.solve(
            {
                "algorithm": "MD5",
                "challenge": "x",
                "salt": "y",
                "signature": "z",
                "maxNumber": 10,
            }
        )


def test_solve_reports_missing_solution():
    with pytest.raises(AltchaError):
        altcha.solve(
            {
                "algorithm": "SHA-256",
                "challenge": "0" * 64,
                "salt": "salt",
                "signature": "sig",
                "maxNumber": 10,
            }
        )


def test_scinet_parse_article():
    article = scinet.parse_article(
        b'<html><head><title>Sci-Net: A Paper</title></head>'
        b'<body><iframe src="/storage/1/a.pdf#view=FitH"></iframe></body></html>',
        "https://sci-net.test/10.1/x",
    )
    assert article is not None
    assert article.title == "A Paper"
    assert article.pdf_url == "https://sci-net.test/storage/1/a.pdf"


def test_scinet_homepage_is_not_an_article():
    assert (
        scinet.parse_article(
            b'<html><head><title>Sci-Net</title></head><body></body></html>',
            "https://sci-net.test/10.1/x",
        )
        is None
    )
