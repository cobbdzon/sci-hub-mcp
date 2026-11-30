"""Altcha proof-of-work challenge parsing and solving."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
from urllib.parse import urljoin

from .errors import AltchaError

MAX_ITERATIONS = 2_000_000
_CHECK_INTERVAL = 4096

_CHALLENGE_URL = re.compile(r"challengeurl\s*=\s*[\"']([^\"']+)[\"']")
_SOLUTION_URL = re.compile(r"[\"']([^\"']*/captcha/solution/[^\"']*)[\"']")


def is_altcha_page(html: str) -> bool:
    lowered = html.lower()
    return (
        "altcha-widget" in lowered
        or "/captcha/challenge" in lowered
        or "altcha.min.js" in lowered
    )


def parse_challenge_urls(html: str, page_url: str) -> tuple[str, str] | None:
    """Return (challenge_url, solution_url) from a Sci-Hub page."""
    if not is_altcha_page(html):
        return None
    match = _CHALLENGE_URL.search(html)
    if match is None:
        return None
    challenge_url = urljoin(page_url, match.group(1))
    solution_match = _SOLUTION_URL.search(html)
    if solution_match is not None:
        solution_url = urljoin(page_url, solution_match.group(1))
    else:
        identifier = challenge_url.rstrip("/").rsplit("/", 1)[-1]
        path = (
            f"/captcha/solution/{identifier}"
            if identifier.isdigit()
            else "/captcha/solution"
        )
        solution_url = urljoin(page_url, path)
    return challenge_url, solution_url


def solve(payload: dict, *, deadline: float = 10.0) -> str:
    """Brute-force an Altcha challenge and return the base64 solution payload."""
    algorithm = payload.get("algorithm", "")
    target = payload.get("challenge", "")
    salt = payload.get("salt", "")
    signature = payload.get("signature", "")
    if algorithm != "SHA-256" or not target or not salt:
        raise AltchaError(f"unsupported altcha challenge: {algorithm!r}")
    try:
        max_number = int(payload.get("maxNumber", 0))
    except (TypeError, ValueError) as exc:
        raise AltchaError("altcha challenge has no maxNumber") from exc
    if max_number < 0 or max_number > MAX_ITERATIONS:
        raise AltchaError(f"altcha maxNumber out of range: {max_number}")

    started = time.monotonic()
    number = None
    for candidate in range(max_number + 1):
        if hashlib.sha256(f"{salt}{candidate}".encode()).hexdigest() == target:
            number = candidate
            break
        if candidate % _CHECK_INTERVAL == 0 and time.monotonic() - started > deadline:
            raise AltchaError("altcha deadline exceeded")
    if number is None:
        raise AltchaError("altcha solution not found")

    solution = {
        "algorithm": algorithm,
        "challenge": target,
        "number": number,
        "salt": salt,
        "signature": signature,
        "took": int((time.monotonic() - started) * 1000),
    }
    raw = json.dumps(solution, separators=(",", ":")).encode()
    return base64.b64encode(raw).decode()
