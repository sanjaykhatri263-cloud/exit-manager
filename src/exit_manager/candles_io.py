"""CSV storage for local candle backups. Time is unix seconds (candle open)."""

from __future__ import annotations

import csv
from pathlib import Path

from .models import Candle

FIELDS = ["time", "open", "high", "low", "close", "volume"]


def write_candles_csv(path: Path | str, candles: list[Candle]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(FIELDS)
        for c in candles:
            writer.writerow([c.time, c.open, c.high, c.low, c.close, c.volume])


def read_candles_csv(path: Path | str) -> list[Candle]:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        candles = [
            Candle(
                time=int(float(row["time"])),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row.get("volume") or 0.0),
            )
            for row in csv.DictReader(fh)
        ]
    return sorted(candles, key=lambda c: c.time)
