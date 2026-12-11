import math

import pytest

from exit_manager.config import ExitRules
from exit_manager.engine import Alert, ExitAll, ExitEngine, MoveStop, Rejected, TakeProfit, TradeState
from exit_manager.indicators import Snapshot
from exit_manager.models import Candle, IndicatorSettings, Side

RULES = ExitRules(
    ladder=((1.0, 0.5), (2.0, 0.25)),
    breakeven_at_r=1.0,
    breakeven_buffer_r=0.05,
    trail_start_r=1.0,
    trail_atr_mult=3.0,
    giveback_after_r=2.0,
    giveback_fraction=0.40,
    time_stop_bars=40,
    time_stop_min_r=0.5,
    invalidation_min_hits=2,
)


def engine(**overrides) -> ExitEngine:
    rules = ExitRules(**{**RULES.__dict__, **overrides})
    return ExitEngine(rules, IndicatorSettings())


def bar(t: int, o: float, h: float, low: float, c: float) -> Candle:
    return Candle(time=t, open=o, high=h, low=low, close=c)


def snap(**kw) -> Snapshot:
    base = dict(atr=1.0, ema_fast=None, ema_slow=None, adx=30.0, plus_di=None, minus_di=None, macd_hist=None)
    base.update(kw)
    return Snapshot(**base)


def long_state(stop: float = 98.0, contracts: float = 10.0) -> TradeState:
    return TradeState(
        side=Side.LONG,
        entry_price=100.0,
        initial_stop=stop,
        stop=stop,
        initial_contracts=contracts,
        open_contracts=contracts,
    )


def test_initial_stop_must_sit_on_the_losing_side():
    with pytest.raises(ValueError):
        TradeState(side=Side.LONG, entry_price=100.0, initial_stop=101.0, stop=101.0,
                   initial_contracts=1.0, open_contracts=1.0)


def test_stop_hit_exits_everything_at_the_stop():
    st = long_state()
    actions = engine().on_bar(st, bar(1, 100, 100.5, 97.5, 98.2), snap())
    assert actions == [ExitAll(98.0, 10.0, "stop hit")]
    assert st.closed and st.open_contracts == 0
    assert math.isclose(st.realized_r, -1.0)


def test_ladder_fills_breakeven_and_trail_only_tighten():
    e = engine()
    st = long_state()
    a1 = e.on_bar(st, bar(1, 100, 102.1, 100.5, 101.5), snap())
    assert TakeProfit(102.0, 5.0, "ladder 1R") in a1
    assert MoveStop(100.1, "breakeven lock at 1R") in a1
    assert math.isclose(st.stop, 100.1)

    a2 = e.on_bar(st, bar(2, 101.5, 104.1, 101.2, 103.0), snap())
    assert TakeProfit(104.0, 2.5, "ladder 2R") in a2
    assert any(isinstance(a, MoveStop) and a.reason == "ATR trail" for a in a2)
    assert math.isclose(st.stop, 101.1)
    assert math.isclose(st.open_contracts, 2.5)
    assert math.isclose(st.realized_r, 1.0)

    a3 = e.on_bar(st, bar(3, 101.5, 101.8, 101.0, 101.2), snap())
    assert len(a3) == 1 and isinstance(a3[0], ExitAll) and a3[0].reason == "stop hit"
    assert a3[0].price == pytest.approx(101.1)
    assert st.closed
    assert st.realized_r == pytest.approx(1.0 + 0.25 * (1.1 / 2.0))


def test_stop_never_moves_back_after_a_pullback():
    e = engine()
    st = long_state()
    e.on_bar(st, bar(1, 100, 102.1, 100.5, 101.5), snap())
    assert st.stop == pytest.approx(100.1)
    # A very wide ATR would drag the trail far below the stop. It must be ignored.
    e.on_bar(st, bar(2, 101.5, 101.6, 100.8, 101.0), snap(atr=5.0))
    assert st.stop == pytest.approx(100.1)


def test_widening_is_refused_and_tightening_applies():
    e = engine()
    st = long_state()
    refused = e.request_stop(st, 97.0)
    assert isinstance(refused, Rejected) and st.stop == 98.0
    applied = e.request_stop(st, 99.0)
    assert isinstance(applied, MoveStop) and st.stop == 99.0


def test_giveback_lock_exits_the_remainder_after_a_large_excursion():
    e = engine()
    st = long_state()
    e.on_bar(st, bar(1, 100, 106.5, 100.5, 105.0), snap())
    assert st.peak == 106.5
    actions = e.on_bar(st, bar(2, 105.0, 105.2, 104.0, 102.0), snap(atr=0.5))
    exits = [a for a in actions if isinstance(a, ExitAll)]
    assert len(exits) == 1 and "give-back" in exits[0].reason
    assert st.closed


def test_time_stop_closes_a_stalled_trade():
    e = engine(time_stop_bars=3)
    st = long_state()
    last: list = []
    for i in range(1, 4):
        last = e.on_bar(st, bar(i, 100.0, 100.4, 99.6, 100.2), snap())
    assert st.closed
    assert isinstance(last[-1], ExitAll) and "time stop" in last[-1].reason


def test_invalidation_needs_two_hits_for_a_long():
    e = engine()
    st = long_state()
    one = e.on_bar(st, bar(1, 100, 100.5, 99.5, 100.1), snap(adx=20.0))
    assert not any(isinstance(a, ExitAll) for a in one)  # ADX alone is one hit
    two = e.on_bar(st, bar(2, 100.1, 100.6, 99.8, 100.2),
                   snap(adx=20.0, ema_fast=99.0, ema_slow=100.5))
    exits = [a for a in two if isinstance(a, ExitAll)]
    assert len(exits) == 1 and "invalidation" in exits[0].reason


def test_short_position_mirrors_the_rules():
    e = engine()
    st = TradeState(side=Side.SHORT, entry_price=100.0, initial_stop=102.0, stop=102.0,
                    initial_contracts=10.0, open_contracts=10.0)
    a = e.on_bar(st, bar(1, 100, 100.2, 97.9, 98.5), snap())
    assert TakeProfit(98.0, 5.0, "ladder 1R") in a
    assert MoveStop(99.9, "breakeven lock at 1R") in a
    b = e.on_bar(st, bar(2, 98.5, 102.5, 98.0, 101.0), snap())  # wicks through the stop
    assert any(isinstance(x, ExitAll) and x.reason == "stop hit" for x in b)
    assert st.closed


def test_liquidation_nearer_than_stop_raises_a_critical_alert():
    e = engine()
    st = long_state()
    st.liquidation_price = 99.0  # liquidation above the stop: the stop cannot protect
    alerts = [a for a in e.on_bar(st, bar(1, 100, 100.5, 99.8, 100.0), snap()) if isinstance(a, Alert)]
    assert alerts and alerts[0].level == "critical"

    safe = long_state()
    safe.liquidation_price = 90.0
    assert not [a for a in e.on_bar(safe, bar(1, 100, 100.5, 99.8, 100.0), snap()) if isinstance(a, Alert)]
