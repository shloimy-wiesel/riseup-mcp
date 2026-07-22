"""Shared RiseUp API client for the standalone skill scripts.

Zero third-party dependencies — uses only the Python 3 standard library so the
skill is drop-in ready with no `pip install` / `npm install` step. Import this
from the per-endpoint CLI scripts (get_budget.py, get_transactions.py).

Auth: a RiseUp Personal Access Token (PAT) read from the RISEUP_PAT environment
variable. Create one at https://input.riseup.co.il/developer/tokens with the
`budget:read` scope. The token is sent as `Authorization: Bearer <pat>`.
"""

import json
import os
import socket
import sys
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode, urlsplit

DEFAULT_API_BASE = "https://input.riseup.co.il"
TOKENS_URL = "https://input.riseup.co.il/developer/tokens"
PAT_PREFIX = "riseup_pat_"
TRUSTED_HOST_ROOT = "riseup.co.il"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
REQUEST_TIMEOUT_SECONDS = 30


class RiseupError(Exception):
    """A user-facing error. The message is safe to print to stderr as-is."""


def load_config():
    """Read and validate PAT + API base from the environment.

    Mirrors the MCP server's validation so the failure messages an agent sees
    are the same helpful ones, pointing at the tokens page when something's off.
    Returns a dict: {"pat": str, "api_base": str}.
    """
    pat = os.environ.get("RISEUP_PAT")
    if pat is None:
        raise RiseupError(
            "RISEUP_PAT environment variable is not set. Export your RiseUp "
            f"Personal Access Token, e.g. `export RISEUP_PAT=riseup_pat_...`. "
            f"Create a token at {TOKENS_URL}"
        )
    if pat == "":
        raise RiseupError(
            "RISEUP_PAT is empty. Set it to the actual token value, not an "
            f"empty string. Create a token at {TOKENS_URL}"
        )
    if not pat.startswith(PAT_PREFIX):
        raise RiseupError(
            f'RISEUP_PAT doesn\'t look like a RiseUp token — expected prefix '
            f'"{PAT_PREFIX}", got "{pat[:12]}…". Each token is shown only once '
            f"at {TOKENS_URL} — make sure you copied the full value."
        )

    raw_base = os.environ.get("RISEUP_API_BASE") or DEFAULT_API_BASE
    api_base = _validate_api_base(raw_base).rstrip("/")
    return {"pat": pat, "api_base": api_base}


def _validate_api_base(raw_base):
    parts = urlsplit(raw_base)
    if not parts.scheme or not parts.hostname:
        raise RiseupError(f'RISEUP_API_BASE is not a valid URL: "{raw_base}"')
    if parts.username or parts.password:
        raise RiseupError(
            "RISEUP_API_BASE must not contain URL credentials (user:pass@). "
            "Authenticate via RISEUP_PAT instead."
        )
    hostname = parts.hostname
    is_local = hostname in LOCAL_HOSTS
    if parts.scheme != "https" and not (parts.scheme == "http" and is_local):
        raise RiseupError(
            f'RISEUP_API_BASE must use https (got "{parts.scheme}://{parts.netloc}"). '
            "Plain http is only allowed for loopback hosts (localhost, 127.0.0.1, ::1)."
        )
    is_trusted = hostname == TRUSTED_HOST_ROOT or hostname.endswith(f".{TRUSTED_HOST_ROOT}")
    if not is_trusted and not is_local:
        # Warn (don't fail) — a staging host may be intentional, but a typo or a
        # hostile override that would ship your PAT elsewhere should be visible.
        sys.stderr.write(
            f'WARNING: RISEUP_API_BASE host "{parts.netloc}" is not a '
            f"{TRUSTED_HOST_ROOT} host. Your PAT will be sent to this host on "
            "every call. Make sure this is intentional.\n"
        )
    return raw_base


def riseup_get(config, path):
    """GET `path` against the API and return the parsed JSON body.

    Raises RiseupError with an actionable message on any non-2xx response or
    network failure. Never logs the PAT itself — quote the X-Riseup-Token-Ref
    header (surfaced in error messages) when asking RiseUp support for help.
    """
    url = f"{config['api_base']}{path}"
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Authorization": f"Bearer {config['pat']}",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        raise _http_error(e) from None
    except (socket.timeout, TimeoutError):
        # socket.timeout is only an alias of the builtin TimeoutError on Python
        # 3.10+; on 3.8/3.9 it's a distinct OSError subclass, so catch both to
        # get a clean message instead of a raw traceback on a slow API.
        raise RiseupError(
            f"Timed out after {REQUEST_TIMEOUT_SECONDS}s calling {url}"
        ) from None
    except urllib.error.URLError as e:
        raise RiseupError(f"Network error calling {url}: {e.reason}") from None


def _http_error(e):
    token_ref = e.headers.get("X-Riseup-Token-Ref") if e.headers else None
    ref = f" (X-Riseup-Token-Ref: {token_ref})" if token_ref else ""
    try:
        raw = e.read().decode("utf-8")
    except Exception:
        raw = ""

    if e.code == 401:
        return RiseupError(
            f"RiseUp PAT was rejected (401){ref}. Token may be expired or "
            f"revoked. Recreate at {TOKENS_URL}"
        )
    if e.code == 403:
        return RiseupError(
            f"RiseUp PAT lacks the required scope (403).{_scope_detail(raw)} "
            f"Recreate the token with the `budget:read` scope at {TOKENS_URL}{ref}"
        )
    if e.code == 429:
        retry_after = e.headers.get("Retry-After") if e.headers else None
        wait = f" Wait {retry_after}s before retrying." if retry_after else ""
        return RiseupError(
            f"Rate limited (429).{wait} The API allows 60 requests/minute and "
            f"1000/day per token. Don't retry in a tight loop.{ref}"
        )
    return RiseupError(f"RiseUp API {e.code}{ref}: {raw[:200]}")


def _scope_detail(raw):
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return ""
    if isinstance(parsed, dict):
        if parsed.get("required"):
            detail = f" Missing scope: {parsed['required']}."
            available = parsed.get("availableOnToken")
            if isinstance(available, list):
                detail += (
                    f" Your token has: {', '.join(available)}."
                    if available
                    else " Your token has no scopes."
                )
            return detail
        if parsed.get("error"):
            return f" {parsed['error']}."
    return ""


def build_query(params):
    """URL-encode a dict of query params, dropping keys whose value is None."""
    filtered = {k: v for k, v in params.items() if v is not None}
    return urlencode(filtered)


def print_json(data):
    """Pretty-print JSON to stdout (utf-8, Hebrew preserved) with a newline."""
    json.dump(data, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


def run(fetch):
    """Wrap a fetch callable: run it, print JSON, map RiseupError to exit 1.

    Keeps the per-endpoint scripts tiny — they just build the request and hand
    the callable here so error handling and output formatting stay in one place.
    """
    try:
        config = load_config()
        print_json(fetch(config))
    except RiseupError as err:
        sys.stderr.write(f"Error: {err}\n")
        sys.exit(1)


# Re-export path-quoting helper so callers don't import urllib directly.
quote_segment = lambda s: quote(s, safe="")  # noqa: E731
