"""Environment-driven settings for the Sci-Hub MCP server."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_MIRRORS = (
    "https://sci-hub.ru",
    "https://sci-hub.red",
    "https://sci-hub.st",
    "https://sci-hub.su",
    "https://sci-hub.box",
)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


@dataclass(frozen=True)
class Settings:
    mirrors: tuple[str, ...] = DEFAULT_MIRRORS
    timeout: float = 30.0
    max_retries: int = 2
    backoff_base: float = 1.0
    backoff_max: float = 30.0
    rate_interval: float = 1.0
    per_mirror_interval: float = 2.0
    mirror_cooldown: float = 300.0
    blocked_cooldown: float = 3600.0
    solve_captcha: bool = True
    captcha_deadline: float = 10.0
    scinet_enabled: bool = True
    scinet_base: str = "https://sci-net.xyz"
    verify_tls: bool = False
    crossref_timeout: float = 20.0
    crossref_mailto: str = ""
    keyword_pdf_limit: int = 3
    user_agent: str = DEFAULT_USER_AGENT

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        source = os.environ if env is None else env
        return cls(
            mirrors=_env_mirrors("SCI_HUB_MIRRORS", DEFAULT_MIRRORS, source),
            timeout=_env_float("SCI_HUB_TIMEOUT", 30.0, source),
            max_retries=_env_int("SCI_HUB_MAX_RETRIES", 2, source),
            backoff_base=_env_float("SCI_HUB_BACKOFF_BASE", 1.0, source),
            backoff_max=_env_float("SCI_HUB_BACKOFF_MAX", 30.0, source),
            rate_interval=_env_float("SCI_HUB_RATE_INTERVAL", 1.0, source),
            per_mirror_interval=_env_float("SCI_HUB_PER_MIRROR_INTERVAL", 2.0, source),
            mirror_cooldown=_env_float("SCI_HUB_MIRROR_COOLDOWN", 300.0, source),
            blocked_cooldown=_env_float("SCI_HUB_BLOCKED_COOLDOWN", 3600.0, source),
            solve_captcha=_env_bool("SCI_HUB_SOLVE_CAPTCHA", True, source),
            captcha_deadline=_env_float("SCI_HUB_CAPTCHA_DEADLINE", 10.0, source),
            scinet_enabled=_env_bool("SCI_HUB_SCINET_ENABLED", True, source),
            scinet_base=(
                source.get("SCI_HUB_SCINET_BASE", "https://sci-net.xyz")
                .strip()
                .rstrip("/")
                or "https://sci-net.xyz"
            ),
            verify_tls=_env_bool("SCI_HUB_VERIFY_TLS", False, source),
            crossref_timeout=_env_float("SCI_HUB_CROSSREF_TIMEOUT", 20.0, source),
            crossref_mailto=source.get("SCI_HUB_CROSSREF_MAILTO", ""),
            keyword_pdf_limit=_env_int("SCI_HUB_KEYWORD_PDF_LIMIT", 3, source),
            user_agent=source.get("SCI_HUB_USER_AGENT", DEFAULT_USER_AGENT),
        )


def _env_float(name: str, default: float, env: Mapping[str, str]) -> float:
    raw = env.get(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc


def _env_int(name: str, default: int, env: Mapping[str, str]) -> int:
    raw = env.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc


def _env_bool(name: str, default: bool, env: Mapping[str, str]) -> bool:
    raw = env.get(name)
    if raw is None:
        return default
    value = str(raw).strip().lower()
    if value in _TRUE_VALUES:
        return True
    if value in _FALSE_VALUES:
        return False
    raise ValueError(f"{name} must be a boolean, got {raw!r}")


def _env_mirrors(
    name: str, default: tuple[str, ...], env: Mapping[str, str]
) -> tuple[str, ...]:
    raw = env.get(name)
    if raw is None:
        return default
    mirrors: list[str] = []
    for entry in raw.split(","):
        item = entry.strip().rstrip("/")
        if not item:
            continue
        if "://" not in item:
            item = f"https://{item}"
        mirrors.append(item)
    if not mirrors:
        raise ValueError(f"{name} must contain at least one mirror")
    return tuple(mirrors)
