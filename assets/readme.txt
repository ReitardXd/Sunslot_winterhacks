SUNSLOT
=======
Where will your clothes actually dry? Shadow-aware sunlight map + CP-SAT rooftop
drying-slot scheduler for dense Indian neighbourhoods (demo area: Perungudi /
Palavakkam, Chennai). WeMakeDevs x AWS WinterHacks 2026.

See ../README.md for the full project overview and ../instructions.md for
setup gotchas, known issues and the improvement backlog.

THIS FOLDER (assets/)
  architecture.png    TARGET AWS architecture (much of it is roadmap; see the
                      "built today" table in ../README.md)
  banner.png          social-preview banner (also used by the README)
  Early_project.png   early screenshot (3D buildings only)
  readme.txt          this file: what the project is and how it is built


WHAT IT DOES
  1. Shadow engine: real sun position (NOAA formulas) + building footprints and
     heights -> which rooftops are in direct sun at each 15-minute step.
  2. Weather: live Open-Meteo hourly forecast (direct + diffuse radiation, rain,
     humidity, cloud, wind), falling back to a committed snapshot. Shadows only
     block the direct beam, so on cloudy hours shade barely matters and rain
     vetoes the hour.
  3. Drying windows: best 3-hour window per rooftop.
  4. Scheduler: OR-Tools CP-SAT assigns households to (rooftop, 2-hour slot):
     maximise sunlight, nobody starved, min-max fairness, priority for
     households with poor history, and a bonus for keeping existing bookings.
     Compared against first-come-first-served and greedy.
  5. Cancellation re-solve: stable plan + diff of who moved, plus a comparison
     solve without the move penalty.
  6. Plan versioning: every schedule/re-schedule saves a new plan version
     (DynamoDB when SUNSLOT_TABLE is set, in-memory otherwise).
  7. Frontend: 3D MapLibre map with ground shadows, rooftop occupancy dots,
     sky forecast card, rooftop detail/windows, scheduler bars, cancel/diff
     card, day playback slider, map key and building colour toggle.
  8. API: FastAPI on AWS Lambda (container image) behind an HTTP API, via SAM.


ARCHITECTURE
============
There are two halves: an offline/build-time data pipeline (scripts and committed
artifacts) and a runtime request path (React frontend -> FastAPI/Lambda ->
DynamoDB + forecast). Code lives in three places: frontend/ (React/TS),
backend/ (Python) and infra/ (SAM).

  BUILD / OFFLINE PIPELINE
  ------------------------
  OSM Overpass
    scripts/fetch-buildings.mjs  (already run; data committed)
        -> data/buildings.geojson (363 buildings, local coords converted at load)
    scripts/estimate-heights.mjs
        -> footprint-area heuristic for buildings without real height
           (362 buildings are "estimated"; 1 is "manual" via overrides)
    data/height-overrides.json + scripts/apply-heights.mjs
        -> writes BOTH data/buildings.geojson and
           frontend/public/data/buildings.geojson (they must stay identical)
    backend/shadow/make_spots.py
        -> data/spots.json (12 sun-stratified rooftops, capacity per spot)
    backend/scheduler/make_households.py
        -> data/households.json (200 synthetic households + past_avg)
    backend/shadow/export_shadows.py
        -> frontend/public/data/shadows.json
           (merged ground-shadow polygons for every 15-min step of 2026-12-18;
            43 steps 06:45-17:15, ~1.8 MB, keyed by minutes since midnight)
    Open-Meteo -> data/forecast-snapshot.json (72 h: 2026-12-17..19 IST)

  RUNTIME BACKEND  (backend/app/main.py, FastAPI + Mangum)
  --------------------------------------------------------
  Request flow:
    GET /                       -> API name and links
    GET /health                 -> index/spot/household counts + store kind
                                   (503 if DynamoDB is configured but unavailable)
    GET /api/dates              -> dates with forecast data, from today (IST) on
    GET /api/spots              -> spots from data/spots.json
    GET /api/forecast?date=...  -> UTC->IST parsed hourly forecast
    GET /api/availability?date  -> per-spot hourly scores + best windows
    GET /api/plans?date         -> plan version history
    POST /api/schedule          -> baselines + CP-SAT plan, saved as version
    POST /api/reschedule        -> stable re-solve + no-move comparison + diff

  On import main.py loads buildings into a Shapely STRtree (shadow/geometry.py),
  spots and households. Forecast is cached in-process for 30 minutes: if the
  request is not offline it asks Open-Meteo (8 s timeout), else uses the saved
  snapshot. Day reports (per-spot scores/windows) are cached per date; the
  cache is cleared whenever the forecast refreshes.

  Scoring pipeline (shadow/availability.py):
    for each 15-min sunlight step -> which 15-min bins are sunlit
    -> hourly sunlit fraction (frac) per spot
    -> effective W/m2 = frac * direct + diffuse      (shadow blocks beam only)
    -> score = clamp(eff/700) * humidity factor (0.35..1.0)
               * wind factor (1 + min(wind,20)*0.01)
               * (1 - 0.5 * rain_prob/100)
    -> rain >= 0.2 mm forces score 0 and vetoes any window containing it
    -> best 3-hour windows: top non-overlapping 3-hour runs of non-rain hours.

  Scheduler (scheduler/model.py, OR-Tools CP-SAT):
    slot = (spot_id, start_hour) lasting DUR=2 hours; SCALE=1000 integer units.
    Variables x[h, slot] (bool) for each household and allowed slot inside its
    availability window; at most one slot per household; for each (spot, hour)
    coverage <= spot capacity.
    Objective: sum(weighted slot quality) + 1500 * served
               + move bonus (400 if slot == previous slot)
               - 3 * max_regret (min-max fairness across households)
    Weight multiplier = 1 + 0.5 * (1 - past_avg) when history exists.
    Warm start: previous assignment when re-solving, else greedy assignment.
    Baselines: FCFS (earliest feasible slot) and greedy (best quality slot).
    Solver returns OPTIMAL/FEASIBLE; anything else raises RuntimeError -> 500.
    Reschedule runs the stable solve, then a second solve with move weight 0
    (capped at 5 s) to report how many households would have moved "for free".

  Persistence (app/store.py):
    MakeStore picks DynamoStore if SUNSLOT_TABLE is set and boto3 initialises,
    else MemoryStore. DynamoDB schema: pk = "PLAN#<date>", sk = "v000001"...
    save() uses conditional put (attribute_not_exists(sk)) and retries on
    ConditionalCheckFailedException; latest()/history() query descending.
    History rows contain version, created, note, assigned count (no payload).

  Runtime frontend (frontend/src):
    App.tsx      owns time (minutes since midnight, 15-min steps, 06:00-18:30),
                 day playback interval (140 ms), date, colour mode, API results
                 (tagged with the date they were fetched for), busy/error state;
                 builds the spots FeatureCollection (occupancy per hour).
    SunMap.tsx   MapLibre GL map; tries Carto style URL (4 s timeout) and falls
                 back to a plain background so buildings/shadows/spots still
                 render offline; layers: 3D building extrusions, ground shadow
                 fill, rooftop halo + circle dots (size=capacity, colour=fill
                 level, click selects and eases to the spot); building click
                 popup with id/height/source.
    TimeBar.tsx  bottom time slider + play/pause button.
    Panel.tsx    date chips + forecast source badge, Sky forecast bars card,
                 Rooftop detail + best windows, Scheduler baseline bars,
                 cancellation results/diff card.
    api.ts       fetch wrapper, VITE_API_URL (default http://localhost:8000),
                 typed response shapes and endpoint helpers.
    index.html + public/: metadata, favicon.svg, PNG icons, og-image,
                 site.webmanifest; public/data holds map buildings/shadows.
    Styling: Tailwind CSS v4 via @tailwindcss/vite, plus custom range slider
    styles in src/index.css.

  AWS DEPLOYMENT TOPOLOGY (infra/template.yaml, validated; not deployed in repo)
  -----------------------------------------------------------------------------
    Browser (static frontend, e.g. Amplify/S3, built with VITE_API_URL)
        -> HTTP API (API Gateway)  [MAX 30 s; Lambda Timeout 29 s]
            -> SunSlotApi Lambda (container image from backend/Dockerfile,
               MemorySize 3008 for CP-SAT CPUs, x86_64)
                 env: SUNSLOT_DATA=/var/task/data
                      SUNSLOT_TABLE=<PlansTable>
                 IAM: DynamoDBCrudPolicy on PlansTable
                 -> PlansTable (DynamoDB, PAY_PER_REQUEST, pk HASH / sk RANGE)
                 -> external Open-Meteo HTTPS (optional; snapshot fallback)
    backend/Dockerfile: public.ecr.aws/lambda/python:3.12, installs
    requirements-lambda.txt, copies backend modules and data files, CMD
    app.main.handler (Mangum wraps FastAPI with lifespan="off").
    First request can be slow (cold start + live forecast); keep warm before
    a demo. sam build uses DockerContext ".." (repo root) and Dockerfile
    backend/Dockerfile. Delete the stack after judging (sam delete).


REPO LAYOUT
  frontend/   React + TypeScript + Vite + Tailwind + MapLibre GL
  backend/    Python: shadow/ (sun, geometry, availability), scheduler/
              (CP-SAT model, demos, generators), common/ (forecast),
              app/ (FastAPI, store), tests/
  data/       buildings.geojson (hand-curated, committed), spots.json,
              households.json, height-overrides.json, forecast-snapshot.json
  scripts/    fetch-buildings.mjs, apply-heights.mjs, estimate-heights.mjs
  infra/      template.yaml (AWS SAM)
  assets/     this folder: diagrams, banner, screenshots


SETUP ON LINUX / MACOS
  Prereqs: Python 3.12 recommended (matches Lambda/Docker), Node.js 20+.
  Backend:
    cd backend
    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements-lambda.txt pytest httpx uvicorn
    python -m pytest -q                 # expect 67 passed
    python -m shadow.demo
    python -m scheduler.demo --date 2026-12-19 --time 8
  Frontend (second terminal):
    cd frontend
    npm install
    npm run dev                           (http://localhost:5173)
  Local API (offline mode uses the saved forecast snapshot):
    cd backend && source .venv/bin/activate
    SUNSLOT_OFFLINE=1 uvicorn app.main:app --port 8000
    then open http://localhost:8000/health and http://localhost:8000/docs

SETUP ON WINDOWS (PowerShell)
  Install first: Git, Python 3.12 (python.org, tick "Add to PATH"), Node.js 20+.
  For AWS deployment also: AWS CLI, AWS SAM CLI, Docker Desktop.
    git clone <repo-url>
    cd sunslot
  Backend:
    cd backend
    py -3.12 -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -r requirements-lambda.txt pytest httpx uvicorn
    python -m pytest -q                 (expect 67 passed)
    python -m shadow.demo
    python -m scheduler.demo --date 2026-12-19 --time 8
    If activation is blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
  Frontend:
    cd frontend
    npm install
    npm run dev
  Local API:
    cd backend
    .venv\Scripts\Activate.ps1
    $env:SUNSLOT_OFFLINE = "1"
    uvicorn app.main:app --port 8000

  Note: requirements.txt is a full local freeze (and does not include uvicorn
  or boto3); requirements-lambda.txt is the minimal runtime list. Install
  uvicorn separately for local serving, and boto3 only if using DynamoDB
  locally.


IMPORTANT: DATA IS HAND-CURATED, DO NOT REGENERATE CASUALLY
  - Building data is already committed. You do NOT need to run the fetch script.
  - Fix a building height: click it on the map (popup shows id), add
    "id": height to data/height-overrides.json, then from the repo root run
        node scripts/apply-heights.mjs
    (this updates both data/ and frontend/public/data/ copies).
  - After changing heights, regenerate shadows and commit:
        cd backend ; python -m shadow.export_shadows
  - make_spots / make_households / fetch-buildings refuse to overwrite existing
    files unless --force / FORCE=1 is passed. Don't, unless you mean it.
  - The demo uses 200 households (data/households.json). With only 90 there is
    no contention and the optimiser looks no better than greedy.
  - The forecast snapshot covers 2026-12-17 00:00 to 2026-12-19 23:00 IST.
    Offline mode returns 400 for dates outside that range (including
    2026-12-20, which the UI date picker still offers; live forecast covers it).


KEY NUMBERS (200 households, 12 rooftops, 19 Dec forecast, 8 s solver limit)
  CP-SAT serves all 200; greedy leaves 4 and FCFS leaves 6 unserved.
  Worst slot quality 0.82 (CP-SAT) vs 0.44 (greedy) vs 0.47 (FCFS).
  Cancel 8 bookings: 3 households move with the move penalty, 177 without it.
  Numbers depend on the solve time limit and the day's forecast; re-run
  "python -m scheduler.demo --date 2026-12-19 --time 8" before quoting them.


STATUS & KNOWN ISSUES (keep this section updated)
  done:     3D map with ground shadows + rooftop dots, shadow engine, forecast
            scoring, scheduler + baselines, cancellation re-solve, FastAPI,
            plan versioning (DynamoDB/memory), Dockerfile + SAM template,
            redesigned UI (TimeBar play, Sky card, scheduler bars, map key),
            favicon/app icons/social preview/metadata, README + instructions.
  not yet:  authentication/Cognito, AWS deployment, AWS Amplify hosting,
            plan history UI, CI. See ../instructions.md for the full backlog
            and known failure modes.


DEPLOY TO AWS (needs your credentials; do not commit them)
  aws sts get-caller-identity
  cd infra
  sam validate --lint
  sam build
  sam deploy --guided        (stack name: sunslot, region: ap-south-1,
                              allow SAM to create the ECR repo)
  curl <ApiUrl>/health
  First request is slow (cold start). Keep it warm before the demo.
  Delete the stack after judging to avoid charges: sam delete
  Build the frontend with VITE_API_URL=<ApiUrl> before hosting it.


DEMO SCRIPT (2 minutes)
  1. Map: drag the time slider or press Play; shadows sweep across the lanes.
  2. Pick a rooftop: shaded in the morning, great at noon (forecast-aware).
  3. Run the scheduler: FCFS vs greedy vs CP-SAT, nobody left unserved.
  4. Cancel bookings: re-solve moves only a handful of households, diff shown.
  5. Architecture slide: Lambda container, API Gateway, DynamoDB, Open-Meteo.
