SUNSLOT
=======
Where will your clothes actually dry? Shadow-aware sunlight map + CP-SAT rooftop
drying-slot scheduler for dense Indian neighbourhoods (demo area: Perungudi /
Palavakkam, Chennai). WeMakeDevs x AWS WinterHacks 2026.

THIS FOLDER (assets/)
  architecture.png    proposed AWS architecture diagram
  Early_project.png   early screenshot (3D buildings only)
  readme.txt          this file: what the project is and how to run it


WHAT IT DOES
  1. Shadow engine: real sun position (NOAA formulas) + building footprints and
     heights -> which rooftops are in direct sun at each 15-minute step.
  2. Weather: live Open-Meteo hourly forecast (direct + diffuse radiation, rain,
     humidity, wind). Shadows only block the direct beam, so on cloudy hours
     shade barely matters and rain vetoes the hour.
  3. Drying windows: best 3-hour window per rooftop.
  4. Scheduler: OR-Tools CP-SAT assigns households to (rooftop, 2-hour slot):
     maximise sunlight, nobody starved, fairness, and a penalty for moving
     existing bookings. Compared against first-come-first-served and greedy.
  5. Cancellation re-solve: stable plan + diff of who moved.
  6. API: FastAPI on AWS Lambda (container image) behind an HTTP API, via SAM.

STATUS (17 Dec 2026, update as you go)
  done:     3D map with ground shadows driven by the time slider, shadow engine,
            forecast scoring, scheduler + baselines, API + Dockerfile + SAM template
  not yet:  spots / slot plan drawn on the map, DynamoDB bookings, Cognito,
            AWS deployment, Amplify hosting
  Heights: only a few buildings are hand-verified (teal on the map). The rest
  are ESTIMATED from footprint area (sand colour). Say so in the demo.


REPO LAYOUT
  frontend/   React + TypeScript + Vite + Tailwind + MapLibre GL
  backend/    Python: shadow/ (sun, geometry, availability), scheduler/, common/
              (forecast), app/ (FastAPI), tests/
  data/       buildings.geojson (hand-curated, committed), spots.json,
              households.json, height-overrides.json, forecast-snapshot.json
  scripts/    fetch-buildings.mjs, apply-heights.mjs, estimate-heights.mjs
  infra/      template.yaml (AWS SAM)


SETUP ON WINDOWS (PowerShell)
Install first: Git, Python 3.12 (python.org, tick "Add to PATH"), Node.js 20+.
For AWS deployment also: AWS CLI, AWS SAM CLI, Docker Desktop.

  git clone <repo-url>
  cd sunslot

Backend:
  cd backend
  py -3.12 -m venv .venv
  .venv\Scripts\Activate.ps1
  pip install -r requirements-lambda.txt pytest httpx uvicorn requests
  python -m pytest -q                 (expect ~37 passed)
  python -m shadow.demo
  python -m scheduler.demo --time 8

  If activation is blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

Frontend (second terminal):
  cd frontend
  npm install
  npm run dev                         (open http://localhost:5173)

Local API (offline mode uses the saved forecast snapshot):
  cd backend
  .venv\Scripts\Activate.ps1
  $env:SUNSLOT_OFFLINE = "1"
  uvicorn app.main:app --port 8000
  then open http://localhost:8000/health and http://localhost:8000/docs

Linux / macOS: same commands, but "source .venv/bin/activate" and
"export SUNSLOT_OFFLINE=1".


IMPORTANT: DATA IS HAND-CURATED, DO NOT REGENERATE CASUALLY
  - Building data is already committed. You do NOT need to run the fetch script.
  - Fix a building height: click it on the map (popup shows id), add
    "id": height to data/height-overrides.json, then from the repo root run
        node scripts/apply-heights.mjs
  - After changing heights, regenerate shadows and commit:
        cd backend ; python -m shadow.export_shadows
  - make_spots / make_households / fetch-buildings refuse to overwrite existing
    files unless --force / FORCE=1 is passed. Don't, unless you mean it.
  - The demo uses 200 households (data/households.json). With only 90 there is
    no contention and the optimiser looks no better than greedy.


KEY NUMBERS (200 households, 12 rooftops, 19 Dec forecast, 8 s solver limit)
  CP-SAT serves all 200; greedy leaves 4 and FCFS leaves 6 unserved.
  Worst slot quality 0.82 (CP-SAT) vs 0.44 (greedy) vs 0.47 (FCFS).
  Cancel 8 bookings: 3 households move with the move penalty, 177 without it.
  Numbers depend on the solve time limit and the day's forecast; re-run
  "python -m scheduler.demo --time 8" before quoting them.


DEPLOY TO AWS (needs your credentials; do not commit them)
  aws sts get-caller-identity
  cd infra
  sam build
  sam deploy --guided        (stack name: sunslot, region: ap-south-1,
                              allow SAM to create the ECR repo)
  curl <ApiUrl>/health
  First request is slow (cold start). Keep it warm before the demo.
  Delete the stack after judging to avoid charges: sam delete


DEMO SCRIPT (2 minutes)
  1. Map: drag the time slider, shadows sweep across the lanes.
  2. Pick a rooftop: shaded in the morning, great at noon (forecast-aware).
  3. Run the scheduler: FCFS vs CP-SAT, nobody left unserved.
  4. Cancel bookings: re-solve moves only a handful of households, diff shown.
  5. Architecture slide: Lambda container, API Gateway, DynamoDB, Open-Meteo.
