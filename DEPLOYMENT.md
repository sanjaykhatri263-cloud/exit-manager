# Paper dashboard deployment

## Architecture

- `docs/` is the static dashboard deployed to GitHub Pages.
- `src/exit_manager/api.py` is a read-only FastAPI service.
- `POST /api/paper/replay` calls the existing `replay_trade()` function and therefore the existing Python `ExitEngine`. Exit rules are not duplicated in JavaScript.
- The service has no order-placement endpoint and does not load Delta credentials.

GitHub Pages cannot execute Python. The dashboard and Python API must therefore be hosted separately.

## 1. Run the Python service locally

Requires Python 3.11+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pip install -r requirements-web.txt
uvicorn exit_manager.api:app --host 127.0.0.1 --port 8000
```

Check `http://127.0.0.1:8000/api/health`. The dashboard at the GitHub Pages URL will use this local API by default when opened on the same computer. For a remote dashboard, deploy the API behind HTTPS and set the dashboard API base URL in browser local storage under `exitManagerApi` to that service origin.

## 2. Publish the dashboard

The GitHub Actions workflow `.github/workflows/pages.yml` deploys the `docs/` directory on pushes to `main`. In the repository settings, set **Pages → Build and deployment → Source** to **GitHub Actions** if it is not already selected.

Dashboard URL:

`https://sanjaykhatri263-cloud.github.io/exit-manager/`

## 3. Deploy the API separately

Deploy this repository's Python package to a Python 3.11+ host that supports a persistent ASGI web process. Install the package and `requirements-web.txt`, then run:

```bash
uvicorn exit_manager.api:app --host 0.0.0.0 --port 8000
```

Configure the dashboard's `exitManagerApi` browser local-storage value to the HTTPS origin of that service. Do not expose a non-HTTPS public API.

The API currently permits cross-origin requests because the Pages origin and API host differ. It is stateless and read-only; add origin restrictions at deployment once the final API hostname is known. Do not add Delta keys to GitHub Pages, browser storage, or the dashboard.

## Paper replay input

CSV columns: `time,open,high,low,close,volume`. Time is Unix seconds. The dashboard parses the CSV and submits candles to the API. The API validates the request and passes the candles to the existing replay engine. The response includes exit events, current simulated position state, and `autopsy()` metrics.

## Safety

- SOLUSDT only.
- No live orders, order endpoints, Delta authentication, or credential reads in the API.
- Existing Python exit logic and configuration remain authoritative.
- Paper replay is a historical simulation; fills, slippage, fees, funding, and exchange latency may differ in live markets.
- Do not connect production credentials or enable order execution as part of this deployment.
