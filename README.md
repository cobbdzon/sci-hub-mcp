# Sci-Hub MCP Server

Originally a fork of [Sci-Hub MCP Server](https://github.com/JackKuo666/Sci-Hub-MCP-Server)

An MCP server that lets AI assistants search academic papers by DOI, title or
keyword, retrieve metadata and download PDFs through Sci-Hub. It tries several
Sci-Hub mirrors in order, throttles requests and backs off automatically when a
mirror rate-limits or fails.

## Install

`uv` is required. Python 3.10 is pinned in `.python-version` and uv installs it
if needed.

```bash
git clone https://github.com/JackKuo666/Sci-Hub-MCP-Server.git
cd Sci-Hub-MCP-Server
uv sync
```

## Run

```bash
uv run python -m sci_hub_mcp
# or, after uv sync
uv run sci-hub-mcp
```

The server speaks MCP over stdio. Add it to your MCP client configuration:

```json
{
  "mcpServers": {
    "scihub": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "/absolute/path/to/sci-hub-mcp",
        "python",
        "-m",
        "sci_hub_mcp"
      ]
    }
  }
}
```

## Tools

| Tool | Description |
| --- | --- |
| `search_scihub_by_doi(doi)` | Find a paper by DOI and return its metadata and PDF URL. |
| `search_scihub_by_title(title)` | Resolve a title through CrossRef, then look up the paper by DOI. |
| `search_scihub_by_keyword(keyword, num_results=10)` | Search CrossRef and return metadata-first results. |
| `download_scihub_pdf(pdf_url, output_path)` | Download a PDF. Accepts a DOI, a `https://doi.org/...` URL, a Sci-Hub article URL, or a direct PDF URL. |
| `get_paper_metadata(doi)` | Return the same metadata shape as the DOI search. |

Every paper dictionary contains `doi`, `title`, `author`, `year`, `pdf_url`,
`status` and `error`. `status` is one of:

- `success` — a PDF link was found and validated;
- `metadata_only` — CrossRef metadata only; no PDF was fetched or available;
- `not_found` — no DOI or no working mirror could be found.
- `blocked` — Sci-Hub is behind an anti-bot gate (DDoS-Guard or Altcha) and no
  usable mirror was found; `error` names the host and the gate.

Keyword search returns CrossRef metadata for every result and fetches PDFs only
for the first `SCI_HUB_KEYWORD_PDF_LIMIT` results, so a broad query cannot
hammer the mirrors.

## Download inputs

`download_scihub_pdf` accepts any of:

- a DOI: `10.1016/j.retrec.2020.100839`
- a DOI URL: `https://doi.org/10.1016/j.retrec.2020.100839`
- a Sci-Hub article URL: `https://sci-hub.st/10.1016/j.retrec.2020.100839`
- a direct PDF URL: `https://sci-hub.red/storage/.../paper.pdf`

A DOI is resolved through the same Sci-Net and mirror path as
`search_scihub_by_doi`. A direct PDF URL is tried as given, then the same path is
tried on the other mirrors. `sci-hub.st` paths work this way even though `.st`
itself returns a DDoS-Guard 403 to this client.

On success the tool returns:

```json
{"ok": true, "path": "/tmp/paper.pdf", "pdf_url": "...",
 "mirror": "sci-hub.red", "input": "10.1016/..."}
```

On failure it returns a stage and, for download failures, every URL tried:

```json
{"ok": false, "stage": "resolve", "status": "not_found",
 "error": "...", "input": "..."}
{"ok": false, "stage": "download", "error": "...",
 "attempts": [{"url": "...", "status": 403}]}
```

`stage` is one of `input`, `resolve`, `download`, `write`, or `unexpected`.

## Sources

A DOI is looked up in this order:

1. `https://sci-net.xyz/<doi>` — open HTML, open PDF storage. Newer papers are
   often redirected here by Sci-Hub. A DOI sci-net does not have returns the
   sci-net homepage, which is treated as a miss and skipped.
2. The mirrors in `SCI_HUB_MIRRORS`.

`sci-hub.ru` and `sci-hub.red` serve an Altcha SHA-256 proof-of-work page. The
server solves it automatically when `SCI_HUB_SOLVE_CAPTCHA` is true.
`sci-hub.st`, `sci-hub.su` and `sci-hub.box` are behind a DDoS-Guard JavaScript
challenge that this client does not execute. They are reported as `blocked` and
parked for `SCI_HUB_BLOCKED_COOLDOWN` seconds instead of being retried on every
search.

## Mirrors and rate limiting

Mirrors are tried in the order listed in `SCI_HUB_MIRRORS`. A transient failure
(connection error, HTTP 429 or 5xx) is retried with exponential backoff; once
the retries are exhausted the mirror is parked for `SCI_HUB_MIRROR_COOLDOWN`
seconds, or for the duration of the server's `Retry-After` header, and the next
mirror is tried. Permanent failures (404, CAPTCHA, non-PDF response) disable the
mirror immediately.

| Environment variable | Default | Meaning |
| --- | --- | --- |
| `SCI_HUB_MIRRORS` | `https://sci-hub.ru,https://sci-hub.red,https://sci-hub.st,https://sci-hub.su,https://sci-hub.box` | Ordered mirror list; a bare host gets `https://` added. |
| `SCI_HUB_TIMEOUT` | `30.0` | Per-request timeout in seconds. |
| `SCI_HUB_MAX_RETRIES` | `2` | Retries per mirror for transient errors. |
| `SCI_HUB_BACKOFF_BASE` | `1.0` | Exponential backoff base in seconds. |
| `SCI_HUB_BACKOFF_MAX` | `30.0` | Maximum backoff delay in seconds. |
| `SCI_HUB_RATE_INTERVAL` | `1.0` | Minimum seconds between any two outbound requests. |
| `SCI_HUB_PER_MIRROR_INTERVAL` | `2.0` | Minimum seconds between requests to the same mirror. |
| `SCI_HUB_MIRROR_COOLDOWN` | `300.0` | Seconds a failed mirror is skipped. |
| `SCI_HUB_BLOCKED_COOLDOWN` | `3600.0` | Seconds a blocked mirror is skipped. |
| `SCI_HUB_SOLVE_CAPTCHA` | `true` | Solve Altcha proof-of-work challenges. |
| `SCI_HUB_CAPTCHA_DEADLINE` | `10.0` | Maximum seconds spent solving one Altcha challenge. |
| `SCI_HUB_SCINET_ENABLED` | `true` | Try `sci-net.xyz` before the mirrors. |
| `SCI_HUB_SCINET_BASE` | `https://sci-net.xyz` | Sci-Net base URL. |
| `SCI_HUB_VERIFY_TLS` | `false` | Set to `true` to verify mirror TLS certificates. |
| `SCI_HUB_CROSSREF_TIMEOUT` | `20.0` | CrossRef request timeout in seconds. |
| `SCI_HUB_CROSSREF_MAILTO` | empty | Contact address for the CrossRef polite pool. |
| `SCI_HUB_KEYWORD_PDF_LIMIT` | `3` | Number of keyword results for which PDFs are fetched. |
| `SCI_HUB_USER_AGENT` | Chrome-style UA | User-Agent sent with all requests. |

Example:

```bash
SCI_HUB_MIRRORS="https://sci-hub.st,https://sci-hub.ru" \
SCI_HUB_RATE_INTERVAL=2 \
uv run python -m sci_hub_mcp
```

## Development

```bash
uv run pytest -q
uv run ruff check sci_hub_mcp tests
uv add <package>      # add a dependency
uv lock              # refresh uv.lock
```

Tests use canned HTTP responses and a fake clock; they never touch the network.
`requirements.txt` is not used — `pyproject.toml` and `uv.lock` are the only
dependency sources.

## Project structure

```
sci_hub_mcp/
├── __init__.py      # version only
├── __main__.py      # python -m sci_hub_mcp entrypoint
├── config.py        # environment-driven settings
├── errors.py        # exception hierarchy
├── altcha.py        # Altcha proof-of-work parsing and solving
├── rate_limit.py    # throttling and exponential backoff
├── mirrors.py       # mirror rotation, health and cooldown
├── models.py        # stable Paper result shape
├── crossref.py      # DOI and title lookups
├── client.py        # Sci-Hub fetching and PDF download
├── scinet.py        # Sci-Net article parsing
├── service.py       # high-level operations for the tools
└── server.py        # FastMCP tool definitions
tests/               # offline unit tests with fake HTTP and clock
```

## Disclaimer

This tool is for research purposes only. Please respect copyright laws and use
this tool responsibly. The authors do not endorse or encourage any copyright
infringement.
