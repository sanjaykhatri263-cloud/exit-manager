# exit-manager

Rule-based stop-loss and profit-taking for Delta Exchange perpetual futures.
Current scope: **SOLUSDT exits only**. Entry logic is deliberately out of scope for now.

## Status

| Component | State |
|---|---|
| Exit engine: ladder, breakeven lock, ATR trail, give-back lock, time stop, invalidation, liquidation guard | Built, unit-tested offline |
| Indicators: ATR, EMA, MACD, DMI/ADX (fixed parameters: DI 13, ADX smoothing 8, threshold 25, EMA 18/40, MACD 12/26/9) | Built, unit-tested offline |
| Liquidation estimate and stop check | Built. Uses an estimate until Delta's figure is wired in |
| Replay on saved candles (paper trading) with trade autopsy | Built |
| Delta request signing (headers, prehash, HMAC-SHA256) | Built per Delta's docs; the prehash format is tested against the documented example |
| Delta public candles and products | Built. Query parameter names and time units are **not yet verified** against a live response |
| Delta signed positions | Built. **Not yet verified** live |
| Order placement | **Not built.** Waits for testnet verification |
| Live monitoring loop, dashboard | Not built |

## Safety rules in the code

- Stops only tighten. A request to widen is refused and returned for the journal.
- Leverage is a config variable. It sets liquidation distance and margin, not the loss per trade. Loss per trade comes from `risk_pct_of_equity`.
- A stop must sit inside the estimated liquidation distance by the configured buffer, or the check fails.
- Credentials come from environment variables or a local `.env` file. They are never printed and never committed.
- Use API keys with trade permission only, no withdrawal permission, and an IP whitelist.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest

exit-manager doctor
exit-manager check --side long --entry 150.0 --stop 147.0 --equity 1000
exit-manager --leverage 5 check --side long --entry 150.0 --stop 147.0
```

Download candle history (needs Delta reachable from your machine):

```bash
cp .env.example .env          # add your keys; testnet keys also work here
exit-manager fetch --out data/SOLUSDT_3m.csv --days 14
exit-manager replay --candles data/SOLUSDT_3m.csv --side long \
  --entry-index 200 --entry 150.0 --stop 147.0 --contracts 10 \
  --journal journal/sol.jsonl
```

Use real prices from your position when you run `check` and `replay`. The numbers above are placeholders.

## Configuration

All settings live in `config/default.toml` and are validated on load. Leverage is in `[risk]`, or override it per run with `--leverage`.

## Delta endpoints

- Production (keys created on Delta India): `https://api.india.delta.exchange`
- Testnet (keys created on the Demo account): `https://cdn-ind.testnet.deltaex.org`
- `https://api.delta.exchange` is Delta Global. It does not accept India keys.

## Verify before going live

1. Run `fetch` against testnet. Confirm the candle time unit (seconds) and the response shape.
2. Confirm the SOL product symbol and `contract_value` on Delta's product page.
3. Replace `maintenance_margin_rate` with Delta's figure for the product.
4. Compare the estimated liquidation price to the exchange-reported one on a small test position.
5. If the keys are IP-whitelisted, whitelist the machine or server that runs the monitor.

## Roadmap

1. Verify candles and positions on testnet.
2. Place reduce-only stop and ladder orders on the exchange, so protection holds even if this app is offline.
3. Live monitor with alerts and journal.
4. Breeze adapter for NIFTY/SENSEX options: premium-based stops, expiry rules.
5. Dashboard.
6. Entry logic (deferred).

## Publish to GitHub

```bash
gh auth login
gh repo create exit-manager --private --source=. --remote=origin --push
```
