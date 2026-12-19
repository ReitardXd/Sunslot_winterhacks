# SunSlot

**Where will your clothes actually dry?**

Shadow-aware sunlight map + rooftop drying-slot scheduler for dense Indian
neighbourhoods. Built for **WeMakeDevs x AWS WinterHacks 2026** (demo area:
Perungudi / Palavakkam, Chennai).

![SunSlot banner](assets/banner.png)

SunSlot models where the sun actually reaches at rooftop level, combines that
with live weather, and uses an OR-Tools CP-SAT optimiser to share limited
rooftop drying space fairly between households — instead of first-come or
greedy booking that leaves people in the shade.

---

## What it does

- **3D neighbourhood map** — MapLibre GL map with extruded buildings, 12
  rooftop drying spots and precomputed ground shadows that sweep across the
  lanes as you drag the time slider (or press Play to run through the day).
- **Real sun + real weather** — NOAA solar position formulas drive the shadow
  engine; live Open-Meteo hourly forecast supplies direct/diffuse radiation,
  rain, humidity, cloud and wind. If the network is unavailable the API and
  frontend fall back to the committed snapshot. Shadows block only the direct
  beam; rain vetoes an hour.
- **Rooftop insight panel** — click a rooftop to see its hourly sun score and
  the best 3-hour drying windows for the selected day, plus live sky conditions
  with a small forecast bar chart.
- **CP-SAT scheduler** — assigns 200 households to `(rooftop, 2-hour slot)`
  pairs, respecting rooftop capacity, each household's availability window,
  and fairness (min-max regret + priority for households with poor past
  allocations). It is shown against first-come-first-served and greedy
  baselines.
- **Cancellation re-solve** — cancel 8 random bookings and re-solve with a
  move penalty; the UI shows how many households had to move versus how many
  would have moved without the penalty, plus the before/after diff.
- **Plan versioning** — every schedule/re-schedule is saved as a version
  (`v1`, `v2`, …) in DynamoDB on Lambda, or in memory locally/tests.
- **Offline-first demo** — precomputed shadows, committed buildings,
  households and forecast snapshot mean the demo does not depend on the
  network (live forecast is optional).

---

## Architecture

`assets/architecture.png` shows the **target** AWS architecture. Much of it is
roadmap, not built yet. What exists today is below; the full plain-text
explanation lives in [`assets/readme.txt`](assets/readme.txt).

| In the diagram | Built today | Status |
|---|---|---|
| Browser (React + MapLibre) | Same | Built; runs locally (`npm run dev`) |
| AWS Amplify hosting | Not set up | Roadmap |
| API Gateway (HTTP API) | Defined in `infra/template.yaml` | Defined, **not deployed** |
| Shadow & Availability Lambda + Scheduler Lambda | **One** Lambda (one FastAPI app) does both | Defined, not deployed |
| S3 for `buildings.geojson` | Data files are baked into the container image | Roadmap |
| DynamoDB: Spots, Households, Bookings, ForecastCache | **One** plans table (versioned plans); spots and households are JSON files in the image | Plans table defined, not deployed |
| EventBridge + Forecast Refresh Lambda | Forecast is fetched on request and cached in memory for 30 min, with a saved snapshot as fallback | Roadmap |
| Cognito (optional login) | No authentication | Roadmap |
| Open-Meteo | Called by the API (read only; the "writes" arrow in the diagram is a mistake) | Built |
| ECR + AWS SAM | SAM template and Dockerfile | Defined, not deployed |

```
  Build / offline pipeline                          Runtime (local or Lambda)
  ─────────────────────────                         ─────────────────────────
  OSM Overpass ──► data/buildings.geojson           React + Vite + MapLibre
  (scripts/fetch-buildings.mjs)                        │  (3D map, Panel, TimeBar)
        │ height estimates / manual overrides         │  fetch /api/*
        ▼                                              ▼
  data/spots.json (12 rooftops)                     FastAPI + Mangum (app/main.py)
  data/households.json (200)                           │  forecast cache (30 min)
  data/forecast-snapshot.json                          │  shadow + weather scoring
  shadow/export_shadows.py                             │  OR-Tools CP-SAT solver
        │                                              │  plan versions (v1, v2, …)
        ▼                                              ▼
  frontend/public/data/shadows.json                 DynamoDB (SUNSLOT_TABLE set)
  frontend/public/data/buildings.geojson            or in-memory store (local/tests)
```

- **Frontend** (`frontend/`): React 19, TypeScript, Vite, Tailwind CSS v4,
  MapLibre GL. `App.tsx` owns state (time, date, fetch results, plan);
  `SunMap.tsx` draws buildings/shadows/rooftop layers and falls back to a
  plain background if the basemap style cannot be fetched; `TimeBar.tsx`
  drives the day playback; `Panel.tsx` renders forecast, rooftop and scheduler
  cards.
- **Backend** (`backend/`): Python. `shadow/` (sun position, geometry,
  availability/windows), `common/forecast.py` (Open-Meteo fetch/parse),
  `scheduler/model.py` (CP-SAT model, baselines, diff, stats),
  `app/main.py` (FastAPI endpoints + Mangum handler), `app/store.py` (plan
  version store), `tests/`.
- **Infra** (`infra/template.yaml`): AWS SAM — DynamoDB table (`pk`/`sk`),
  container-image Lambda (3,008 MB, 29 s timeout, `SUNSLOT_DATA` and
  `SUNSLOT_TABLE` env vars), HTTP API catch-all routes. The Dockerfile builds
  from the repo root and copies the backend modules and required `data/`
  files. The template is validated but **not deployed** in this repository.

---

## Repository layout

```
assets/                 banner, architecture diagram, screenshots, readme.txt
backend/
  app/                  FastAPI app, Mangum handler, plan version store
  common/forecast.py    Open-Meteo fetch + parse (labels are END of hour)
  shadow/               sun position, building geometry, availability, scripts
  scheduler/            CP-SAT model, baselines, diff, household generator
  tests/                pytest suite (67 tests)
  Dockerfile            Lambda container image (Python 3.12)
  requirements.txt      full pinned local environment
  requirements-lambda.txt  minimal Lambda runtime deps
data/                   curated buildings, spots, households, overrides, forecast snapshot
frontend/               React + TS + Vite + Tailwind + MapLibre app
  public/               favicon, icons, og-image, manifest, precomputed map data
  src/                  App, SunMap, Panel, TimeBar, api client, styles
infra/template.yaml     AWS SAM template (DynamoDB + Lambda + HTTP API)
scripts/                Overpass fetch, height estimation, height overrides
README.md               this file
instructions.md         setup/gotchas/backlog for contributors and AI agents
```

---

## Quickstart

Prerequisites: **Python 3.12** (matches the Lambda/Docker runtime; the pinned
`requirements.txt` was frozen on Python 3.14, so a fresh 3.12 venv is
recommended), **Node.js 20+**, and optionally Docker + AWS SAM CLI for
deployment. AWS credentials are not needed for local development or tests.

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-lambda.txt pytest httpx uvicorn   # exact pinned versions (Python 3.12)

python -m pytest -q                 # expect 67 passed
python -m shadow.demo               # per-rooftop sun/shade strip
python -m scheduler.demo --date 2026-12-19 --time 8
```

`uvicorn` and `boto3` are not in the requirements files; `uvicorn` is only
needed to run the API locally, and `boto3` only if you point the local API at
DynamoDB (`SUNSLOT_TABLE`).

### Local API (offline mode)

```bash
cd backend
source .venv/bin/activate
SUNSLOT_OFFLINE=1 uvicorn app.main:app --port 8000
# Windows PowerShell: $env:SUNSLOT_OFFLINE = "1"
```

Then open <http://localhost:8000/health> or <http://localhost:8000/docs>.
Without `SUNSLOT_OFFLINE=1` the API tries Open-Meteo first and falls back to
`data/forecast-snapshot.json`.

### Frontend

```bash
cd frontend
npm install
npm run dev                         # http://localhost:5173
```

The frontend calls the API at `http://localhost:8000` by default. Copy
`frontend/.env.example` to `frontend/.env` and change `VITE_API_URL` if the
API runs elsewhere. The map data (`public/data/buildings.geojson` and
`public/data/shadows.json`) is served statically by Vite.

### Checks

```bash
# backend
cd backend && source .venv/bin/activate && python -m pytest -q

# frontend
cd frontend
npx tsc -b
npm run lint
npm run build
```

---

## API reference

| Method | Path | Query / body | Returns |
|---|---|---|---|
| GET | `/` | — | `{name, health, docs}` |
| GET | `/health` | — | `{ok, buildings, spots, households, store}`; **503** if `SUNSLOT_TABLE` is set but the store fell back to memory |
| GET | `/api/dates` | — | `{today, dates[{date, source}]}`: dates with forecast data, from today (IST) on |
| GET | `/api/spots` | — | list of rooftop spots |
| GET | `/api/forecast` | `date=YYYY-MM-DD` | `{date, source, hours[]}` |
| GET | `/api/availability` | `date`, `len` (1–6, default 3), `top` (1–5, default 3) | per-spot hourly scores, best windows, `direct_sun_h` |
| GET | `/api/plans` | `date`, `limit` (1–50, default 10) | `{date, store, versions[]}` newest first, each with its `parent` version |
| POST | `/api/schedule` | `{date, households?, time_limit?}` | baselines, CP-SAT plan, `version`, `stored` (+ `warning` if not saved) |
| POST | `/api/reschedule` | `{date, prev?, base_version?, cancelled[], time_limit?}` | new plan, `diff`, `without_move_penalty`, `version`, `stored` |

- `households` (optional) overrides the 200 households from
  `data/households.json`; each item is `{id, avail_start, avail_end, past_avg}`.
  1–500 households, unique non-empty ids, `avail_end > avail_start` (else 422).
  Each saved plan version keeps its household set, and reschedule reuses it.
- `prev` on reschedule is `{household_id: {spot, start}}`. **If omitted, the
  latest stored plan for that date is used** (400 if none exists).
- `base_version` on reschedule: the version the client's plan came from. If the
  stored plan has moved on, the API returns **409** instead of overwriting it.
- `cancelled` ids must be households (400 otherwise).
- `time_limit` defaults: schedule `15` s (max 20), reschedule `8` s (max 10).
  Reschedule runs its two solves (with and without move penalty) side by side
  with the same limit, so it takes about `time_limit`.
- `source` is `open-meteo-live` or `snapshot`, per date: live data is used for
  every hour it covers and the snapshot fills the rest.
- Dates outside the forecast range return HTTP 400 with a clear message.

---

## Data and regeneration workflow

The committed data is **hand-curated — do not regenerate casually**:

- `data/buildings.geojson` (363 buildings) is fetched from OSM Overpass and
  committed. You do not need to run `scripts/fetch-buildings.mjs`.
- 362 buildings use estimated heights (from footprint area) and 1 is
  hand-verified (`manual`). To fix a height: click the building in the map
  (popup shows its id), add `"<id>": <height>` to
  `data/height-overrides.json`, then from the repo root run
  `node scripts/apply-heights.mjs`. That updates both `data/buildings.geojson`
  and `frontend/public/data/buildings.geojson`.
- After changing heights, regenerate shadows:
  `cd backend && python -m shadow.export_shadows` (writes
  `frontend/public/data/shadows.json`; currently 43 steps from 06:45 to 17:15
  for 2026-12-18, ~1.8 MB).
- `data/spots.json` (12 spots) and `data/households.json` (200 households)
  have generator scripts (`shadow.make_spots`, `scheduler.make_households`)
  that refuse to overwrite existing files without `--force`.
- `data/forecast-snapshot.json` is a saved Open-Meteo response covering
  **2026-12-17 00:00 to 2026-12-19 23:00 IST** (72 hours). Offline mode cannot
  serve dates outside that range. `shadow.recommend --save FILE` can save a
  fresh live response.

---

## Key numbers (200 households, 12 rooftops, 19 Dec forecast, 8 s solver)

- CP-SAT serves all 200 households; greedy leaves 4 unserved and FCFS leaves 6.
- Worst slot quality 0.82 (CP-SAT) vs 0.44 (greedy) vs 0.47 (FCFS).
- Cancel 8 bookings: 3 households move with the move penalty, 177 without it.
- Numbers depend on the solver time limit and the day's forecast; re-run
  `python -m scheduler.demo --date 2026-12-19 --time 8` before quoting them.

---

## Deploy to AWS (optional, not done yet)

Requires AWS CLI, AWS SAM CLI, Docker and AWS credentials (never commit
credentials). The stack creates a DynamoDB table, an ECR-backed Lambda
container and an HTTP API.

```bash
cd infra
sam validate --lint
sam build
sam deploy --guided     # stack: sunslot, region: ap-south-1, allow ECR repo creation
curl <ApiUrl>/health
sam delete              # remove everything after judging to avoid charges
```

- The first request is slow (cold start + optional live forecast fetch). Keep
  the Lambda warm before a demo.
- Build the frontend with `VITE_API_URL=<ApiUrl>` before hosting (e.g.
  Amplify/S3) — otherwise the built app still targets `localhost:8000`.
- `AWS::Serverless` image deployments use an ECR repository; `sam deploy
  --guided` can create it.
- CORS only allows the origins in `SUNSLOT_CORS_ORIGINS` (local Vite servers by
  default). When deploying, pass the hosted frontend's address:
  `sam deploy --parameter-overrides AllowedOrigins=https://your-frontend.example`.
- Lambda logs are kept for 14 days.

---

## Demo script (2 minutes)

1. Map: press Play or drag the time slider — shadows sweep across the lanes.
2. Click a rooftop: see forecast-aware sun score and best 3-hour windows.
3. Run scheduler: compare FCFS, greedy and CP-SAT (served, worst-off, mean).
4. Cancel 8 bookings: re-solve moves only a handful of households; diff shown.
5. Architecture slide: Lambda container, API Gateway, DynamoDB, Open-Meteo.

---

## Status, known issues and backlog

- Repo tests: **67 passed** (backend) with clean `tsc`, `oxlint` and Vite build.
- If CP-SAT finds no solution within the time limit, the API returns the
  warm-start plan with status `FALLBACK` instead of an error.
- The date buttons come from `GET /api/dates`, so the app only offers dates
  the forecast covers. Offline, that is the snapshot (2026-12-17 to 2026-12-19).
- More known issues are documented in [`instructions.md`](instructions.md).
- Not yet implemented: authentication/Cognito, DynamoDB TTL/backups, plan
  history UI, hosted frontend, CI. See `instructions.md` for the prioritised
  list and contributor/AI-agent guidance.

---

## Credits

Built at **WeMakeDevs x AWS WinterHacks 2026**.
Data: OpenStreetMap (Overpass), Open-Meteo forecast, NOAA solar formulas.
Stack: FastAPI, Mangum, OR-Tools CP-SAT, Shapely, React, Vite, Tailwind CSS,
MapLibre GL, AWS Lambda / DynamoDB / API Gateway via SAM.
