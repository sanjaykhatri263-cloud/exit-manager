from fastapi.testclient import TestClient

from exit_manager.api import app

client = TestClient(app)


def sample_candles():
    closes = [100.0, 101.0, 102.5, 104.0, 103.0, 101.0, 99.5, 97.0]
    rows = []
    previous = closes[0]
    for i, close in enumerate(closes):
        rows.append({
            "time": i * 180,
            "open": previous,
            "high": max(previous, close) + 0.4,
            "low": min(previous, close) - 0.4,
            "close": close,
            "volume": 10,
        })
        previous = close
    return rows


def test_health_is_explicitly_paper_only():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "mode": "paper-only",
        "symbol": "SOLUSDT",
        "orders_enabled": False,
    }


def test_paper_replay_uses_engine_and_never_places_orders():
    response = client.post("/api/paper/replay", json={
        "symbol": "SOLUSDT",
        "candles": sample_candles(),
        "side": "long",
        "entry_index": 0,
        "entry_price": 100.0,
        "stop": 98.0,
        "contracts": 10.0,
        "liquidation_price": 90.0,
    })
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "paper-only"
    assert data["orders_placed"] == 0
    assert data["summary"]["closed"] is True
    assert [event["type"] for event in data["events"]].count("TakeProfit") == 2
    assert data["events"][-1]["type"] == "ExitAll"


def test_api_rejects_symbols_outside_current_scope():
    response = client.post("/api/paper/replay", json={
        "symbol": "BTCUSDT",
        "candles": sample_candles(),
        "side": "long",
        "entry_index": 0,
        "entry_price": 100.0,
        "stop": 98.0,
        "contracts": 1.0,
    })
    assert response.status_code == 422
