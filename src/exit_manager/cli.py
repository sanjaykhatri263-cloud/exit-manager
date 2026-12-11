"""Command-line entry point: exit-manager doctor | check | replay | fetch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .candles_io import read_candles_csv, write_candles_csv
from .config import (
    DEFAULT_CONFIG_PATH,
    AppConfig,
    delta_credentials,
    effective_base_url,
    load_config,
    load_env_file,
    with_leverage,
)
from .delta.client import DeltaClient, fetch_history
from .journal import Journal
from .models import Side
from .replay import autopsy, replay_trade
from .risk import check_stop, notional_usd, required_margin, size_for_risk


def cmd_doctor(cfg: AppConfig, args: argparse.Namespace) -> int:
    key, secret = delta_credentials()
    print(f"config file:     {args.config or DEFAULT_CONFIG_PATH}")
    print(f"market:          {cfg.market.symbol} on {cfg.market.resolution} candles")
    print(f"leverage:        {cfg.risk.leverage}x (variable; set in config/default.toml or with --leverage)")
    print(f"risk per trade:  {cfg.risk.risk_pct_of_equity}% of equity")
    print(f"delta base URL:  {effective_base_url(cfg)}")
    print(f"credentials:     key {'set' if key else 'MISSING'}, secret {'set' if secret else 'MISSING'} (values never printed)")
    return 0


def cmd_check(cfg: AppConfig, args: argparse.Namespace) -> int:
    side = Side(args.side)
    chk = check_stop(
        side,
        args.entry,
        args.stop,
        cfg.risk.leverage,
        cfg.risk.maintenance_margin_rate,
        cfg.risk.liquidation_buffer,
    )
    print(f"leverage {cfg.risk.leverage}x -> estimated liquidation {chk.liquidation_price:.4f}")
    print(f"stop {args.stop:g} vs entry {args.entry:g}: {chk.reason}")
    if args.equity:
        contracts = size_for_risk(
            args.equity, cfg.risk.risk_pct_of_equity, args.entry, args.stop, cfg.market.contract_value
        )
        notional = notional_usd(args.entry, contracts, cfg.market.contract_value)
        print(f"size for {cfg.risk.risk_pct_of_equity}% risk on {args.equity:g}: {contracts:.4f} contracts")
        print(f"notional {notional:,.2f}; margin at {cfg.risk.leverage}x {required_margin(notional, cfg.risk.leverage):,.2f}")
    return 0 if chk.ok else 2


def cmd_replay(cfg: AppConfig, args: argparse.Namespace) -> int:
    side = Side(args.side)
    candles = read_candles_csv(args.candles)
    chk = check_stop(
        side,
        args.entry,
        args.stop,
        cfg.risk.leverage,
        cfg.risk.maintenance_margin_rate,
        cfg.risk.liquidation_buffer,
    )
    if not chk.ok:
        print(f"WARNING: {chk.reason}. The engine will raise critical alerts during the replay.", file=sys.stderr)
    result = replay_trade(
        candles,
        side,
        args.entry_index,
        args.entry,
        args.stop,
        args.contracts,
        cfg,
        liquidation_price=chk.liquidation_price,
    )
    journal = Journal(args.journal) if args.journal else None
    for event in result.events:
        print(json.dumps(event))
        if journal:
            journal.write("exit_event", **event)
    summary = autopsy(result)
    print(json.dumps(summary, indent=2))
    if journal:
        journal.write("trade_autopsy", **summary)
    return 0


def cmd_fetch(cfg: AppConfig, args: argparse.Namespace) -> int:
    resolution = args.resolution or cfg.market.resolution
    with DeltaClient(effective_base_url(cfg)) as client:
        candles = fetch_history(client, cfg.market.symbol, resolution, args.days)
    write_candles_csv(args.out, candles)
    print(f"wrote {len(candles)} {resolution} candles for {cfg.market.symbol} to {args.out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="exit-manager", description="Rule-based exit management for Delta perpetuals.")
    parser.add_argument("--config", type=Path, default=None, help="TOML config (default: config/default.toml)")
    parser.add_argument("--leverage", type=int, default=None, help="override risk.leverage for this run")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="show effective settings and whether credentials are set")

    check = sub.add_parser("check", help="check a stop against liquidation and size a position")
    check.add_argument("--side", required=True, choices=["long", "short"])
    check.add_argument("--entry", type=float, required=True)
    check.add_argument("--stop", type=float, required=True)
    check.add_argument("--equity", type=float, default=None)

    replay = sub.add_parser("replay", help="run the exit engine over saved candles")
    replay.add_argument("--candles", type=Path, required=True)
    replay.add_argument("--side", required=True, choices=["long", "short"])
    replay.add_argument("--entry-index", type=int, required=True, help="index of the entry candle")
    replay.add_argument("--entry", type=float, required=True)
    replay.add_argument("--stop", type=float, required=True)
    replay.add_argument("--contracts", type=float, required=True)
    replay.add_argument("--journal", type=Path, default=None)

    fetch = sub.add_parser("fetch", help="download candle history from Delta into CSV (needs network access)")
    fetch.add_argument("--out", type=Path, required=True)
    fetch.add_argument("--days", type=float, default=14)
    fetch.add_argument("--resolution", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    load_env_file()
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    if args.leverage is not None:
        cfg = with_leverage(cfg, args.leverage)
    handlers = {"doctor": cmd_doctor, "check": cmd_check, "replay": cmd_replay, "fetch": cmd_fetch}
    return handlers[args.command](cfg, args)


if __name__ == "__main__":
    sys.exit(main())
