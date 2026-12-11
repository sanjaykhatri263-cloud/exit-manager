import math

import pytest

from exit_manager.models import Side
from exit_manager.risk import check_stop, liquidation_price, notional_usd, required_margin, size_for_risk


def test_long_liquidation_without_maintenance_margin():
    assert math.isclose(liquidation_price(Side.LONG, 100.0, 10, 0.0), 90.0)


def test_short_liquidation_without_maintenance_margin():
    assert math.isclose(liquidation_price(Side.SHORT, 100.0, 10, 0.0), 110.0)


def test_maintenance_margin_moves_liquidation_closer_to_entry():
    liq = liquidation_price(Side.LONG, 100.0, 10, 0.005)
    assert liq > 90.0
    assert math.isclose(liq, 100.0 * 0.9 / 0.995)


def test_stop_inside_the_buffer_passes():
    chk = check_stop(Side.LONG, 100.0, 97.0, 10, 0.0, 0.30)
    assert chk.ok
    assert math.isclose(chk.stop_fraction, 0.3)


def test_stop_too_close_to_liquidation_fails():
    chk = check_stop(Side.LONG, 100.0, 92.0, 10, 0.0, 0.30)  # uses 80%, limit is 70%
    assert not chk.ok and "limit" in chk.reason


def test_stop_beyond_liquidation_fails():
    assert not check_stop(Side.LONG, 100.0, 89.0, 10, 0.0, 0.30).ok


def test_stop_on_the_wrong_side_fails():
    chk = check_stop(Side.LONG, 100.0, 101.0, 10, 0.0, 0.30)
    assert not chk.ok and "wrong side" in chk.reason


def test_short_stop_check():
    assert check_stop(Side.SHORT, 100.0, 103.0, 10, 0.0, 0.30).ok


def test_size_for_risk_in_contracts():
    contracts = size_for_risk(equity=1000.0, risk_pct=1.0, entry=100.0, stop=98.0, contract_value=0.1)
    assert math.isclose(contracts, 50.0)  # $10 at risk, $2 per unit, 5 units = 50 contracts of 0.1


def test_notional_and_margin():
    n = notional_usd(100.0, 50.0, 0.1)
    assert math.isclose(n, 500.0)
    assert math.isclose(required_margin(n, 10), 50.0)


def test_leverage_below_one_is_rejected():
    with pytest.raises(ValueError):
        liquidation_price(Side.LONG, 100.0, 0.5, 0.0)
