"""Read-only HTTP API for the paper dashboard.

This service exposes the existing replay engine. It has no order-placement routes,
does not load Delta credentials, and never submits exchange orders.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator

from .config import load_config
from .models import Candle, Side
from .replay import autopsy, replay_trade

app = FastAPI(
    title="exit-manager paper API",
    version="0.1.0",
    description="Read-only SOLUSDT paper replay using the existing Python exit engine.",
)

# The API is stateless and read-only. The browser dashboard is hosted separately
# on GitHub Pages; operators should still deploy this service behind HTTPS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class CandleInput(BaseModel):
    time: int = Field(description="Unix timestamp in seconds")
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0

    def to_candle(self) -> Candle:
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("candle high must be >= open, close and low")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("candle low must be <= open, close and high")
        return Candle(**self.model_dump())


class PaperReplayRequest(BaseModel):
    symbol: str = "SOLUSDT"
    candles: Annotated[list[CandleInput], Field(min_length=2, max_length=20000)]
    side: Side
    entry_index: int = Field(ge=0)
    entry_price: float = Field(gt=0)
    stop: float = Field(gt=0)
    contracts: float = Field(gt=0)
    liquidation_price: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_request(self):
        if self.symbol != "SOLUSDT":
            raise ValueError("This deployment is restricted to SOLUSDT.")
        if self.entry_index >= len(self.candles) - 1:
            raise ValueError("entry_index must identify a candle with at least one later candle.")
        times = [c.time for c in self.candles]
        if times != sorted(times):
            raise ValueError("candles must be in ascending time order.")
        # Validate OHLC consistency before converting to the engine's value type.
        for c in self.candles:
            c.to_candle()
        return self


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": "paper-only", "symbol": "SOLUSDT", "orders_enabled": False}


@app.get("/api/config")
def public_config():
    cfg = load_config()
    return {
        "symbol": cfg.market.symbol,
        "resolution": cfg.market.resolution,
        "leverage": cfg.risk.leverage,
        "risk_pct_of_equity": cfg.risk.risk_pct_of_equity,
        "ladder": [{"r": r, "fraction": f} for r, f in cfg.exit.ladder],
        "breakeven_at_r": cfg.exit.breakeven_at_r,
        "trail_start_r": cfg.exit.trail_start_r,
        "trail_atr_mult": cfg.exit.trail_atr_mult,
        "giveback_after_r": cfg.exit.giveback_after_r,
        "giveback_fraction": cfg.exit.giveback_fraction,
        "time_stop_bars": cfg.exit.time_stop_bars,
        "time_stop_min_r": cfg.exit.time_stop_min_r,
        "invalidation_min_hits": cfg.exit.invalidation_min_hits,
        "orders_enabled": False,
    }


@app.post("/api/paper/replay")
def paper_replay(request: PaperReplayRequest):
    try:
        candles = [item.to_candle() for item in request.candles]
        cfg = load_config()
        result = replay_trade(
            candles=candles,
            side=request.side,
            entry_index=request.entry_index,
            entry_price=request.entry_price,
            stop=request.stop,
            contracts=request.contracts,
            cfg=cfg,
            liquidation_price=request.liquidation_price,
        )
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    state = result.state
    return {
        "mode": "paper-only",
        "symbol": "SOLUSDT",
        "orders_placed": 0,
        "summary": autopsy(result),
        "state": {
            "side": state.side.value,
            "entry_price": state.entry_price,
            "initial_stop": state.initial_stop,
            "current_stop": state.stop,
            "initial_contracts": state.initial_contracts,
            "open_contracts": state.open_contracts,
            "realized_r": round(state.realized_r, 4),
            "closed": state.closed,
            "bars_held": state.bars_held,
            "peak_price": state.peak,
            "exit_reasons": state.exit_reasons,
        },
        "last_close": result.last_close,
        "events": result.events,
    }
