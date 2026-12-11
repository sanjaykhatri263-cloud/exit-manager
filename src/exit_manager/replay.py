"""Replay a trade over historical candles through the real exit engine.

Used for paper trading, for checking rules on saved data, and in the tests. No orders are placed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from .config import AppConfig
from .engine import ExitEngine, TradeState
from .indicators import compute_snapshots
from .models import Candle, Side


@dataclass
class ReplayResult:
    state: TradeState
    events: list[dict[str, Any]] = field(default_factory=list)
    last_close: float = 0.0
    mfe_r: float = 0.0
    total_r: float = 0.0  # realized R plus mark-to-market on anything still open


def replay_trade(
    candles: Sequence[Candle],
    side: Side,
    entry_index: int,
    entry_price: float,
    stop: float,
    contracts: float,
    cfg: AppConfig,
    liquidation_price: float | None = None,
) -> ReplayResult:
    snaps = compute_snapshots(candles, cfg.indicators)
    state = TradeState(
        side=side,
        entry_price=entry_price,
        initial_stop=stop,
        stop=stop,
        initial_contracts=contracts,
        open_contracts=contracts,
        liquidation_price=liquidation_price,
    )
    engine = ExitEngine(cfg.exit, cfg.indicators)
    result = ReplayResult(state=state, last_close=entry_price)
    for i in range(entry_index + 1, len(candles)):
        bar = candles[i]
        for action in engine.on_bar(state, bar, snaps[i]):
            result.events.append({"time": bar.time, "bar": i, "type": type(action).__name__, **asdict(action)})
        result.last_close = bar.close
        if state.closed:
            break
    result.mfe_r = state.r_at(state.peak)
    open_part = 0.0 if state.closed else state.open_fraction * state.r_at(result.last_close)
    result.total_r = state.realized_r + open_part
    return result


def autopsy(result: ReplayResult) -> dict[str, Any]:
    st = result.state
    return {
        "closed": st.closed,
        "total_r": round(result.total_r, 3),
        "mfe_r": round(result.mfe_r, 3),
        "left_on_table_r": round(max(0.0, result.mfe_r - result.total_r), 3),
        "bars_held": st.bars_held,
        "exit_reasons": st.exit_reasons,
    }
