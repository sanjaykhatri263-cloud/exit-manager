"""Configuration: TOML defaults, validation, and local credential loading.

Credentials are read from environment variables or a local .env file. They are never printed.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from .models import IndicatorSettings

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "default.toml"


@dataclass(frozen=True)
class MarketSettings:
    symbol: str
    resolution: str
    contract_value: float


@dataclass(frozen=True)
class RiskSettings:
    leverage: int
    risk_pct_of_equity: float
    maintenance_margin_rate: float
    liquidation_buffer: float


@dataclass(frozen=True)
class ExitRules:
    ladder: tuple[tuple[float, float], ...]
    breakeven_at_r: float
    breakeven_buffer_r: float
    trail_start_r: float
    trail_atr_mult: float
    giveback_after_r: float
    giveback_fraction: float
    time_stop_bars: int
    time_stop_min_r: float
    invalidation_min_hits: int


@dataclass(frozen=True)
class DeltaSettings:
    base_url: str


@dataclass(frozen=True)
class AppConfig:
    market: MarketSettings
    risk: RiskSettings
    indicators: IndicatorSettings
    exit: ExitRules
    delta: DeltaSettings


def validate(cfg: AppConfig) -> None:
    r, e, i = cfg.risk, cfg.exit, cfg.indicators
    if not 1 <= r.leverage <= 100:
        raise ValueError("risk.leverage must be between 1 and 100")
    if not 0 < r.risk_pct_of_equity <= 5:
        raise ValueError("risk.risk_pct_of_equity must be in (0, 5]")
    if not 0 <= r.maintenance_margin_rate <= 0.05:
        raise ValueError("risk.maintenance_margin_rate must be in [0, 0.05]")
    if not 0 <= r.liquidation_buffer < 1:
        raise ValueError("risk.liquidation_buffer must be in [0, 1)")
    multiples = [m for m, _ in e.ladder]
    fractions = [f for _, f in e.ladder]
    if any(m <= 0 for m in multiples) or multiples != sorted(multiples):
        raise ValueError("exit.ladder R multiples must be positive and ascending")
    if any(not 0 < f <= 1 for f in fractions) or sum(fractions) > 1.0 + 1e-9:
        raise ValueError("exit.ladder fractions must be in (0, 1] and sum to at most 1")
    if not 0 < e.giveback_fraction < 1:
        raise ValueError("exit.giveback_fraction must be in (0, 1)")
    if not 1 <= e.invalidation_min_hits <= 4:
        raise ValueError("exit.invalidation_min_hits must be between 1 and 4")
    if e.time_stop_bars < 1:
        raise ValueError("exit.time_stop_bars must be at least 1")
    if i.ema_fast >= i.ema_slow:
        raise ValueError("indicators.ema_fast must be shorter than ema_slow")


def load_config(path: Path | str | None = None) -> AppConfig:
    p = Path(path) if path else DEFAULT_CONFIG_PATH
    with p.open("rb") as fh:
        raw = tomllib.load(fh)
    m, r, i, e, d = raw["market"], raw["risk"], raw["indicators"], raw["exit"], raw["delta"]
    cfg = AppConfig(
        market=MarketSettings(str(m["symbol"]), str(m["resolution"]), float(m["contract_value"])),
        risk=RiskSettings(
            leverage=int(r["leverage"]),
            risk_pct_of_equity=float(r["risk_pct_of_equity"]),
            maintenance_margin_rate=float(r["maintenance_margin_rate"]),
            liquidation_buffer=float(r["liquidation_buffer"]),
        ),
        indicators=IndicatorSettings(**i),
        exit=ExitRules(
            ladder=tuple((float(a), float(b)) for a, b in e["ladder"]),
            breakeven_at_r=float(e["breakeven_at_r"]),
            breakeven_buffer_r=float(e["breakeven_buffer_r"]),
            trail_start_r=float(e["trail_start_r"]),
            trail_atr_mult=float(e["trail_atr_mult"]),
            giveback_after_r=float(e["giveback_after_r"]),
            giveback_fraction=float(e["giveback_fraction"]),
            time_stop_bars=int(e["time_stop_bars"]),
            time_stop_min_r=float(e["time_stop_min_r"]),
            invalidation_min_hits=int(e["invalidation_min_hits"]),
        ),
        delta=DeltaSettings(str(d["base_url"])),
    )
    validate(cfg)
    return cfg


def with_leverage(cfg: AppConfig, leverage: int) -> AppConfig:
    updated = replace(cfg, risk=replace(cfg.risk, leverage=int(leverage)))
    validate(updated)
    return updated


def load_env_file(path: Path | str | None = None) -> None:
    """Load KEY=VALUE pairs from a .env file without overriding variables already set."""
    p = Path(path) if path else REPO_ROOT / ".env"
    if not p.is_file():
        return
    for raw_line in p.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def delta_credentials() -> tuple[str | None, str | None]:
    return os.environ.get("DELTA_API_KEY") or None, os.environ.get("DELTA_API_SECRET") or None


def effective_base_url(cfg: AppConfig) -> str:
    return os.environ.get("DELTA_BASE_URL") or cfg.delta.base_url
