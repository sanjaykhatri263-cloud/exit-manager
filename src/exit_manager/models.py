"""Core value types shared across the package."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Side(str, Enum):
    LONG = "long"
    SHORT = "short"

    @property
    def sign(self) -> int:
        return 1 if self is Side.LONG else -1


@dataclass(frozen=True)
class Candle:
    time: int  # unix seconds, candle open time
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


@dataclass(frozen=True)
class IndicatorSettings:
    """Defaults are the fixed parameters used across all of the user's work."""

    di_length: int = 13
    adx_smoothing: int = 8
    adx_threshold: float = 25.0
    ema_fast: int = 18
    ema_slow: int = 40
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    atr_length: int = 14
