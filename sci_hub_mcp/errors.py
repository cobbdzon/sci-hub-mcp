"""Exception hierarchy for the Sci-Hub MCP server."""


class SciHubError(Exception):
    """Base class for every error raised by this package."""


class NotFoundError(SciHubError):
    """Permanent for the mirror that produced it: no PDF link or 404."""


class BlockedError(SciHubError):
    """The mirror is behind an anti-bot gate or refused the request.

    mirror: base URL of the mirror that blocked us.
    kind: "ddos-guard" | "altcha" | "http-403".
    """

    def __init__(self, message: str, *, mirror: str = "", kind: str = "") -> None:
        super().__init__(message)
        self.mirror = mirror
        self.kind = kind


class AltchaError(BlockedError):
    """The Altcha challenge could not be parsed or solved."""


class CaptchaRequiredError(SciHubError):
    """Permanent for the mirror: it served a CAPTCHA / 403."""


class PdfValidationError(SciHubError):
    """Permanent for the mirror: response body is not a PDF."""


class RetryableError(SciHubError):
    """Transient. Retry the same mirror, then disable it.

    retry_after: seconds requested by the server (Retry-After), else None.
    """

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class AllMirrorsUnavailable(SciHubError):
    """Every configured mirror is disabled or already tried this call."""


class DownloadError(SciHubError):
    """A PDF could not be written to disk from any candidate URL."""
