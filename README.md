# TAAC

Fleet fuel intelligence for TAAC School: diesel-theft leads, consumption, routes, drivers and losses.

## Run

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Tests: `pip install -r requirements-dev.txt && python -m pytest`

## Deploy to Vercel

The app is served through Streamlit's ASGI entry point (`asgi.py`, set in `pyproject.toml`).
It installs at about 557 MB, above the standard 500 MB limit, so large functions must be enabled.

```bash
npx vercel login
npx vercel link
npx vercel env add VERCEL_SUPPORT_LARGE_FUNCTIONS production   # value: 1
npx vercel --prod
```

Check after deploying: page loads, filters work, a download works, a workbook upload works.
Serverless limits: connections last at most 300 s on Hobby (the page reconnects and filters may reset),
and downloads/uploads can fail if a request reaches a different instance.
On an always-on host use: `uvicorn asgi:app --host 0.0.0.0 --port $PORT`.

## Architecture

```
data/*.xlsx
  -> core/loader.py             schema, type and key validation (+ optional Fuel_Sensor sheet)
  -> core/model.py              joins and filters
  -> core/anomaly_detection.py  features, rules, bus baselines, Isolation Forest, sensor drops,
                                per-bus risk report, validation
  -> core/metrics.py            KPIs, driver and bus summaries, losses
  -> views/*.py                 one file per page, including the vehicle card grid
  -> core/assistant.py          rule-based question answering for the dashboard panel
ui/  theme (design tokens), filters, components
```

## Detection engine

```python
from core.anomaly_detection import analyze
result = analyze("data/TAAC_Demo_Dataset.xlsx")
result.bus_report      # one row per bus: score, level, types, timestamps, evidence, steps
result.validation
```

- Fill score: sum of rule points, capped at 100 (see `RULES`).
- Bus score: peak fill + repeat alerts + sensor drop + route deviations + small ML corroboration.
- Critical >=60, High >=35, Watch >=15. ML on its own never exceeds Watch.
- Data-quality issues are listed separately and add no points.
- Bus and driver IDs are join keys, never model features. Planted labels are used only for validation.

## Validation (default settings)

| Detector | Flagged | Planted | Caught |
|---|---|---|---|
| Fuel rules | 70 | 30 | 28 |
| Fuel Isolation Forest | 38 | 30 | 9 |
| Route rule | 11 | 8 | 8 |
| Buses High or Critical | 41 | 15 | 12 |

Injection test: rules find 28% of 15% over-fills, 64% of 30%, 100% of 50%.
When every fill of a bus is inflated by 30%, only 2% are found.
Rule thresholds were chosen with the labels visible; this is **not** a measure of real-world accuracy.

## Limitations

- Synthetic data; alerts need field verification. A score is not a probability or a finding about a person.
- About 10 fills per bus is a thin baseline; chronic theft becomes the baseline.
- Rated mileage and odometer-vs-GPS distance disagree widely in the data.
- No fuel-level sensor data yet; drops while moving are not judged.
- GPS has 3 synthetic pings per trip and no planned route geometry.
- No login. Add authentication before using real driver data.

## Admin and transport manager

Add `admin_password = "..."` to the app's Secrets (or `.streamlit/secrets.toml` locally). Log in as `admin` on the Admin page and create manager logins there. Records are stored in `data/ops.db`, which Streamlit Cloud does not keep across restarts.
