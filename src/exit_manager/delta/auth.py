"""Request signing for Delta Exchange REST, per the official docs.

Headers: api-key, signature, timestamp (unix seconds), User-Agent (required).
Signature: hex HMAC-SHA256 keyed with the API secret over the concatenation
    METHOD + timestamp + path (including /v2) + query string (including '?') + body
with no separators. The signed request must be sent with exactly the same query string and body.
Signatures older than 5 seconds are rejected, so sign immediately before sending.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode

USER_AGENT = "exit-manager/0.1"


def build_query(params: Mapping[str, Any] | None) -> str:
    """Return '' or '?key=value&...' with keys sorted, so the signed text matches the URL sent."""
    if not params:
        return ""
    items = sorted((k, str(v)) for k, v in params.items() if v is not None)
    return "?" + urlencode(items) if items else ""


def prehash(method: str, timestamp: str, path: str, query: str = "", body: str = "") -> str:
    return f"{method.upper()}{timestamp}{path}{query}{body}"


def sign(api_secret: str, method: str, timestamp: str, path: str, query: str = "", body: str = "") -> str:
    message = prehash(method, timestamp, path, query, body).encode("utf-8")
    return hmac.new(api_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def auth_headers(
    api_key: str,
    api_secret: str,
    method: str,
    path: str,
    query: str = "",
    body: str = "",
    timestamp: float | None = None,
) -> dict[str, str]:
    ts = str(int(time.time() if timestamp is None else timestamp))
    headers = {
        "api-key": api_key,
        "signature": sign(api_secret, method, ts, path, query, body),
        "timestamp": ts,
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    if body:
        headers["Content-Type"] = "application/json"
    return headers
