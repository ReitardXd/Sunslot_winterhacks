# SunSlot — Contributor & AI-Agent Instructions

This file is for anyone (human or coding agent such as ChatGPT Codex) who clones
the repository to run it, find bugs, and improve it. Read this before changing
code. The project is a hackathon demo (WeMakeDevs x AWS WinterHacks 2026) and
the committed data is hand-curated — treat data files with care.

- Repo: `https://github.com/ReitardXd/Sunslot_winterhacks.git` (branch `main`)
- Architecture explanation: `assets/readme.txt`
- Project overview: `README.md`

---

## 1. Clone and set up

### Prerequisites

| Tool | Version used / recommended | Needed for |
|---|---|---|
| Python | **3.12 recommended** (Docker/Lambda use 3.12; local venv was frozen on 3.14) | backend, tests, scripts |
| Node.js | 20+ (developed on Node 26) | frontend, data scripts |
| Git | any recent | cloning |
| Docker + AWS SAM CLI | optional | only if deploying to AWS |

No AWS account or credentials are needed to run tests or the local demo.

### Linux / macOS

```bash
git clone https://github.com/ReitardXd/Sunslot_winterhacks.git
cd Sunslot_winterhacks

# Backend
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-lambda.txt pytest httpx uvicorn
# If those unpinned installs fail, use the full freeze instead:
#   pip install -r requirements.txt && pip install uvicorn
python -m pytest -q

# Frontend (new terminal, from repo root)
cd frontend
npm install
npm run dev            # http://localhost:5173
```

### Windows (PowerShell)

```powershell
git clone https://github.com/ReitardXd/Sunslot_winterhacks.git
cd Sunslot_winterhacks
cd backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-lambda.txt pytest httpx uvicorn
python -m pytest -q

# If activation is blocked:
# Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

cd ..\frontend
npm install
npm run dev
```

### Run the backend locally

```bash
cd backend
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
export SUNSLOT_OFFLINE=1             # Windows: $env:SUNSLOT_OFFLINE = "1"
uvicorn app.main:app --port 8000
# open http://localhost:8000/health and http://localhost:8000/docs
```

Smoke test (from another terminal):

```bash
curl -s localhost:8000/health
curl -s -X POST localhost:8000/api/schedule \
  -H 'content-type: application/json' \
  -d '{"date":"2026-12-19","time_limit":3}'
curl -s "localhost:8000/api/plans?date=2026-12-19"
```

Without `SUNSLOT_OFFLINE=1` the API tries Open-Meteo first (8 s timeout) and
falls back to `data/forecast-snapshot.json` if the network fails.

The frontend defaults to `http://localhost:8000`. To point it elsewhere, copy
`frontend/.env.example` to `frontend/.env` and set `VITE_API_URL`.

---

## 2. Verify the baseline before changing anything

Run all of these from the repo root:

```bash
# Backend (activate backend/.venv first)
cd backend && python -m pytest -q          # expect: 41 passed (~20 s)

# Frontend
cd frontend
npx tsc -b                                 # expect exit 0 (npm notice lines are harmless)
npm run lint                               # expect exit 0, 0 warnings
npm run build                              # expect exit 0 (large-chunk warning is informational)
```

Known-good baseline as of the last verified run:

- `pytest -q` → **41 passed** (the old `assets/readme.txt` said ~37; it is 41
  now: `test_api.py` 5, `test_api_store.py` 3, `test_availability.py` 6,
  `test_forecast.py` 2, `test_geometry.py` 11, `test_scheduler.py` 8,
  `test_store.py` 1, `test_sun.py` 5).
- `npx tsc -b` → exit 0.
- `npm run lint` → exit 0, no warnings.
- `npm run build` → exit 0; `dist/` contains `favicon.svg`,
  `site.webmanifest`, `og-image.png`, `apple-touch-icon.png`, `icon-192.png`,
  `icon-512.png` and `data/`.
- `uvicorn` smoke test: `/health` reports `"store":"memory"` (without
  `SUNSLOT_TABLE`); `/api/schedule` returns version 1 with stats;
  `/api/plans` lists the version.

Do not "fix" tests or expected values just to make them pass. If a test fails,
diagnose it and report what changed and why.

---

## 3. Suggested Codex workflow and starter prompt

Paste this into Codex after cloning (edit the goal at the bottom):

```text
You are working on SunSlot, a hackathon demo in this repo.
Read README.md, assets/readme.txt and instructions.md fully before editing.

Ground rules:
- Do not regenerate or overwrite data/buildings.geojson, data/spots.json,
  data/households.json or data/forecast-snapshot.json casually. The committed
  data is hand-curated. Never run scripts/fetch-buildings.mjs, make_spots.py or
  make_households.py without explicit permission (they need --force anyway).
- Keep frontend/public/data/buildings.geojson in sync with
  data/buildings.geojson (use scripts/apply-heights.mjs, never hand-edit one).
  If heights change, regenerate shadows with
  `cd backend && python -m shadow.export_shadows`.
- Do not run any AWS commands (sam deploy / aws ...) unless explicitly asked.
- Do not commit secrets or credentials.
- Preserve the existing API response shapes consumed by frontend/src/api.ts
  unless you update both sides together.
- After changes run:
  cd backend && python -m pytest -q
  cd frontend && npx tsc -b && npm run lint && npm run build
- Report exact command output, files changed, and any failures with diagnosis.

Your task: <describe bug or improvement here>. First reproduce/inspect,
then propose a minimal fix, then implement and verify.
```

---

## 4. Architecture cheat-sheet (where things live)

| Area | Files | Notes |
|---|---|---|
| Solar position | `backend/shadow/sun.py` | NOAA formulas, fixed IST (India has no DST), 15-min steps, sun below 3° ignored |
| Building geometry / shadows | `backend/shadow/geometry.py` | Shapely local metric frame, origin 12.9730 N / 80.2440 E; `is_sunlit` ray test ignores host building; `shadow_polygon` sweep |
| Scoring / windows | `backend/shadow/availability.py` | `PEAK_WM2 = 700`, `RAIN_MM = 0.2`; humidity/wind/rain-probability factors |
| Forecast | `backend/common/forecast.py` | Open-Meteo hourly via `urllib`; **labels are END of the hour**; `label_for` maps 15-min steps |
| CP-SAT scheduler | `backend/scheduler/model.py` | `DUR = 2`, `SCALE = 1000`; objective weights in `Weights`: `serve=1500`, `fair=3`, `move=400`, `priority=0.5`; warm-start hint from prev or greedy |
| API | `backend/app/main.py` | FastAPI + `Mangum(app, lifespan="off")`; 30-min forecast cache; `_rep` day-report cache; `save_plan` swallows store errors |
| Plan store | `backend/app/store.py` | `MemoryStore` / `DynamoStore` chosen by `SUNSLOT_TABLE`; DynamoDB `pk=PLAN#<date>`, `sk=v000001`; conditional put retries |
| Lambda image | `backend/Dockerfile` | Build context is repo root; Python 3.12; copies backend modules + selected `data/` files; CMD `app.main.handler` |
| Infra | `infra/template.yaml` | DynamoDB table, Lambda 3008 MB / 29 s, HTTP API catch-all, `SUNSLOT_TABLE` env + `DynamoDBCrudPolicy` |
| Frontend state | `frontend/src/App.tsx` | time slider/playback, date-tagged fetch results, schedule/reschedule calls, map key & colour mode toggle |
| Map | `frontend/src/SunMap.tsx` | MapLibre 3D extrusions, shadow fill layer, rooftop halo/dot layers, basemap fetch with 4 s timeout + offline plain style |
| Panels | `frontend/src/Panel.tsx`, `TimeBar.tsx` | Sky forecast chart, rooftop scores/windows, scheduler comparison bars, cancellation diff, bottom time bar |
| API client | `frontend/src/api.ts` | typed responses; `VITE_API_URL` default `http://localhost:8000` |
| Data pipeline | `scripts/*.mjs`, `backend/shadow/export_shadows.py` | buildings fetch/estimate/overrides; shadows export writes only `frontend/public/data/shadows.json` |
| Static assets | `frontend/public/` | `favicon.svg`, `og-image.svg`/`.png`, icons, `site.webmanifest`, `data/` |
| Demo data | `data/` | 363 buildings (362 estimated + 1 manual), 12 spots, 200 households, 72 h forecast snapshot (2026-12-17..19 IST) |

---

## 5. Known errors, gotchas and failure modes

These are real observations from developing and testing this repo. Fixing them
is fair game (see backlog below), but understand them first.

### 5.1 CP-SAT `UNKNOWN` under load (API tests can fail intermittently)

- **Symptom:** `test_api.py` / `test_api_store.py` fail, or an API call returns
  HTTP 500 `{"detail":"CP-SAT status UNKNOWN"}`. `python -m pytest -q` was
  observed to fail 2 tests under CPU load even though all logic is correct.
- **Cause:** tests post `"time_limit": 2`. With 200 households and ~132 usable
  slots, CP-SAT can fail to find any feasible solution within 2 s on a busy
  machine (warm-start hint still takes time to validate). Longer limits (4–8 s)
  reliably return `FEASIBLE`. `solve()` raises `RuntimeError("CP-SAT status
  UNKNOWN")` for anything other than `OPTIMAL`/`FEASIBLE`.
- **Workarounds:** run tests on an idle machine / close other heavy jobs; the
  suite currently passes in ~20 s. **A proper fix is a backlog item** (raise
  test time limit, or fall back to the greedy/previous plan on `UNKNOWN`, or
  return a clear 503 rather than 500).
- **Do not** just delete the failing assertions. If you change time limits or
  solver fallback, explain the change.

### 5.2 Forecast date coverage

- Committed `data/forecast-snapshot.json` covers **2026-12-17 00:00 through
  2026-12-19 23:00 IST only**.
- In offline mode any other date returns HTTP 400 (`date not covered by
  forecast`). The frontend date picker still offers `2026-12-20`, so selecting
  it offline shows a red error card. With live network, `get_forecast()` fetches
  5 days and 2026-12-20 works.
- Tests avoid this by using `2026-12-19` (and the "no plan" 400 test uses
  `2026-12-20`, which still returns 400 as expected).
- To test another day offline, save a fresh snapshot (for example
  `python -m shadow.recommend --save data/forecast-snapshot.json`) or fix the
  UI date list.

### 5.3 Local server dependencies are not in the requirement files

- `requirements-lambda.txt` contains only `fastapi`, `mangum`, `shapely`,
  `ortools` (all unpinned).
- `requirements.txt` is a **full freeze** from a local Python 3.14 environment;
  it has `pytest`/`httpx` but **no `uvicorn` and no `boto3`**.
- `uvicorn` is required to run `uvicorn app.main:app` locally. Install it
  separately.
- `boto3` is imported lazily in `app/store.py` only when `SUNSLOT_TABLE` is set.
  The Lambda Python base image normally provides it; a local venv does not.
  Install `boto3` locally if testing the DynamoDB path (or leave
  `SUNSLOT_TABLE` unset to use `MemoryStore`).
- If `DynamoStore` initialisation fails, `make_store()` prints a warning and
  silently falls back to memory — `/health` will show `"store":"memory"`. Check
  the log if you expect DynamoDB.

### 5.4 Tracked Python bytecode / no root `.gitignore`

- `git ls-files` includes **25 `__pycache__/*.pyc` files** and
  `backend/app/__pycache__/...` was even updated in feature commits. There is
  no repository-root `.gitignore` (only `frontend/.gitignore`).
- This bloats diffs, can ship stale bytecode compiled for another Python
  version, and makes working trees dirty.
- Intended fix (see backlog): add a root `.gitignore` covering `__pycache__/`,
  `*.pyc`, `.venv/`, `.pytest_cache/`, `.env`, `node_modules/`, `dist/`, and
  untrack the pyc files with `git rm -r --cached '**/__pycache__'`.

### 5.5 Data file duplication and shadow regeneration

- `data/buildings.geojson` (backend) and `frontend/public/data/buildings.geojson`
  (map) must be byte-identical. `scripts/apply-heights.mjs` and
  `scripts/estimate-heights.mjs` write both. Also note the height-override
  script rewrites the whole source file (minified JSON), so expect a one-line
  diff.
- `frontend/public/data/shadows.json` is precomputed for **2026-12-18** only
  (43 steps, 06:45–17:15 IST, ~1.8 MB) and is keyed by minutes since midnight.
  The map reuses it for every date; sun angle differences between nearby days
  are ignored. After any height/geometry change you must re-run
  `cd backend && python -m shadow.export_shadows` and commit the result.
- Generator scripts (`make_spots.py`, `make_households.py`, `fetch-buildings.mjs`)
  refuse to overwrite existing data unless forced. Do not force them during
  normal work.
- `frontend/public/icons.svg` is a leftover unused template file;
  `frontend/README.md` is still the default Vite template readme.

### 5.6 Lambda time budget and cold starts

- `schedule` default `time_limit` is 15 s (max 20), plus up to 8 s for a live
  Open-Meteo fetch on a cold cache.
- `reschedule` runs two solves sequentially (default 8 s + `min(time_limit, 5)`
  s) after the forecast lookup.
- SAM sets Lambda timeout to 29 s (HTTP API integration limit is 30 s). A cold
  start + slow forecast + default solves can approach that limit. Keep the
  Lambda warm before judging and consider reusing the forecast cache.
- The Docker image does not copy `data/height-overrides.json` (not needed at
  runtime) or shadows (frontend-only).

### 5.7 Frontend deployment config

- `api.ts` reads `VITE_API_URL` at **build time** and defaults to
  `http://localhost:8000`. A deployed build without `VITE_API_URL` will try to
  call the visitor's localhost.
- CORS is wide open (`allow_origins=["*"]`). Fine for a demo; tighten for any
  real deployment.
- `npm run build` emits a >500 kB chunk warning (MapLibre bundle ~1.3 MB JS);
  not an error. A Vite/Rolldown note about dynamic import appears in output.
- `npm run lint` runs `oxlint`; there is no Prettier/ESLint configured. Keep
  style consistent with surrounding files.

### 5.8 Venv note

- Locally there were two ignored venvs (`.venv/` at root and `backend/.venv/`).
  Pick one — the instructions assume `backend/.venv`. Root `.venv/.gitignore`
  contains `*`, so it is ignored even without a root `.gitignore`.

---

## 6. Improvement backlog (prioritised)

Use these as candidate tasks. Verify each before starting; some may already be
fixed by the time you clone.

### High priority (correctness / developer experience)

1. **Make solver failures graceful and deterministic.**
   - Raise `time_limit` used by tests (`2` → `4`–`6`) or make it configurable
     via an env var, and re-baseline test runtime.
   - In `run_solve`, handle `UNKNOWN` by falling back to a known feasible plan
     (greedy baseline or previous plan) with a flag in the response, or return
     a clear 503 instead of 500.
   - Consider setting `solver.parameters.num_workers = 1` in tests for
     reproducibility while keeping 4+ in production.
2. **Add a root `.gitignore` and untrack generated files** (`__pycache__`,
   `*.pyc`, `.pytest_cache/`, `.venv/`, `node_modules/`, `dist/`, `.env`).
3. **Pin `requirements-lambda.txt`** to tested versions (matching the frozen
   environment used for deployment) and decide whether to add `boto3`
   explicitly. Document which Python version the pins target.
4. **Fix offline date coverage mismatch**: the UI lists `2026-12-20` but the
   snapshot ends `2026-12-19`. Either limit the offline date list, add another
   snapshot, or derive dates from `/api/forecast`/`/api/availability` coverage.
5. **CI (GitHub Actions)**: run backend `pytest -q` and frontend
   `npx tsc -b`, `npm run lint`, `npm run build` on push/PR. Include a step that
   verifies `data/buildings.geojson` equals
   `frontend/public/data/buildings.geojson` and that PNG/map assets exist.
6. **Reproducible data sync**: add one documented command/script that runs
   height overrides + shadow export + copies buildings to `frontend/public/data`
   so the two halves cannot drift. Consider generating shadows for the demo
   date(s) automatically.

### Medium priority (features / UX / deployment)

7. **Deploy and document**: deploy SAM stack to AWS in `ap-south-1`, host the
   built frontend (Amplify/S3/CloudFront) with `VITE_API_URL`, verify CORS from
   the hosted origin, add screenshots/URLs to README. Never commit credentials.
   Remember `sam delete` to avoid charges.
8. **Plan history UI**: `/api/plans` exposes versions, but the frontend only
   shows the current version number. Add a history list and/or an endpoint to
   fetch a specific version's assignments (DynamoDB items already store
   `assignments`; `history()` omits them).
9. **Tighten security/ops**: restrict CORS to known origins, add minimal auth
   or a demo token, add rate limiting / request validation for custom
   households, enable DynamoDB point-in-time recovery/encryption or TTL for old
   plan versions, add structured logging and basic metrics.
10. **Forecast robustness**: add error surfacing when live forecast fails (the
    API silently falls back to snapshot — `/api/availability` reports `source`,
    and the UI badge shows it, which is good); consider using hourly forecast
    timestamps rather than `days=5` hardcoded; cache with a lock to avoid
    duplicate fetches under concurrency.
11. **Accessibility & responsiveness**: Panel is a fixed 380 px left overlay
    and the map key is hidden below `md`; test narrow/mobile screens, add focus
    styles, keyboard support and ARIA labels where missing; consider a
    collapsible panel.
12. **Performance**: split MapLibre/React bundle (build warns about 1.3 MB
    chunk); compress or lazy-load `shadows.json` (1.8 MB); consider quantising
    shadow coordinates further.
13. **Testing gaps**: add tests for `DynamoStore` using a moto/local DynamoDB
    (not currently a dependency — add only with justification), for
    `/api/reschedule` validation (`prev` payload shape, bad `time_limit`),
    for forecast label/timezone edge cases, and a frontend test/lint rule setup
    if desired.

### Low priority (cleanup)

14. Remove or replace leftover template files (`frontend/README.md`,
    `frontend/public/icons.svg`) if unused; add a project root `LICENSE` if the
    team wants one.
15. Consolidate documentation (`README.md`, `assets/readme.txt`,
    `instructions.md`) or clearly cross-link them; keep key numbers updated
    after solver/forecast changes. Add an `AGENTS.md`/`CLAUDE.md` if your agent
    tooling expects it (can summarise section 3 of this file).
16. Formatting: consider adding Prettier for TS/CSS/MD and Ruff/Black for Python
    (currently no formatter config); only add dev dependencies deliberately.
17. Consider supporting heights/coordinates outside the Chennai demo origin
    (fixed `ORIGIN_LAT`/`ORIGIN_LON`, fixed IST timezone, fixed spot capacity
    heuristic) as a documented limitation rather than silently generalising.
18. `backend/requirements.txt` contains unused packages (e.g. `pandas`,
    `requests`, `opentelemetry-api`) — prune once the deployment dependency set
    is pinned. `requirements-lambda.txt` intentionally minimal; verify nothing
    is missing in Lambda (especially `boto3`).

---

## 7. Data safety and do-not-do list

- **Do not** run `scripts/fetch-buildings.mjs`, `python -m shadow.make_spots`,
  or `python -m scheduler.make_households` against the committed data unless
  the task explicitly asks you to regenerate it.
- **Do not** hand-edit only one copy of `buildings.geojson`.
- **Do not** run `sam deploy`, `aws ...`, or other cloud commands unless you
  have credentials and the task explicitly requests deployment. Never commit
  credentials or `.env` files.
- **Do not** weaken tests to make them pass. If a test is flaky due to the
  solved time limit, explain and fix the underlying cause.
- **Do not** claim the map renders in a browser if you cannot open one; report
  what build/lint/type checks passed instead. If you can run a browser, expect
  a network request to Carto's basemap style; without network the app falls
  back to a plain background but buildings/shadows/spots still draw from
  `public/data/`.

---

## 8. Useful commands reference

```bash
# Backend demos
cd backend && source .venv/bin/activate
python -m pytest -q
python -m shadow.demo --date 2026-12-18 --n 8
python -m shadow.recommend --date 2026-12-18 --len 3
python -m scheduler.demo --date 2026-12-19 --time 8

# Regenerate artifacts (only when intended)
node scripts/apply-heights.mjs
cd backend && python -m shadow.export_shadows

# Frontend
cd frontend
npm run dev
npx tsc -b
npm run lint
npm run build
npm run preview

# SAM (requires Docker + SAM CLI + AWS creds; not needed locally)
cd infra
sam validate --lint
sam build
sam deploy --guided
sam delete
```
