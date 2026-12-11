"""Minimal Delta Exchange REST client.

Implemented: public product lookup, public candle history, and signed positions (read-only).
Not implemented yet: order placement. Live orders wait until the endpoints and payload fields
are verified on Delta's testnet.

Endpoint paths and signing follow Delta's docs. The candle query parameter names and the
time unit (seconds) are unverified until the first live call.
"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from ..models import Candle
from .auth import USER_AGENT, auth_headers, build_query


class DeltaError(RuntimeError):
    """HTTP errors and responses where success is false."""


class DeltaClient:
    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        api_secret: str | None = None,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._key = api_key
        self._secret = api_secret
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "DeltaClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _call(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: Any | None = None,
        signed: bool = False,
    ) -> Any:
        query = build_query(params)
        body_text = json.dumps(body, separators=(",", ":")) if body is not None else ""
        headers: dict[str, str] = {}
        if signed:
            if not self._key or not self._secret:
                raise DeltaError("this endpoint needs DELTA_API_KEY and DELTA_API_SECRET")
            headers = auth_headers(self._key, self._secret, method, path, query, body_text)
        response = self._http.request(
            method,
            path + query,
            content=body_text.encode("utf-8") if body_text else None,
            headers=headers,
        )
        if response.status_code >= 400:
            raise DeltaError(f"{method} {path}: HTTP {response.status_code} {response.text[:200]}")
        payload = response.json()
        if not payload.get("success", False):
            raise DeltaError(f"{method} {path}: {payload.get('error', payload)}")
        return payload.get("result")

    def get_product(self, symbol: str) -> dict[str, Any]:
        return self._call("GET", f"/v2/products/{symbol}")

    def get_candles(self, symbol: str, resolution: str, start: int, end: int) -> list[Candle]:
        rows = self._call(
            "GET",
            "/v2/history/candles",
            {"symbol": symbol, "resolution": resolution, "start": int(start), "end": int(end)},
        ) or []
        candles = [
            Candle(
                time=int(r["time"]),
                open=float(r["open"]),
                high=float(r["high"]),
                low=float(r["low"]),
                close=float(r["close"]),
                volume=float(r.get("volume") or 0.0),
            )
            for r in rows
        ]
        return sorted(candles, key=lambda c: c.time)

    def get_positions(self, product_id: int | None = None) -> list[dict[str, Any]]:
        return self._call("GET", "/v2/positions", {"product_id": product_id}, signed=True) or []


_UNIT_SECONDS = {"m": 60, "h": 3600, "d": 86400}


def resolution_seconds(resolution: str) -> int:
    if len(resolution) < 2 or resolution[-1] not in _UNIT_SECONDS or not resolution[:-1].isdigit():
        raise ValueError(f"unsupported resolution: {resolution!r}")
    return int(resolution[:-1]) * _UNIT_SECONDS[resolution[-1]]


def fetch_history(
    client: DeltaClient,
    symbol: str,
    resolution: str,
    days: float,
    max_bars_per_call: int = 1500,
    now: float | None = None,
) -> list[Candle]:
    """Page through candle history in chunks and de-duplicate by candle time."""
    step = resolution_seconds(resolution)
    end = int(now if now is not None else time.time())
    start = end - int(days * 86400)
    by_time: dict[int, Candle] = {}
    cursor = start
    while cursor < end:
        chunk_end = min(end, cursor + max_bars_per_call * step)
        for candle in client.get_candles(symbol, resolution, cursor, chunk_end):
            by_time[candle.time] = candle
        cursor = chunk_end
    return [by_time[t] for t in sorted(by_time)]
