import math

from exit_manager.indicators import atr, compute_snapshots, dmi_adx, ema, macd, rma
from exit_manager.models import Candle, IndicatorSettings


def candles_from_closes(closes, half_range: float = 0.5):
    out = []
    prev = closes[0]
    for i, c in enumerate(closes):
        out.append(
            Candle(
                time=i * 180,
                open=prev,
                high=max(prev, c) + half_range,
                low=min(prev, c) - half_range,
                close=c,
            )
        )
        prev = c
    return out


def test_ema_of_constant_is_constant():
    out = ema([5.0] * 60, 10)
    assert out[8] is None and out[9] == 5.0
    assert math.isclose(out[-1], 5.0)


def test_rma_is_seeded_with_the_simple_average():
    out = rma([1.0, 2.0, 3.0, 4.0, 5.0], 3)
    assert out[0] is None and out[1] is None
    assert out[2] == 2.0
    assert math.isclose(out[3], 2.0 + (4.0 - 2.0) / 3.0)


def test_atr_of_constant_range_equals_the_range():
    a = atr(candles_from_closes([10.0] * 40, half_range=1.0), 14)
    assert math.isclose(a[-1], 2.0)


def test_dmi_in_an_uptrend_has_plus_above_minus_and_bounded_adx():
    d = dmi_adx(candles_from_closes([100.0 + i for i in range(80)]), 13, 8)
    assert d.plus_di[-1] > d.minus_di[-1]
    assert 0.0 < d.adx[-1] <= 100.0


def test_macd_histogram_is_line_minus_signal():
    closes = [100 + (i % 7) * 0.8 + i * 0.1 for i in range(120)]
    m = macd(closes, 12, 26, 9)
    for line, sig, hist in zip(m.line, m.signal, m.hist):
        if hist is not None:
            assert math.isclose(hist, line - sig, abs_tol=1e-12)
    assert m.hist[-1] is not None


def test_snapshots_align_with_candles_and_have_values_after_warmup():
    candles = candles_from_closes([100 + i * 0.5 for i in range(120)])
    snaps = compute_snapshots(candles, IndicatorSettings())
    assert len(snaps) == len(candles)
    last = snaps[-1]
    assert last.atr is not None and last.adx is not None and last.macd_hist is not None
    assert last.ema_fast is not None and last.ema_slow is not None
