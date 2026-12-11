"""Indicator maths following TradingView's definitions (ta.ema, ta.rma, ta.macd, ta.dmi, ta.atr).

Every series is aligned with its input candles. Values are None until enough history exists,
and each value depends only on bars up to and including its own index, so one pass over the
full history gives the same numbers as recomputing on any prefix.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .models import Candle, IndicatorSettings

Series = list[float | None]


def _seeded_smooth(values: Sequence[float], length: int, alpha: float) -> Series:
    """Exponential smoothing seeded with the simple average of the first `length` values."""
    out: Series = [None] * len(values)
    if length < 1 or len(values) < length:
        return out
    prev = sum(values[:length]) / length
    out[length - 1] = prev
    for i in range(length, len(values)):
        prev = alpha * values[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def _smooth_defined(values: Series, length: int, alpha: float) -> Series:
    """Like _seeded_smooth, but starts at the first defined value (used for ADX over DX and MACD signal)."""
    out: Series = [None] * len(values)
    first = next((i for i, v in enumerate(values) if v is not None), None)
    if first is None:
        return out
    tail = values[first:]
    if any(v is None for v in tail):
        raise ValueError("series has a gap after its first defined value")
    seeded = _seeded_smooth([float(v) for v in tail], length, alpha)
    for j, v in enumerate(seeded):
        out[first + j] = v
    return out


def ema(values: Sequence[float], length: int) -> Series:
    return _seeded_smooth(values, length, 2.0 / (length + 1))


def rma(values: Sequence[float], length: int) -> Series:
    """Wilder's smoothing (TradingView ta.rma)."""
    return _seeded_smooth(values, length, 1.0 / length)


def true_range(candles: Sequence[Candle]) -> list[float]:
    out: list[float] = []
    prev_close: float | None = None
    for c in candles:
        if prev_close is None:
            out.append(c.high - c.low)
        else:
            out.append(max(c.high - c.low, abs(c.high - prev_close), abs(c.low - prev_close)))
        prev_close = c.close
    return out


def atr(candles: Sequence[Candle], length: int) -> Series:
    return rma(true_range(candles), length)


@dataclass(frozen=True)
class MacdResult:
    line: Series
    signal: Series
    hist: Series


def macd(closes: Sequence[float], fast: int, slow: int, signal: int) -> MacdResult:
    fast_ema = ema(closes, fast)
    slow_ema = ema(closes, slow)
    line: Series = [
        (f - s) if f is not None and s is not None else None for f, s in zip(fast_ema, slow_ema)
    ]
    sig = _smooth_defined(line, signal, 2.0 / (signal + 1))
    hist: Series = [
        (m - g) if m is not None and g is not None else None for m, g in zip(line, sig)
    ]
    return MacdResult(line, sig, hist)


@dataclass(frozen=True)
class DmiResult:
    plus_di: Series
    minus_di: Series
    adx: Series


def dmi_adx(candles: Sequence[Candle], di_length: int, adx_smoothing: int) -> DmiResult:
    n = len(candles)
    tr = true_range(candles)
    plus_dm = [0.0] * n
    minus_dm = [0.0] * n
    for i in range(1, n):
        up = candles[i].high - candles[i - 1].high
        down = candles[i - 1].low - candles[i].low
        if up > down and up > 0:
            plus_dm[i] = up
        elif down > up and down > 0:
            minus_dm[i] = down
    s_tr = rma(tr, di_length)
    s_plus = rma(plus_dm, di_length)
    s_minus = rma(minus_dm, di_length)
    plus_di: Series = [None] * n
    minus_di: Series = [None] * n
    dx: Series = [None] * n
    for i in range(n):
        t = s_tr[i]
        if t is None or t == 0 or s_plus[i] is None or s_minus[i] is None:
            continue
        p = 100.0 * s_plus[i] / t
        m = 100.0 * s_minus[i] / t
        plus_di[i], minus_di[i] = p, m
        total = p + m
        dx[i] = 0.0 if total == 0 else 100.0 * abs(p - m) / total
    adx = _smooth_defined(dx, adx_smoothing, 1.0 / adx_smoothing)
    return DmiResult(plus_di, minus_di, adx)


@dataclass(frozen=True)
class Snapshot:
    """Indicator values for one bar, as the exit engine reads them."""

    atr: float | None
    ema_fast: float | None
    ema_slow: float | None
    adx: float | None
    plus_di: float | None
    minus_di: float | None
    macd_hist: float | None


def compute_snapshots(candles: Sequence[Candle], s: IndicatorSettings) -> list[Snapshot]:
    closes = [c.close for c in candles]
    a = atr(candles, s.atr_length)
    fast = ema(closes, s.ema_fast)
    slow = ema(closes, s.ema_slow)
    hist = macd(closes, s.macd_fast, s.macd_slow, s.macd_signal).hist
    d = dmi_adx(candles, s.di_length, s.adx_smoothing)
    return [
        Snapshot(a[i], fast[i], slow[i], d.adx[i], d.plus_di[i], d.minus_di[i], hist[i])
        for i in range(len(candles))
    ]
