from exit_manager.config import load_config
from exit_manager.models import Candle, Side
from exit_manager.replay import autopsy, replay_trade


def synthetic_trade() -> list[Candle]:
    closes = [100.0, 101.0, 102.5, 104.0, 103.0, 101.0, 99.5, 97.0]
    out: list[Candle] = []
    prev = closes[0]
    for i, c in enumerate(closes):
        out.append(Candle(time=i * 180, open=prev, high=max(prev, c) + 0.4, low=min(prev, c) - 0.4, close=c))
        prev = c
    return out


def test_replay_takes_profit_then_gives_back_and_reports_autopsy():
    res = replay_trade(
        synthetic_trade(),
        Side.LONG,
        entry_index=0,
        entry_price=100.0,
        stop=98.0,
        contracts=10.0,
        cfg=load_config(),
        liquidation_price=90.0,
    )
    summary = autopsy(res)
    assert summary["closed"]
    assert summary["mfe_r"] >= 1.0
    assert summary["left_on_table_r"] >= 0.0
    assert [e["type"] for e in res.events].count("TakeProfit") == 2
    assert res.events[-1]["type"] == "ExitAll"
    assert "give-back" in res.events[-1]["reason"]
