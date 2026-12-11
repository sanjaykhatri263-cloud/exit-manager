"""Exit engine: pure rules with no I/O.

Feed it one bar at a time with that bar's indicator snapshot. It updates TradeState and returns
the actions to take. The rules run in a fixed order on every bar:

  1. Hard stop, checked against the bar's adverse extreme.
  2. Profit ladder, filled like resting limit orders at the favourable extreme.
  3. Breakeven lock once the peak reaches the trigger.
  4. ATR trail from the best price reached.
  5. Give-back lock: after a large excursion, keep at least (1 - fraction) of it.
  6. Time stop for a trade that is not working.
  7. Invalidation when enough indicator conditions turn against the position.
  8. Liquidation guard, which alerts when liquidation would come before the stop.

Stops only ever tighten. Widening requests are refused, and the refusal is returned for the journal.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import ExitRules
from .indicators import Snapshot
from .models import Candle, IndicatorSettings, Side

EPS = 1e-9


@dataclass(frozen=True)
class MoveStop:
    new_stop: float
    reason: str


@dataclass(frozen=True)
class TakeProfit:
    price: float
    contracts: float
    reason: str


@dataclass(frozen=True)
class ExitAll:
    price: float
    contracts: float
    reason: str


@dataclass(frozen=True)
class Rejected:
    attempted_stop: float
    reason: str


@dataclass(frozen=True)
class Alert:
    level: str  # "info" | "warn" | "critical"
    message: str


Action = MoveStop | TakeProfit | ExitAll | Rejected | Alert


@dataclass
class TradeState:
    side: Side
    entry_price: float
    initial_stop: float
    stop: float
    initial_contracts: float
    open_contracts: float
    liquidation_price: float | None = None
    peak: float = 0.0
    bars_held: int = 0
    realized_r: float = 0.0
    rungs_done: set[int] = field(default_factory=set)
    closed: bool = False
    exit_reasons: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if (self.initial_stop - self.entry_price) * self.side.sign >= 0:
            raise ValueError("initial stop must sit on the losing side of entry")
        if self.initial_contracts <= 0:
            raise ValueError("contracts must be positive")
        self.peak = self.entry_price

    @property
    def one_r(self) -> float:
        return abs(self.entry_price - self.initial_stop)

    def r_at(self, price: float) -> float:
        return self.side.sign * (price - self.entry_price) / self.one_r

    @property
    def open_fraction(self) -> float:
        return self.open_contracts / self.initial_contracts


class ExitEngine:
    def __init__(self, rules: ExitRules, indicators: IndicatorSettings) -> None:
        self.rules = rules
        self.ind = indicators

    def on_bar(self, st: TradeState, bar: Candle, snap: Snapshot) -> list[Action]:
        if st.closed:
            return []
        s = st.side.sign
        actions: list[Action] = []
        st.bars_held += 1

        # 1. Hard stop, against the adverse extreme of the bar.
        adverse = bar.low if st.side is Side.LONG else bar.high
        if s * (adverse - st.stop) <= 0:
            return self._exit_all(st, st.stop, "stop hit", actions)

        # 2. Favourable extreme and ladder rungs.
        favorable = bar.high if st.side is Side.LONG else bar.low
        if s * (favorable - st.peak) > 0:
            st.peak = favorable
        peak_r = st.r_at(st.peak)
        for idx, (r_mult, fraction) in enumerate(self.rules.ladder):
            if idx in st.rungs_done or peak_r + EPS < r_mult:
                continue
            st.rungs_done.add(idx)
            qty = min(st.initial_contracts * fraction, st.open_contracts)
            if qty <= EPS:
                continue
            price = st.entry_price + s * r_mult * st.one_r
            self._reduce(st, qty, price)
            actions.append(TakeProfit(price, qty, f"ladder {r_mult:g}R"))
            if st.closed:
                st.exit_reasons.append("ladder exhausted")
                return actions

        # 3. Breakeven lock.
        if peak_r + EPS >= self.rules.breakeven_at_r:
            be = st.entry_price + s * self.rules.breakeven_buffer_r * st.one_r
            actions += self._tighten(st, be, f"breakeven lock at {self.rules.breakeven_at_r:g}R", bar.close)

        # 4. ATR trail from the peak.
        if peak_r + EPS >= self.rules.trail_start_r and snap.atr is not None:
            trail = st.peak - s * self.rules.trail_atr_mult * snap.atr
            actions += self._tighten(st, trail, "ATR trail", bar.close)

        # 5. Give-back lock.
        cur_r = st.r_at(bar.close)
        if peak_r + EPS >= self.rules.giveback_after_r and cur_r <= peak_r * (1.0 - self.rules.giveback_fraction):
            return self._exit_all(st, bar.close, f"give-back: {cur_r:.2f}R from a {peak_r:.2f}R peak", actions)

        # 6. Time stop.
        if st.bars_held >= self.rules.time_stop_bars and cur_r < self.rules.time_stop_min_r:
            return self._exit_all(st, bar.close, f"time stop: {st.bars_held} bars at {cur_r:.2f}R", actions)

        # 7. Invalidation.
        hits = self._invalidation_hits(st, snap)
        if len(hits) >= self.rules.invalidation_min_hits:
            return self._exit_all(st, bar.close, "invalidation: " + "; ".join(hits), actions)

        # 8. Liquidation guard.
        if st.liquidation_price is not None:
            actions += self._liquidation_alerts(st, bar.close)
        return actions

    def request_stop(self, st: TradeState, new_stop: float) -> Action:
        """Manual stop change. A tighten is applied. A widen is refused and returned as Rejected."""
        if st.side.sign * (new_stop - st.stop) > 0:
            st.stop = new_stop
            return MoveStop(new_stop, "manual tighten")
        return Rejected(new_stop, "stops only tighten. Widening is blocked; close the position if you want out.")

    def _tighten(self, st: TradeState, candidate: float, reason: str, price: float) -> list[Action]:
        s = st.side.sign
        if s * (candidate - st.stop) <= 0:  # not an improvement
            return []
        if s * (price - candidate) <= 0:  # would sit on the adverse side of the current price
            return []
        st.stop = candidate
        return [MoveStop(candidate, reason)]

    def _invalidation_hits(self, st: TradeState, snap: Snapshot) -> list[str]:
        is_long = st.side is Side.LONG
        hits: list[str] = []
        if snap.adx is not None and snap.adx < self.ind.adx_threshold:
            hits.append(f"ADX {snap.adx:.1f} below {self.ind.adx_threshold:g}")
        if snap.ema_fast is not None and snap.ema_slow is not None:
            against = snap.ema_fast < snap.ema_slow if is_long else snap.ema_fast > snap.ema_slow
            if against:
                hits.append("EMA fast crossed against the position")
        if snap.plus_di is not None and snap.minus_di is not None:
            against = snap.minus_di > snap.plus_di if is_long else snap.plus_di > snap.minus_di
            if against:
                hits.append("DI crossed against the position")
        if snap.macd_hist is not None:
            against = snap.macd_hist < 0 if is_long else snap.macd_hist > 0
            if against:
                hits.append("MACD histogram against the position")
        return hits

    def _liquidation_alerts(self, st: TradeState, price: float) -> list[Action]:
        liq = st.liquidation_price
        if liq is None:
            return []
        if st.side.sign * (price - liq) <= 0:
            return [Alert("critical", f"price {price:g} has reached the liquidation estimate {liq:g}")]
        if abs(price - liq) <= abs(price - st.stop):
            return [
                Alert(
                    "critical",
                    f"liquidation estimate {liq:g} is nearer than the stop {st.stop:g}; "
                    "the stop will not protect this position",
                )
            ]
        return []

    def _reduce(self, st: TradeState, qty: float, price: float) -> None:
        st.open_contracts -= qty
        st.realized_r += st.r_at(price) * qty / st.initial_contracts
        if st.open_contracts <= EPS:
            st.open_contracts = 0.0
            st.closed = True

    def _exit_all(self, st: TradeState, price: float, reason: str, actions: list[Action]) -> list[Action]:
        qty = st.open_contracts
        if qty > EPS:
            self._reduce(st, qty, price)
            st.exit_reasons.append(reason)
            actions.append(ExitAll(price, qty, reason))
        return actions
