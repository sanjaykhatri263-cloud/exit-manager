import httpx
import pytest

from exit_manager.delta.client import DeltaClient, DeltaError, fetch_history, resolution_seconds


def test_resolution_seconds():
    assert resolution_seconds("3m") == 180
    assert resolution_seconds("1h") == 3600
    assert resolution_seconds("1d") == 86400
    with pytest.raises(ValueError):
        resolution_seconds("3x")


def test_get_candles_parses_and_sorts():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/history/candles"
        assert request.url.params["symbol"] == "SOLUSDT"
        return httpx.Response(200, json={"success": True, "result": [
            {"time": 360, "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"time": 180, "open": 1, "high": 2, "low": 0.5, "close": 1.2, "volume": 9},
        ]})

    client = DeltaClient("https://example.test", transport=httpx.MockTransport(handler))
    assert [c.time for c in client.get_candles("SOLUSDT", "3m", 0, 1000)] == [180, 360]


def test_fetch_history_chunks_and_deduplicates():
    calls: list[tuple[int, int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        start, end = int(request.url.params["start"]), int(request.url.params["end"])
        calls.append((start, end))
        rows = [{"time": t, "open": 1, "high": 1, "low": 1, "close": 1} for t in range(start, end, 180)]
        return httpx.Response(200, json={"success": True, "result": rows})

    client = DeltaClient("https://example.test", transport=httpx.MockTransport(handler))
    candles = fetch_history(client, "SOLUSDT", "3m", days=0.5, max_bars_per_call=50, now=10_000_000)
    assert len(calls) > 1
    times = [c.time for c in candles]
    assert times == sorted(set(times))


def test_signed_call_without_keys_fails_fast():
    client = DeltaClient("https://example.test",
                         transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"success": True, "result": []})))
    with pytest.raises(DeltaError):
        client.get_positions()


def test_signed_call_sends_auth_headers_and_query():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["query"] = request.url.query.decode()
        seen["key"] = request.headers.get("api-key", "")
        seen["sig"] = request.headers.get("signature", "")
        return httpx.Response(200, json={"success": True, "result": [{"product_id": 1}]})

    client = DeltaClient("https://example.test", api_key="k", api_secret="s",
                         transport=httpx.MockTransport(handler))
    assert client.get_positions(product_id=7) == [{"product_id": 1}]
    assert seen["path"] == "/v2/positions"
    assert seen["query"] == "product_id=7"
    assert seen["key"] == "k" and len(seen["sig"]) == 64
