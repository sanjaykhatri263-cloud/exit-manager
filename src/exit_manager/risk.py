"""Position maths for linear USDT perpetuals on Delta (isolated margin, estimates).

Leverage does not change how much a stop-out costs. Risk percent does. Leverage sets the
margin required and how far away liquidation sits, so this module checks that the stop stays
safely inside the liquidation distance.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import Side


def liquidation_price(side: Side, entry: float, leverage: float, maintenance_margin_rate: float) -> float:
    """Estimated liquidation price for an isolated linear position.

    Long:  entry * (1 - 1/L) / (1 - mmr)
    Short: entry * (1 + 1/L) / (1 + mmr)

    Fees and funding are ignored. Replace this with the exchange-reported liquidation price
    whenever one is available.
    """
    if leverage < 1:
        raise ValueError("leverage must be at least 1")
    if not 0.0 <= maintenance_margin_rate < 1.0:
        raise ValueError("maintenance margin rate must be in [0, 1)")
    inv = 1.0 / leverage
    if side is Side.LONG:
        return entry * (1.0 - inv) / (1.0 - maintenance_margin_rate)
    return entry * (1.0 + inv) / (1.0 + maintenance_margin_rate)


@dataclass(frozen=True)
class StopCheck:
    liquidation_price: float
    stop_fraction: float  # distance to the stop as a share of the distance to liquidation
    ok: bool
    reason: str


def check_stop(
    side: Side,
    entry: float,
    stop: float,
    leverage: float,
    maintenance_margin_rate: float,
    buffer: float,
) -> StopCheck:
    liq = liquidation_price(side, entry, leverage, maintenance_margin_rate)
    if (stop - entry) * side.sign >= 0:
        return StopCheck(liq, float("inf"), False, "stop is on the wrong side of entry")
    liq_distance = abs(liq - entry)
    fraction = abs(stop - entry) / liq_distance if liq_distance > 0 else float("inf")
    limit = 1.0 - buffer
    if fraction <= limit:
        return StopCheck(liq, fraction, True, f"stop uses {fraction:.0%} of the distance to liquidation")
    return StopCheck(
        liq,
        fraction,
        False,
        f"stop uses {fraction:.0%} of the distance to liquidation; the limit is {limit:.0%}",
    )


def size_for_risk(
    equity: float,
    risk_pct: float,
    entry: float,
    stop: float,
    contract_value: float,
) -> float:
    """Contracts such that a stop-out loses `risk_pct` percent of `equity`."""
    if equity <= 0 or risk_pct <= 0:
        raise ValueError("equity and risk percent must be positive")
    per_unit_loss = abs(entry - stop)
    if per_unit_loss <= 0:
        raise ValueError("stop must differ from entry")
    base_units = equity * (risk_pct / 100.0) / per_unit_loss
    return base_units / contract_value


def notional_usd(entry: float, contracts: float, contract_value: float) -> float:
    return entry * contracts * contract_value


def required_margin(notional: float, leverage: float) -> float:
    return notional / leverage
