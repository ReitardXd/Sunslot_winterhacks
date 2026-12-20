<p align="center"><img src="assets/banner.png" alt="SunSlot" width="760"></p>

# SunSlot

**Where will your clothes actually dry?**

A shadow-aware sunlight map and rooftop drying-slot scheduler for dense Indian
neighbourhoods. Built for the WeMakeDevs x AWS WinterHacks 2026 hackathon.

In dense residential areas, neighbouring buildings cast long winter shadows and clouds
change the picture hour by hour, so nobody knows which rooftop dries clothes best, or
when. SunSlot works that out and then fairly assigns households to shared rooftop slots.

[Live demo](https://main.d9qrnp4d15uvm.amplifyapp.com) · [Writeup](https://reitardxd.tech/posts/sunslot/) · [Source](https://github.com/ReitardXd/Sunslot_winterhacks)

## What it does

- **3D shadow map** of a real Chennai neighbourhood (Perungudi / Palavakkam). Building
  shadows sweep across it as the day plays, computed from sun position and building heights.
- **Weather-aware rooftop scores.** Each rooftop is scored hourly from its shadow exposure and the
  Open-Meteo forecast (direct vs diffuse radiation, rain, humidity, wind), with the best
  3-hour drying windows recommended.
- **Slot scheduler.** An OR-Tools CP-SAT model assigns households to shared (rooftop, 2-hour) slots,
  maximising sunlight, guaranteeing nobody is starved, and protecting the worst-off
  household. It is compared on screen against first-come-first-served and greedy baselines.
- **Stable re-solve.** When bookings are cancelled, the plan is re-solved with a penalty for moving
  existing households, and the diff shows who moved.

![SunSlot screenshot](assets/screenshot.png)

## How it works

**Shadows.** Sun position uses hand-written NOAA formulas (no external library), sampled every
15 minutes in Asia/Kolkata. A rooftop at height z is shaded if a building at horizontal
distance d along the sun azimuth has height above z + d * tan(altitude). The same logic,
sweeping each footprint along the shadow vector, draws the ground shadows on the map.
Shadow polygons are precomputed into `frontend/public/data/shadows.json` for 18 Dec; the sun
path varies negligibly across the week.

**Weather scoring.** Per rooftop and hour: `effective = sunlit_fraction * direct + diffuse`.
Shadows block only the direct beam, so on overcast hours shade barely matters. Rain of 0.2 mm or
more vetoes the hour, and humidity, wind and rain probability adjust the score. These
factors are defensible heuristics, not a calibrated drying model.

**Scheduler.** Variables are household-to-(rooftop, start hour) assignments. Hard constraints:
rooftop capacity per hour, one slot per household, household availability windows, and
no slots in rain. The objective maximises slot quality, rewards serving everyone, penalises the
worst-off household's regret, and rewards keeping an existing booking. The solver is
warm-started from the greedy plan, and if it hits its time limit it returns that plan
with status `FALLBACK`.

## Architecture

```
Browser (React + TypeScript + MapLibre GL)
   ^  static app + data/buildings.geojson, data/shadows.json
   |  served by AWS Amplify Hosting; CARTO basemap tiles (plain fallback)
   |  HTTPS: /api/spots, /api/forecast, /api/availability, /api/schedule,
   |         /api/reschedule, /api/plans, /api/dates, /health
   v
API Gateway (HTTP API) --> AWS Lambda: SunSlotApi (container image from ECR)
                             FastAPI + Mangum, shadow/availability engine,
                             Open-Meteo client, OR-Tools CP-SAT scheduler
                               |              |                |
                               v              v                v
                   DynamoDB PlansTable   Open-Meteo API   CloudWatch Logs
                   (plan versions)       (baked snapshot  (14-day retention)
                                          fallback)
```

![Architecture](assets/architecture.png)

Infrastructure is defined with AWS SAM in `infra/template.yaml`, which creates the HTTP API,
the Lambda and its ECR image, the DynamoDB table, the log group and the IAM role. The frontend
is hosted separately on AWS Amplify. Buildings, rooftops, households and a forecast snapshot
are baked into the Lambda image, and `shadows.json` is precomputed offline into
`frontend/public/data`. Locally, plan versions are kept in memory instead of DynamoDB.
Requests are throttled at the HTTP API (5 requests per second steady, burst 10) so the public,
login-less solver cannot burn the account's credits; over-limit requests get HTTP 429.

## Results

200 synthetic households, 12 rooftops, 21 Dec forecast, solver limit 8 s (`python -m scheduler.demo --date 2026-12-21 --time 8`):

| Plan | Served | Worst-off slot quality (0-2) | Total quality |
|---|---|---|---|
| First-come, first-served | 194 / 200 | 0.48 | 194.4 |
| Greedy best slot | 194 / 200 | 0.77 | 199.1 |
| SunSlot (CP-SAT) | 200 / 200 | 0.77 | 208.3 |

CP-SAT serves every household and delivers 4.6% more total sunlight than greedy and 7.2% more than first-come. The worst-off household gets 0.77 versus 0.48 under first-come (on this forecast it ties with greedy). The solve is near-optimal (status FEASIBLE at the 8 s limit).

After cancelling 8 bookings, **2 households move** with the move penalty versus **77** without it, at nearly the same total quality (200.8 versus 202.0).

Numbers vary with the forecast day and the solve time.

## Quick start

Requires Python 3.12 and Node 20+.

```bash
# backend (terminal 1)
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest -q
SUNSLOT_OFFLINE=1 uvicorn app.main:app --port 8000     # Windows: $env:SUNSLOT_OFFLINE="1"; uvicorn app.main:app --port 8000

# frontend (terminal 2)
cd frontend
npm install
npm run dev                        # http://localhost:5173
```

The frontend calls `http://localhost:8000` by default. To use a deployed API, create
`frontend/.env.local` containing `VITE_API_URL=<your ApiUrl>` and restart `npm run dev`.

Terminal demo without the UI: `cd backend && python -m scheduler.demo --time 8`.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | status and which plan store is in use |
| GET | `/api/dates` | dates covered by the forecast |
| GET | `/api/spots` | rooftops |
| GET | `/api/forecast?date=` | hourly forecast |
| GET | `/api/availability?date=&len=&top=` | per-rooftop hourly scores and best windows |
| POST | `/api/schedule` | solve; returns FCFS, greedy and CP-SAT plans |
| POST | `/api/reschedule` | cancel and re-solve with a move penalty; returns the diff |
| GET | `/api/plans?date=` | stored plan versions |

## Data

- `data/buildings.geojson`: 363 buildings from OpenStreetMap. Heights come from OSM tags where present, a
  few hand-verified overrides (`data/height-overrides.json`), and the rest are estimated from
  footprint area. The map colours show height, with a toggle for data quality.
- `data/spots.json`, `data/households.json`: demo rooftops and synthetic households.
- `data/forecast-snapshot.json`: saved Open-Meteo response used when the live call fails.

Regenerating (the generators refuse to overwrite existing files without `--force`):

```bash
node scripts/apply-heights.mjs                       # apply height-overrides.json
node scripts/estimate-heights.mjs                    # estimate remaining heights
cd backend
python -m shadow.export_shadows                      # rebuild shadows.json
python -m shadow.recommend --date <today> --save ../data/forecast-snapshot.json   # refresh the snapshot
```

## Deploy to AWS

Needs the AWS CLI, SAM CLI and Docker, with an IAM user (not root) configured via `aws configure`.

```bash
cd infra
sam validate --lint
sam build
sam deploy --guided      # stack: sunslot, region: ap-south-1
```

At the `AllowedOrigins` prompt, enter the exact origin the frontend runs from (for example
`http://localhost:5173`). Then check `<ApiUrl>/health`, which should report `"store":"dynamodb"`.
The HTTP API is throttled in `infra/template.yaml` (`SunSlotHttpApi`: 5 requests/second steady,
burst 10); adjust those values there if you expect more traffic.

Live demo: https://main.d9qrnp4d15uvm.amplifyapp.com (frontend hosted on AWS Amplify; the API's
CORS allows this origin alongside localhost). Project writeup: https://reitardxd.tech/posts/sunslot/

Remove everything afterwards with `sam delete --stack-name sunslot`.

## Repository layout

```
frontend/   React, TypeScript, Vite, Tailwind, MapLibre GL
backend/    app/ (FastAPI), shadow/ (sun, geometry, availability), scheduler/, common/, tests/
data/       buildings, rooftops, households, forecast snapshot
scripts/    building fetch and height tools
infra/      AWS SAM template
assets/     banner, architecture diagram, screenshots
```

## Limitations

One neighbourhood, 12 demo rooftops, synthetic households. Most building heights are estimated.
Scoring weights are heuristics. No login or real booking flow yet.

## Team

Built during WinterHacks 2026 (17-20 Dec) by [ReitardXd](https://github.com/ReitardXd) and
[kinglo2005](https://github.com/kinglo2005). Weather data from [Open-Meteo](https://open-meteo.com).
Building data from OpenStreetMap contributors.
