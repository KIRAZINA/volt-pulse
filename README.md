# volt-pulse

Universal inverter monitoring platform. This repository is at **Step 5**: the backend foundation, provider abstraction with a deterministic mock inverter **and a production SmartESS (DessMonitor / Eybond `api.valueclouds.com`) provider**, async SQLAlchemy 2.0 models and migrations, a pure-Python hybrid state-of-charge (SoC) engine, telemetry ingestion with background polling, REST API v1 endpoints for devices/profiles/telemetry/events, a signed SmartESS reconnaissance CLI, a dark responsive React + TypeScript dashboard in `frontend/` wired exclusively to `/api/v1`, and a Docker Compose stack that runs PostgreSQL, the FastAPI backend, and the Nginx-served dashboard with one command.

With `POLLING_ENABLED=true` (the Compose default), the backend polls active devices in the background — real inverter telemetry for devices registered with `provider="smartess"` and deterministic simulated readings for `provider="mock"`. SmartESS credentials are read from the backend environment (`.env`), never from the browser. See [Scope boundaries](#scope-boundaries) for intentional non-goals.

## Repository layout

```text
volt-pulse/
├── docker-compose.yml          # postgres + backend + frontend stack with healthchecks
├── .env.example                # Copy to .env and adjust values (ports, SmartESS credentials)
├── .gitignore
├── README.md
├── backend/
│   ├── Dockerfile              # Python 3.12-slim runtime, non-root user, migrations on startup
│   ├── docker-entrypoint.sh    # alembic upgrade head -> uvicorn app.main:app
│   ├── .dockerignore
│   ├── pyproject.toml          # Dependencies, pytest, and ruff configuration
│   ├── uv.lock                 # Locked backend dependency graph
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py              # Async Alembic environment targeting app.db.Base.metadata
│   │   ├── script.py.mako      # Revision template
│   │   └── versions/
│   │       └── 0001_initial_schema.py  # Initial tables, indexes, and constraints
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py             # App factory, lifespan, GET /health
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── config.py       # pydantic-settings configuration
│   │   │   ├── db.py           # Async engine, session factory, get_db
│   │   │   └── logging.py      # JSON structured logging
│   │   ├── db/
│   │   │   ├── __init__.py     # Exports Base and all ORM models
│   │   │   ├── base.py         # Declarative Base and naming conventions
│   │   │   └── models.py       # Device, BatteryProfile, TelemetrySample, DeviceEvent
│   │   ├── domain/
│   │   │   ├── __init__.py
│   │   │   ├── diagnostics.py # Derived multi-SoC confidence and battery health
│   │   │   ├── soc_engine.py   # Pure-Python hybrid SoC engine
│   │   │   └── telemetry.py    # Canonical Pydantic models and enums
│   │   ├── providers/
│   │   │   ├── __init__.py
│   │   │   ├── base.py         # BaseInverterProvider ABC and provider errors
│   │   │   ├── registry.py     # ProviderRegistry and default registry builder
│   │   │   ├── mock.py         # Deterministic charge/discharge simulator
│   │   │   └── smartess.py     # Signed SmartESS / DessMonitor cloud provider
│   │   ├── schemas/            # Pydantic v2 request/response models
│   │   │   ├── __init__.py
│   │   │   ├── devices.py
│   │   │   ├── diagnostics.py
│   │   │   ├── profiles.py
│   │   │   └── telemetry.py
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── telemetry.py    # TelemetryService: ingest, SoC, events, poll_device
│   │   │   └── poller.py       # BackgroundPoller: asyncio polling loop
│   │   └── api/
│   │       ├── __init__.py
│   │       └── v1/
│   │           ├── __init__.py # Router registration for /api/v1
│   │           ├── deps.py     # Shared dependencies and lookup helpers
│   │           ├── devices.py  # Device CRUD
│   │           ├── profiles.py # Battery profile overrides/resolution
│   │           ├── telemetry.py# Telemetry history/latest/poll/events
│   │           └── health.py   # GET /api/v1/health (PostgreSQL readiness)
│   ├── scripts/
│   │   └── smartess_probe.py   # Standalone signed read-only SmartESS probe CLI
│   └── tests/
│       ├── __init__.py
│       ├── conftest.py
│       ├── fakes.py            # In-memory AsyncSession fake for fast tests
│       ├── test_health.py
│       ├── test_mock_provider.py
│       ├── test_models.py
│       ├── test_soc_engine.py
│       ├── test_diagnostics.py
│       ├── test_telemetry_service.py
│       ├── test_poller.py
│       ├── test_api_v1.py
│       ├── test_smartess_provider.py  # Mocked-httpx SmartESS provider tests
│       └── test_smartess_probe.py
└── frontend/                   # Dark React 19 + TypeScript dashboard (Vite)
    ├── Dockerfile              # Multi-stage Node build -> Nginx runtime
    ├── nginx.conf              # Serves SPA, proxies /api to http://backend:8000
    ├── .dockerignore
    ├── package.json
    ├── package-lock.json
    ├── index.html
    ├── tsconfig.json
    ├── tsconfig.app.json       # Strict TypeScript config for src/
    ├── tsconfig.node.json
    ├── vite.config.ts          # Dev server on :5173, proxy /api -> 127.0.0.1:8000
    └── src/
        ├── main.tsx
        ├── App.tsx             # Dashboard state, data loading, auto-refresh, actions
        ├── index.css           # Dark responsive design system
        ├── api/
        │   ├── types.ts        # Request/response types mirroring Pydantic schemas
        │   └── client.ts       # Typed fetch wrapper + FastAPI detail error handling
        ├── lib/
        │   └── format.ts       # Number/date/runtime/severity/SoC formatting helpers
        └── components/
            ├── Header.tsx          # Brand, health badge, device switcher, actions
            ├── AddDeviceModal.tsx  # Register device (mock / smartess; mock is default)
            ├── EmptyStates.tsx     # Onboarding + no-telemetry/Run First Poll states
            ├── KpiGrid.tsx         # SoC hero, raw SoC delta, runtime, battery, grid/load
            ├── TelemetryCharts.tsx # Recharts SoC comparison + battery power charts
            ├── ProfileSummary.tsx  # Resolved battery profile panel
            ├── ProfileDrawer.tsx   # Override editor with validation + resolved defaults
            ├── EventsPanel.tsx     # Transition log with severity badges
            └── DiagnosticsPanel.tsx # Multi-method SoC confidence and battery health
```

## Prerequisites

- **Docker** with Docker Compose v2+ (verified with Compose v5.8.1)
- **uv** (recommended; it provisions Python 3.12 automatically). A standard `pip` fallback is shown below.
- **Node.js 20.19+ or 22.12+** for the Vite 8 frontend (verified on Node 24)

## Quick start

### Option A — one-command Docker Compose stack (continuous polling)

This starts PostgreSQL, the FastAPI backend (which runs Alembic migrations before `uvicorn`), and the Nginx-served dashboard:

```bash
cp .env.example .env
# PowerShell: Copy-Item .env.example .env
# Edit .env: set PROVIDER_SECRET_KEY and, for real inverters, SMARTESS_USERNAME / SMARTESS_PASSWORD
docker compose up -d --build
docker compose ps        # wait until postgres, backend, and frontend are "healthy"
```

- Dashboard: <http://localhost:5173> (or `${FRONTEND_PORT}`). Nginx serves the built SPA and proxies `/api/*` to `http://backend:8000` on the Compose network, so no CORS setup is needed.
- API: <http://127.0.0.1:8000> (or `${BACKEND_PORT}`), with docs at `/docs` outside production.
- The backend logs the Alembic upgrade, startup, and background poller events as JSON: `docker compose logs -f backend`.
- `POLLING_ENABLED` defaults to `true` in Compose (`${POLLING_ENABLED:-true}`), so every active device is polled every `POLL_INTERVAL_SECONDS` (default `30`). `mock` devices use the deterministic simulator; `smartess` devices call the real SmartESS cloud API using the credentials in the backend environment.
- Register a SmartESS inverter from the dashboard: **+ Add Device** -> Provider `smartess` -> enter the composed identifier (for example `pn=...|sn=...|dc=...|addr=1`) or a serial/PN/devcode when `SMARTESS_PN`, `SMARTESS_SN`, `SMARTESS_DEVCODE` are set in `.env`. Credentials are read from the backend `.env` (`SMARTESS_USERNAME`, `SMARTESS_PASSWORD`), never entered in the browser.
- If SmartESS credentials are missing or vendor requests fail, each affected device poll is logged as a structured warning while the poller keeps running and other devices (including mock ones) continue to be polled.
- Stop with `docker compose down`; add `-v` to also delete the `volt-pulse-postgres-data` volume.

`docker compose config` validates without a `.env` file because development defaults are defined in `docker-compose.yml`; values in the root `.env` override them. Compose publishes PostgreSQL on `127.0.0.1:${POSTGRES_PORT:-5432}`, the backend on `127.0.0.1:${BACKEND_PORT:-8000}`, and the frontend on `${FRONTEND_PORT:-5173}`. Inside the backend container, `DATABASE_URL` is overridden to reach the `postgres` service (`postgresql+asyncpg://...@postgres:5432/...`); the host-side `DATABASE_URL` in `.env` is used for local development. If you change `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, or `POSTGRES_PORT` in `.env`, keep the host-side `DATABASE_URL` in sync.

> **Security:** `.env` is gitignored. Never commit real SmartESS usernames, passwords, device identifiers, tokens, or secrets. The provider and probe redact credentials/tokens/signatures from errors, logs, and stored `raw_payload`.

### Option B — manual local development

#### 1. Configure the environment

```bash
cp .env.example .env
# PowerShell: Copy-Item .env.example .env
```

Replace `PROVIDER_SECRET_KEY` with a strong random value, for example the output of:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`PROVIDER_SECRET_KEY` is reserved for provider credential encryption and is not used by a feature yet. The application refuses to start with `APP_ENV=production` while the placeholder value is set.

#### 2. Start only PostgreSQL

```bash
docker compose up -d postgres
docker compose ps
```

PostgreSQL is published on `127.0.0.1:5432` by default and stores data in the named volume `volt-pulse-postgres-data`.

#### 3. Run the backend

```bash
cd backend
uv sync --extra dev
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```

Set `POLLING_ENABLED=true` (and SmartESS variables) in `.env` if you want the local backend to poll in the background too. The local default remains `false` so tests and development never poll unexpectedly.

`pip` fallback (Python 3.12, no `uv`):

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

#### 4. Run the frontend dashboard

With PostgreSQL and the backend running (steps 2 and 3), open a new terminal at the repository root:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The dashboard reads and writes only through `/api/v1`; Vite proxies `/api/*` to `http://127.0.0.1:8000` in development, so no CORS configuration is required. On a fresh database the page shows the onboarding state: choose **Add Mock Device** (or **+ Add Device** to register a `smartess` inverter), then **Run First Poll** to populate the KPI cards, charts, battery profile, and events log.

## Frontend dashboard

`frontend/` is a Vite + React 19 + TypeScript (strict) single-page dashboard styled as a dark engineering console. Every value shown comes from the backend REST API v1 — there are no hardcoded telemetry arrays or mock responses in the UI. Dependencies are intentionally light: `recharts` for charts and `lucide-react` for icons.

### What it includes

- **Header and device controls:** `Volt Pulse` brand, backend health badge (`GET /api/v1/health` -> `Backend ok` / `Backend error`), device switcher (selection persisted in `localStorage`), `+ Add Device` modal (provider select offers `mock` and `smartess`, defaulting to `mock`; selecting `smartess` shows a hint that credentials come from the backend `.env` and that the external ID uses the `pn=...|sn=...|dc=...|addr=...` format; optional model and serial number), `Poll Now` with a loading state, and `Delete` with inline confirmation. The last selected device is restored on reload, falling back to the first device.
- **States:** no devices -> onboarding card with a one-click **Add Mock Device** action (and the full Add Device dialog); device without telemetry (`404` from `/telemetry/latest`) -> clear empty state with a prominent **Run First Poll** button; connection/API failures -> retry cards and dismissible error banners.
- **KPI row:** calculated SoC hero with a color-coded progress bar (green / sky / amber / red) and `soc_method` badge (`OCV Init`, `Coulomb`, `Full Calibration`); raw inverter SoC with delta versus calculated SoC; estimated runtime formatted like `4h 15m` or `Charging / Idle`; battery voltage and current with a `+ Charging` / `- Discharging` chip and battery power; grid voltage, load watts, and inverter mode badge (`GRID`, `BATTERY`, `BYPASS`, `FAULT`, `UNKNOWN`).
- **Charts (Recharts):**
  - **SoC Comparison** — `calc_soc` vs `raw_soc` with a fixed `0–100%` Y axis.
  - **Battery Power Signals** — `battery_voltage` (left axis) and `battery_current` (right axis).
  - Both charts render visible dots for a single sample (with an explanatory note) and switch to lines as history grows.
  - A **time-range selector** (`1h` | `6h` | `24h` | `7d`, default `24h`) sits above the charts and re-fetches history from `GET /devices/{id}/telemetry?from_ts=...&limit=...` (`limit` 500 for `1h`/`6h`, 1000 for `24h`/`7d`).
  - An **Export CSV** button next to the selector downloads the active device's telemetry for the selected range from `GET /devices/{id}/telemetry/export`, with a loading state and inline error feedback.
- **Battery profile:** a resolved-profile panel on the dashboard plus an editable drawer. The drawer shows the backend `resolved` defaults alongside the saved overrides, edits `chemistry`, `nominal_voltage` (Auto / 12 / 24 / 48), `capacity_ah`, `full_charge_voltage`, `cutoff_voltage`, `charge_efficiency` (`0.5–1.0`), `tail_current_amps`, and `internal_resistance_ohms` (`> 0` and `<= 10` Ω, step `0.001`); validates client-side (and displays API `422` details), saves through `PUT /devices/{id}/profile`, and flags when `observed_voltage_source === "placeholder"` (no telemetry yet). The resolved panel also shows the effective internal resistance used for OCV compensation.
- **Events log:** newest-first transition feed (`grid_lost`, `grid_restored`, `soc_calibrated`, `low_battery`, plus unknown future types) with severity badge, timestamp, event type code, and message.
- **Auto-refresh:** an optional `Auto-refresh 15s` toggle, **off by default**. When enabled it refreshes health, telemetry, history, events, and profile immediately and then every 15 seconds without clearing existing data.
- **Responsive layout:** KPI cards, charts, panels, drawers, and the modal adapt from wide desktop grids down to a single 390 px mobile column with no horizontal overflow.

### Frontend API wiring

`src/api/client.ts` is a small typed `fetch` wrapper around `/api/v1` (see `src/api/types.ts` for the request/response types). It centralizes FastAPI error extraction: string `detail`, object `detail`, and `422` validation error arrays are converted into readable `ApiError` messages, and network failures produce an actionable "is the backend running?" message.

| Client function | Endpoint |
| --- | --- |
| `getHealth()` | `GET /api/v1/health` |
| `listDevices()`, `createDevice()`, `updateDevice()`, `deleteDevice()` | `GET/POST /api/v1/devices`, `PATCH/DELETE /api/v1/devices/{id}` |
| `getBatteryProfile()`, `updateBatteryProfile()` | `GET/PUT /api/v1/devices/{id}/profile` |
| `getLatestTelemetry()`, `getTelemetryHistory()` | `GET /api/v1/devices/{id}/telemetry/latest`, `GET /api/v1/devices/{id}/telemetry?from_ts=...&limit=...` |
| `downloadTelemetryCsv()` | `GET /api/v1/devices/{id}/telemetry/export?from_ts=...&limit=...` |
| `calibrateDeviceSoc()`, `recalculateDeviceTelemetry()` | `POST /api/v1/devices/{id}/soc/calibrate`, `POST /api/v1/devices/{id}/telemetry/recalculate` |
| `pollDevice()` | `POST /api/v1/devices/{id}/poll` |
| `getDeviceEvents()` | `GET /api/v1/devices/{id}/events?limit=50` |

### Running frontend checks

From `frontend/`:

```bash
npm run dev        # Vite dev server on http://localhost:5173 with /api proxy
npm run typecheck  # tsc -b (strict, zero errors expected)
npm run build      # tsc -b && vite build -> dist/
npm run preview    # serve the production build locally
```

The project has no ESLint script or config; type safety is enforced by `tsc -b` with `"strict": true`. The production build currently reports a Vite chunk-size advisory for the Recharts bundle; it is informational only and the build exits `0`.

### Local end-to-end flow

1. Start PostgreSQL (`docker compose up -d postgres`) and run `uv run alembic upgrade head` from `backend/`.
2. Start the API with `uv run uvicorn app.main:app --reload --port 8000` from `backend/`.
3. Start the UI with `npm run dev` from `frontend/` and open <http://localhost:5173>.
4. Click **Add Mock Device** -> **Run First Poll**; poll again to grow history; open **Battery Profile** to edit overrides; toggle **Auto-refresh 15s** if desired.
5. For real telemetry, configure `SMARTESS_USERNAME` / `SMARTESS_PASSWORD` in `.env`, register a device with provider `smartess` and its vendor identifiers (`pn=...|sn=...|dc=...|addr=1`, or rely on `SMARTESS_PN`/`SMARTESS_SN`/`SMARTESS_DEVCODE` defaults), then **Poll Now** or let the background poller fetch samples. The same flow works with the full Compose stack from Option A.

> The built-in mock provider creates a fresh provider instance per poll, so every manual poll returns the same deterministic charge phase unless you change providers. The charts, events log, and battery profile still update from whatever the backend stores.

## Free PaaS deployment (Render + Vercel + Neon/Supabase)

The local Docker Compose stack stays the default for development. To deploy for free, use a managed PostgreSQL database (Neon or Supabase), the Docker backend on Render, and the static frontend on Vercel.

### Backend on Render

The repository root contains `render.yaml`, which defines a free Docker web service with `rootDir: backend`, `healthCheckPath: /api/v1/health`, polling enabled, Telegram daily alerts enabled, and the Telegram bot commands enabled (`TELEGRAM_ALERT_LOCALE=uk` and `DISPLAY_TIMEZONE=Europe/Kyiv` by default). Secrets are marked `sync: false` and must be entered in the Render dashboard:

- `DATABASE_URL`: the Neon/Supabase connection string. `postgres://` and `postgresql://` are normalized to `postgresql+asyncpg://`. For hosted URLs, `sslmode` is translated to an asyncpg `ssl` connection argument and `channel_binding` is stripped safely; local Compose URLs on `postgres:5432` remain unchanged.
- `PROVIDER_SECRET_KEY` (must not be the placeholder in production), `CORS_ORIGINS`, `API_TOKEN`, and the SmartESS credentials/identifiers (`SMARTESS_USERNAME`, `SMARTESS_PASSWORD`, `SMARTESS_COMPANY_KEY`, `SMARTESS_BASE_URL`, `SMARTESS_AUTH_URL`, `SMARTESS_API_BASE_URL`, `SMARTESS_DEVCODE`, `SMARTESS_DEVADDR`, `SMARTESS_PN`, `SMARTESS_SN`).
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.

Set `CORS_ORIGINS` to the deployed frontend origin plus local development, for example `https://your-app.vercel.app,http://localhost:5173` (a JSON array is also accepted). Set a strong random `API_TOKEN` (for example `python -c "import secrets; print(secrets.token_urlsafe(32))"`); when configured, all `/api/v1/*` endpoints except `/api/v1/health` require `Authorization: Bearer <token>` or `X-API-Key: <token>`, while `/health` and `/api/v1/health` stay public for probes. Leave `API_TOKEN` blank to disable authentication (the local Docker default). The backend Docker entrypoint listens on Render's injected `$PORT` and defaults to `8000` locally, so Compose healthchecks and local ports are unchanged. `DATABASE_URL` migrations run automatically on container start.

> **Render free-tier keep-alive:** free Render web services spin down after a period without inbound HTTP traffic. When the service sleeps, the background poller and Telegram bot poller stop too. Use an external keep-alive monitor (for example a free uptime/cron service) to request `https://<your-render-service>.onrender.com/health` every 10–14 minutes so the service stays awake. The liveness endpoint (`GET` or `HEAD /health`) does not touch the database, so it is cheap to ping.

### Frontend on Vercel

Import the repository into Vercel with the project root set to `frontend`. `frontend/vercel.json` rewrites SPA routes to `/index.html`, and Vercel auto-detects the Vite build (`npm run build`, output `dist`). Set the project environment variable:

```text
VITE_API_BASE_URL=https://your-render-service.onrender.com
```

The frontend appends `/api/v1` when it is omitted (a value already ending in `/api/v1` also works). When `VITE_API_BASE_URL` is unset, the client and chart image URLs fall back to the relative `/api/v1` path used by local Vite and Nginx proxies. Never put the API token in a `VITE_*` variable or commit it: when the backend returns `401`, the dashboard shows an unlock modal for the token and stores it only in the browser's `localStorage`; the header's **Log out / Clear token** button removes it. If `API_TOKEN` is disabled on the backend, no prompt appears. Keep local secrets in `.env` only; never commit them.

## Health endpoints

| Endpoint | Purpose | Database access | Success response |
| --- | --- | --- | --- |
| `GET /health` | Liveness probe for the API process | None | `200 {"status":"ok","service":"volt-pulse","version":"0.1.0"}` |
| `GET /api/v1/health` | Readiness probe | Executes `SELECT 1` via `get_db` | `200 {"status":"ok","service":"volt-pulse","version":"0.1.0","database":"ok"}` |

When PostgreSQL is unreachable, `GET /api/v1/health` logs a structured warning and returns:

```json
{
  "status": "degraded",
  "service": "volt-pulse",
  "version": "0.1.0",
  "database": "unavailable"
}
```

with HTTP status `503`.

Interactive API docs are available at <http://127.0.0.1:8000/docs> outside `APP_ENV=production`.

### Live health check with Docker Postgres

The unit tests mock the `get_db` dependency, so `pytest` passes without Docker. With the full Compose stack (`docker compose up -d --build`), the backend healthcheck itself calls `GET /health` and the frontend proxies `GET /api/v1/health`, so `docker compose ps` showing `backend` and `frontend` as `healthy` already exercises this path. To exercise the database path against a locally run backend instead:

```bash
docker compose up -d postgres
docker compose ps   # wait for postgres STATUS "healthy"
cd backend
uv run uvicorn app.main:app --port 8000
```

In a second terminal:

```bash
curl http://127.0.0.1:8000/api/v1/health
# PowerShell: Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

With the default `.env`, the response is `200` and:

```json
{"status":"ok","service":"volt-pulse","version":"0.1.0","database":"ok"}
```

Stop the API, then stop PostgreSQL with `docker compose down` (add `-v` to delete the data volume).

## REST API v1

All endpoints below are prefixed with `/api/v1` and return JSON unless noted. Errors use FastAPI's standard `{"detail": ...}` body. Interactive OpenAPI docs are available at `/docs` outside production.

### Devices

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/devices` | List registered devices ordered by creation time |
| `POST` | `/devices` | Register a device (`201`); auto-creates a default battery profile with `chemistry="auto"` |
| `GET` | `/devices/{device_id}` | Fetch one device |
| `PATCH` | `/devices/{device_id}` | Update `name`, `model`, `serial_number`, and/or `is_active` |
| `DELETE` | `/devices/{device_id}` | Delete a device (`204`); profile, telemetry samples, and events cascade |

- Unknown `provider` on `POST /devices` returns `400` with the available provider names.
- Duplicate `(provider, external_device_id)` returns `409`; provider names are normalized to lowercase.
- Unknown or missing `device_id` returns `404` with `{"detail": "Device not found."}`.

Example registration:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/devices \
  -H "Content-Type: application/json" \
  -d '{"provider":"mock","external_device_id":"mock-inverter-001","name":"Test Inverter","model":"VP-1000","serial_number":"SN-001"}'
```

### Battery profiles

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/devices/{device_id}/profile` | Saved overrides plus resolved defaults |
| `PUT` | `/devices/{device_id}/profile` | Update one or more overrides |

`PUT` accepts a partial JSON object. Omitted fields keep their current value; explicit `null` clears an optional override. Validation rejects unknown fields and enforces:

- `chemistry`: `auto`, `lifepo4`, `agm`, `gel`, or `li_ion` (`null` is rejected; use `"auto"` to reset)
- `nominal_voltage`: `12`, `24`, `48`, or `null`
- `capacity_ah > 0`, `full_charge_voltage > 0`, `cutoff_voltage > 0`
- `full_charge_voltage > cutoff_voltage` when both are set
- `charge_efficiency` in `0.5..1.0`
- `tail_current_amps >= 0`
- `internal_resistance_ohms` in `0..10` Ω (optional; `null` clears the override and falls back to the chemistry/voltage/capacity default)

`GET` (and the response from `PUT`) returns the raw overrides alongside a `resolved` block. Resolution uses the latest telemetry sample's `battery_voltage` when one exists and reports `"observed_voltage_source": "latest_telemetry"`. **When no telemetry exists yet**, the response uses the explicit nominal-voltage override if present, otherwise a **placeholder of `12.0` V**, and clearly marks it with `"observed_voltage_source": "placeholder"`. That placeholder only affects the displayed resolved defaults until real telemetry arrives.

### Telemetry, polling, and events

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/devices/{device_id}/poll` | Call the device's provider now, ingest the snapshot, and return `{sample, runtime_hours, estimated_charge_minutes, events}` |
| `GET` | `/devices/{device_id}/telemetry/latest` | Latest sample plus `runtime_hours` and `estimated_charge_minutes` |
| `GET` | `/devices/{device_id}/telemetry` | Telemetry history, newest first; query `from_ts`, `to_ts` (optional ISO 8601 UTC with offset), `limit` (default `100`, max `1000`) |
| `GET` | `/devices/{device_id}/telemetry/export` | CSV export, oldest sample first; query `from_ts`, `to_ts`, `limit` (default `5000`, max `10000`) |
| `POST` | `/devices/{device_id}/soc/calibrate` | Anchor the latest sample at a manual SoC (`0..100`) and emit `soc_calibrated` |
| `POST` | `/devices/{device_id}/telemetry/recalculate` | Replay stored samples with the current profile, preserving `manual_calibration` anchors |
| `GET` | `/devices/{device_id}/diagnostics` | Derived multi-SoC confidence and battery-health metrics; query `days` (default `30`, range `1..365`) and `limit` (default `5000`, range `10..20000`) |
| `GET` | `/devices/{device_id}/telemetry/daily` | One local day of consumption and grid data plus summary; query `date` (default today), `tz` (default `Europe/Kyiv`) |
| `GET` | `/devices/{device_id}/charts/daily.png` | Server-rendered dark-theme PNG of the daily chart; query `date`, `tz`, `locale` (`en`/`uk`) |
| `POST` | `/devices/{device_id}/notifications/daily-charts` | Send the daily chart to Telegram as an inline photo (`sendPhoto`), with a text-only fallback if rendering fails |
| `GET` | `/devices/{device_id}/events` | Device events, newest first; query `limit` (default `50`, max `500`) |
| `POST` | `/notifications/test` | Send a test Telegram notification; `400` if unconfigured, `502` on provider failure |

- `GET /telemetry/latest` returns `404` when the device does not exist **or** when the device exists but has no telemetry samples yet (detail: `No telemetry samples found for device <id>.`). Call `POST /poll` first to create a sample.
- `from_ts` and `to_ts` must include a timezone offset (for example `2025-03-01T12:00:00Z`); naive timestamps return `422`.
- `GET /devices/{device_id}/diagnostics` is read-only and derives results from stored telemetry and the resolved battery profile; it does not add or modify database state. Confidence compares available Coulomb, watt-hour, IR-compensated OCV, and inverter SoC estimates: `high` requires at least two methods, spread `<=8%`, and calibration within 48 hours; `medium` applies for spread `<=15%` or calibration within seven days; `low` indicates spread `>15%`, no calibration in the selected window, or fewer than two samples. SoH is reported only when a continuous discharge covers at least 25 percentage points of SoC; otherwise it is `null` with `insufficient_discharge_data`. Cycle, resistance, and capacity estimates describe the combined bank and cannot diagnose individual cells without per-cell BMS data.
- `GET /telemetry/export` returns `text/csv; charset=utf-8` with `Content-Disposition: attachment; filename="volt-pulse-{external_id}-{range_tag}.csv"`. Rows are ordered ascending by timestamp for spreadsheet/chart import. Columns: `timestamp`, `is_online`, `mode`, `battery_voltage`, `battery_current`, `battery_power`, `raw_soc`, `calc_soc`, `soc_method`, `grid_voltage`, `grid_frequency`, `load_watts`, `load_percent`, `pv_voltage`, `pv_watts`, `temperature`. The `range_tag` is derived from the `from_ts`/`to_ts` span (`1h`, `6h`, `24h`, `7d`, `custom`, or `all` when `from_ts` is omitted). Returns `404` for an unknown device.
- `GET /telemetry/daily` aggregates one local calendar day (default today in `Europe/Kyiv`) into a `points` series plus `summary`. Each point carries `grid_voltage`, `grid_present` (`grid_voltage > 50` or `mode == "grid"`), `grid_state`, and consumption with an explicit `consumption_source`: `measured` when `load_watts` is present, `estimated_battery_power` (`abs(battery_current) * battery_voltage`) for battery-mode samples without `load_watts`, `load_percent` when only a percentage is available, or `none`. The summary reports uptime/outage minutes, outage count, grid-voltage min/avg/max (computed only while the grid is present, so outage `0 V` readings do not skew it), and peak/avg consumption. Segments longer than one hour apart are not integrated, so durations are approximate for sparse polling.
- `GET /charts/daily.png` renders the same report with Pillow (no browser or matplotlib) as a `1200×720` dark-theme PNG: consumption on top and grid voltage with shaded grid-on/grid-off bands below. Titles and labels are localized in `en` or `uk`.
- `POST /notifications/daily-charts` uploads the PNG to Telegram via `sendPhoto` (multipart) so it appears inline as an image, not a document, with a localized caption summarizing outages, grid voltage, and consumption. If rendering fails or Telegram refuses the image, it falls back to a text-only summary and reports `mode: "text_fallback"`.
- `POST /poll` returns `502` if the registered provider fails to authenticate or fetch telemetry; persistence errors propagate as server errors and the request transaction rolls back.
- Event types emitted by the ingestion service when compared with the previous sample:
  - `grid_lost` (`warning`): mode transitions from `grid`/`bypass` to `battery`
  - `grid_restored` (`info`): mode transitions from `battery` to `grid`/`bypass`; metadata includes the outage duration (from the preceding `grid_lost` event/timestamp) and current `calc_soc`
  - `soc_calibrated` (`info`): SoC method becomes `full_calibration` when it was not already
  - `low_battery`: fires once per configured `ALERT_SOC_THRESHOLDS` threshold (default `30,20`) with `ALERT_SOC_HYSTERESIS_PCT` (default `5.0`) recovery hysteresis. Each threshold re-arms only after SoC recovers to at least `threshold + hysteresis`; the lowest threshold is `critical`, while higher thresholds are `warning`. Existing `LOW_BATTERY_SOC_THRESHOLD` remains a backwards-compatible service-level default.
  - `telemetry_stale` (`warning`) / `telemetry_recovered` (`info`): emitted by the telemetry watchdog when no new sample arrives within `TELEMETRY_STALE_SECONDS` (default `900`), and once when samples resume. Stale alerts do not repeat while the device remains silent.
  - `high_discharge` (`warning`): optional alert when battery discharge current exceeds `ALERT_HIGH_DISCHARGE_AMPS` for at least `ALERT_HIGH_DISCHARGE_SECONDS`. Disabled by default (`0`); after firing it re-arms only once discharge drops below the threshold with a 5 A hysteresis.

### Telemetry ingestion service

`TelemetryService` in `app/services/telemetry.py` exposes:

- `ingest_snapshot(session, device, snapshot)`: loads the latest previous sample, converts the ORM profile to the domain model (defaults to `BatteryProfile()` when absent), calls `SoCEngine.update(..., max_gap_seconds=...)`, resolves the profile, computes `runtime_hours`, persists a `TelemetrySample` with `calc_soc`/`soc_method`/`raw_payload`, and emits transition `DeviceEvent` rows. It flushes but leaves `commit`/`rollback` to the caller.
- `poll_device(session, device, registry, provider_credentials=None)`: resolves the provider, calls `authenticate()` then `fetch_latest()`, and delegates to `ingest_snapshot()`. Explicit `provider_credentials` win; otherwise `"smartess"` devices receive the SmartESS credentials captured from `Settings` by `TelemetryService.from_settings()`. If `fetch_latest()` raises `ProviderAuthenticationError` (for example a cached session expired or was revoked), it re-authenticates once and retries before reporting failure. Provider lookup/authentication/fetch errors are caught and returned in the `PollResult.error` field so callers such as the background poller keep running; database persistence errors still raise.

### Optional background poller

Set `POLLING_ENABLED=true` to start `BackgroundPoller` from the FastAPI lifespan. It runs as a single `asyncio.Task` that polls every `is_active=True` device every `POLL_INTERVAL_SECONDS` (default `30`, minimum `5`), using each device's registered provider and a separate database session per device. For `"smartess"` devices it forwards the backend's SmartESS credentials; repeated polls that return the same `last_data.gts` marker with unchanged normalized telemetry are treated as successful live polls without inserting duplicate samples or advancing SoC integration, while a changed value (such as energy-flow `load_watts`) or a missing/new `gts` still ingests normally. Provider or database errors are logged as structured warnings (per device) and do not stop the loop or skip remaining devices, so a missing vendor credential never blocks mock devices. After both successful and failed polls each device is checked by the telemetry watchdog (`TELEMETRY_STALE_SECONDS`), which emits at most one `telemetry_stale` event until samples resume and then a single `telemetry_recovered` event. Shutdown cancels and awaits the task cleanly before disposing the database engine. The local default is `false`; Docker Compose defaults it to `true` so a `docker compose up -d --build` stack continuously polls registered devices.

## SmartESS provider and reconnaissance probe

### SmartESS / DessMonitor provider (`app/providers/smartess.py`)

`SmartEssProvider` (registered as `"smartess"` in the default registry alongside `"mock"`) talks to the DessMonitor/Eybond public API at `SMARTESS_BASE_URL` (default `https://web.dessmonitor.com/public/`). Modern web-portal login sends a signed JSON `POST` to `SMARTESS_AUTH_URL` (default `https://api.valueclouds.com/ppr/web/dis/account/pub/authSource`) and reads optional energy-flow data from the modern microservice at `SMARTESS_API_BASE_URL` (default `https://api.valueclouds.com`, HMAC-SHA256 `sign` header); the trailing slash on the base URL is normalized when building requests. Every authenticated legacy device/telemetry request is a signed `GET` carrying `action`, `salt` (Unix milliseconds as a string), `sign`, and - after login - `token`:

| Step | Action | Extra query parameters | Signature |
| --- | --- | --- | --- |
| Authenticate | `authSource` | `usr`, `company-key` | `sha1(salt + sha1(password) + action)` |
| List devices | `webQueryDeviceEs` | `page=1`, `pagesize=100`, `i18n=en_US` | `sha1(salt + secret + token + action)` |
| Latest telemetry | `querySPDeviceLastData` | `devcode`, `pn`, `devaddr`, `sn`, `i18n=en_US` | `sha1(salt + secret + token + action)` |
| Optional energy flow | `queryDeviceEnergyFlow` | `devcode`, `pn`, `devaddr`, `sn`, `i18n=en_US` | `sha1(salt + secret + token + action)` |

- **Authentication:** `POST /api/v1/devices/{id}/poll` and the background poller pass `SMARTESS_USERNAME` / `SMARTESS_PASSWORD` from settings to `SmartEssProvider.authenticate()`. The login response's `dat.token`, `dat.secret`, and `dat.uid` populate an `AuthSession`. The provider caches the session per credential set and reuses it until shortly before expiry (or when `err`/expiry indicators or HTTP 401/403 signal an invalid session), then logs in again. `TelemetryService.poll_device()` retries once with a fresh session if `fetch_latest()` reports an authentication error.
- **Errors and timeouts:** `httpx.AsyncClient` is created per request with explicit timeouts (`SMARTESS_TIMEOUT_SECONDS`, default `15`). Network errors, timeouts, non-JSON responses, non-zero vendor `err` values, and malformed payloads are wrapped in `ProviderError` / `ProviderAuthenticationError`; passwords, secrets, tokens, and signatures are scrubbed from error messages. httpx's URL-logging loggers are held at `WARNING` because the query string contains the session token.
- **Device listing:** `list_devices(session)` parses `webQueryDeviceEs` flexibly (lists under `list`/`devices`/`rows`/`dataList`/etc.) and composes a stable `external_device_id` of the form `pn=<pn>|sn=<sn>|dc=<devcode>|addr=<devaddr>` (only present parts are included; `&`-separated IDs are also parsed). If the response shape is unexpected or empty and `SMARTESS_PN`, `SMARTESS_SN`, or `SMARTESS_DEVCODE` is configured, it falls back to that configured device instead of failing on list-shape variation.
- **Telemetry parsing:** `fetch_latest(session, device)` calls `querySPDeviceLastData` with the resolved identifiers and parses field entries flexibly by case-insensitive `title`/`key`/label matching, accepting flat dicts or lists of `{title/key, value, unit}` records. It recognizes grid voltage/frequency, AC output active power (load watts), load percent, PV watts/voltage, battery voltage, battery charging current, battery discharge current, battery capacity/SOC, temperature, and working/mode flags. When flow fields (grid, load, PV power) are missing it optionally calls the energy-flow endpoint (the modern HMAC-signed microservice for modern web-portal sessions, or the legacy signed action otherwise) and merges missing values; a failure of that optional call is logged and ignored.
- **Current normalization:** `battery_current = charge_current - discharge_current`, so positive values mean charging and negative values mean discharging. `battery_power` is `battery_voltage * battery_current`.
- **Mode inference:** a recognizable explicit mode flag (`grid`/`utility`/`line` -> `GRID`, `battery`/`offgrid`/`discharge` -> `BATTERY`, `bypass` -> `BYPASS`, fault/error/alarm -> `FAULT`) takes precedence. Otherwise a present `grid_voltage > 50 V` with no heavy discharge gives `GRID` (heavy discharge, over 1 A, forces `BATTERY`); an absent or low (`<= 50 V`) grid voltage gives `BATTERY`; missing grid voltage with zero discharge is ambiguous and yields `UNKNOWN`.
- **Missing data:** a usable battery voltage is required (otherwise `ProviderError`); optional fields are stored as `None`, and missing charge/discharge currents default to `0.0`.
- **Raw payload:** the full sanitized vendor payload (`last_data`, `energy_flow`, device identifiers, computed currents) is stored in `TelemetrySnapshot.raw_payload`. Credential-like keys (`token`, `secret`, `password`, `sign`, `salt`, `username`, `company-key`, `uid`, `cookie`, `session`, ...) are recursively replaced with `<redacted>` before persistence.
- **Credential defaults:** `TelemetryService.from_settings()` captures `settings.smartess_credentials()`; `BackgroundPoller` receives the same mapping and passes it to `poll_device()` for `provider == "smartess"` devices. Explicit `provider_credentials` still override the defaults. Missing credentials produce a clear `ProviderAuthenticationError` that is logged per device without crashing the poll loop.

Example registration (replace placeholders with your own vendor identifiers; do not commit real values):

```bash
curl -X POST http://127.0.0.1:8000/api/v1/devices \
  -H "Content-Type: application/json" \
  -d '{"provider":"smartess","external_device_id":"pn=<pn>|sn=<sn>|dc=<devcode>|addr=1","name":"Main Inverter","serial_number":"<sn>"}'
```

The dashboard **Add Device** dialog exposes the same `smartess` provider option; set `SMARTESS_USERNAME`, `SMARTESS_PASSWORD`, and optionally `SMARTESS_PN` / `SMARTESS_SN` / `SMARTESS_DEVCODE` in `.env` before polling.

### Reconnaissance probe (`backend/scripts/smartess_probe.py`)

`backend/scripts/smartess_probe.py` is a **standalone, read-only** CLI built with `httpx` and `argparse`. It is not imported by the app and follows the same signed protocol (`action=authSource`, `webQueryDeviceEs`, `querySPDeviceLastData`, and `queryDeviceEnergyFlow`) against the default base URL `https://api.valueclouds.com` (the `/public/` path is appended when missing), so you can inspect redacted vendor payload shapes for your account before polling live data.

> **Regional host caveat:** some regional SmartESS/DessMonitor accounts may use a different host or field names. Override the host with `--base-url` or `SMARTESS_BASE_URL` and inspect the redacted live responses to confirm field titles match your inverter.

### Safe usage

Prefer environment variables over command-line arguments so secrets do not end up in shell history or process listings:

```powershell
# From the repository root (PowerShell)
$env:SMARTESS_USERNAME = "you@example.com"
$env:SMARTESS_PASSWORD = "your-password"
uv run --project backend python backend/scripts/smartess_probe.py --dry-run
```

```bash
# From the repository root (bash)
export SMARTESS_USERNAME="you@example.com"
export SMARTESS_PASSWORD="your-password"
uv run --project backend python backend/scripts/smartess_probe.py --dry-run
```

Flags:

- `--username` / `--password`: override `SMARTESS_USERNAME` / `SMARTESS_PASSWORD`
- `--company-key`: override `SMARTESS_COMPANY_KEY` (defaults to the public client key `bnrl_frRFjjf8M`)
- `--base-url`: vendor API base URL (default `https://api.valueclouds.com`; env `SMARTESS_BASE_URL`); `/public/` is appended when missing
- `--pn`, `--sn`, `--devcode`, `--devaddr`: device identifiers (override `SMARTESS_PN`, `SMARTESS_SN`, `SMARTESS_DEVCODE`, `SMARTESS_DEVADDR`); when omitted, the probe uses the first device returned by `webQueryDeviceEs`
- `--timeout`: HTTP timeout in seconds (default `15`)
- `--dry-run`: print the redacted request plan (`authenticate`, `list_devices`, `last_data`, `energy_flow`) without making any network request

Safety properties:

- `--dry-run` makes **no** network calls and exits `0`.
- Passwords, usernames, company keys, secrets, tokens, signatures, cookies, API keys, session values, bearer headers, and JWT-like strings are recursively replaced with `<redacted>` in request plans, printed requests, response headers, and response bodies; known secret substrings are also scrubbed from echoed messages and error strings.
- Live mode refuses to run without credentials and exits `2`.
- Only the read-only endpoints `authSource`, `webQueryDeviceEs`, `querySPDeviceLastData`, and `queryDeviceEnergyFlow` are called; the probe never changes device settings or sends control commands.
- The database is not touched; the probe prints JSON event documents to stdout.

Example live run with identifiers supplied (use environment variables for secrets):

```bash
uv run --project backend python backend/scripts/smartess_probe.py \
  --base-url "https://api.valueclouds.com" \
  --pn "<pn>" --sn "<sn>" --devcode "<devcode>" --devaddr 1
```

### Inspecting SmartESS web portal traffic with DevTools

If your account returns unexpected field titles, compare the probe's redacted output with the browser traffic:

1. Open the SmartESS / DessMonitor web portal in a desktop browser and sign in normally.
2. Open **DevTools** (`F12`) -> **Network**, enable **Preserve log**, and filter by **Fetch/XHR**.
3. Reload the dashboard and locate the requests whose query strings contain `action=authSource`, `action=webQueryDeviceEs`, `action=querySPDeviceLastData`, and `action=queryDeviceEnergyFlow`.
4. Inspect the response bodies to confirm field `title`/`key` names (the provider matches them case-insensitively, for example `Battery voltage`, `Grid voltage`, `AC output active power`, `Battery charging current`).
5. Never commit captured tokens, cookies, passwords, or unredacted HAR files; the probe's `--dry-run` plan and redacted live output are safe to share after reviewing them.

## Tests and quality checks

From `backend/`:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

From the repository root:

```bash
uv run --project backend ruff check backend
uv run --project backend ruff format --check backend
uv run --project backend pytest backend/tests
```

From `frontend/`:

```bash
npm run typecheck
npm run build
```

From the repository root (Compose validation):

```bash
docker compose config --quiet
```

There is no ESLint script or configuration in the frontend; strict TypeScript checking (`tsc -b`) and the production build are the frontend quality gates. During Step 4 the dashboard was also exercised end-to-end against the real FastAPI + PostgreSQL stack with a headless Edge session: onboarding, mock device creation, first poll, polling history, single-sample chart dots, events rendering, profile validation/save, 15 s auto-refresh, duplicate `409` handling, device switching, delete confirmation/cancel, and mobile (390 × 844) overflow checks all passed with no uncaught exceptions and no unexpected console errors.

All backend tests are fast and require **no Docker/PostgreSQL**: API tests override `get_db` with an in-memory `FakeAsyncSession` from `tests/fakes.py`.

What is covered:

- `tests/test_health.py`: liveness, readiness with a working fake database session (asserts `SELECT 1` is executed), and readiness returning `503` when the database raises.
- `tests/test_mock_provider.py`: default registry lookup (`mock` and `smartess`), unknown-provider and duplicate-registration errors, deterministic authentication and device listing, alternating charge/discharge snapshots, session validation, and foreign-device rejection.
- `tests/test_smartess_provider.py`: deterministic salt/signature generation (`authSource` and signed requests), mocked-`httpx` authentication parsing (`token`/`secret`/`uid` plus expiry caching and re-login), auth/network error wrapping without secret leakage, flexible `webQueryDeviceEs` parsing and configured-identifier fallback, `querySPDeviceLastData` + `queryDeviceEnergyFlow` field mapping to the canonical `TelemetrySnapshot`, `battery_current = charge - discharge` normalization, mode inference (grid/battery/bypass/fault/unknown), missing optional fields, required battery voltage, `raw_payload` redaction, session-rejection invalidation, `TelemetryService` credential threading + one-shot auth retry, and default registry resolution for both `"mock"` and `"smartess"`. No test performs real network calls.
- `tests/test_models.py`: the four ORM tables, required columns and nullability, UUID and JSONB types, unique constraints, cascade-delete foreign keys, check constraints, the descending `(device_id, timestamp)` composite index, and Alembic's `Base.metadata` wiring and migration entry points.
- `tests/test_soc_engine.py`: nominal-voltage auto-detection, chemistry defaults and scaling, explicit overrides, OCV interpolation and clamping, steady and trapezoidal Coulomb counting, charge efficiency, SoC clamping, top-charge calibration boundaries, duplicate/out-of-order timestamps, large-gap OCV re-anchoring, runtime estimates, and immutable state validation.
- `tests/test_telemetry_service.py`: first-sample `ocv_init`, subsequent Coulomb counting, gap re-anchoring, transition events (`grid_lost`, `grid_restored`, `soc_calibrated`, `low_battery`) without duplicate spam, `poll_device()` end-to-end with `MockInverterProvider`, and wrapped provider errors.
- `tests/test_poller.py`: active-device filtering, per-device failure isolation, provider error handling, idempotent start, graceful cancellation, and interval validation.
- `tests/test_api_v1.py`: device CRUD, duplicate `409`, unknown provider `400`, missing-device `404`, profile GET/PUT validation and persistence, telemetry latest/history filtering and limits, manual poll, event listing, and cascade deletion behavior through the fake session.
- `tests/test_smartess_probe.py`: signed `authSource`/`webQueryDeviceEs`/`querySPDeviceLastData`/`queryDeviceEnergyFlow` dry-run plan, exit codes and redaction with CLI and environment credentials, default `api.valueclouds.com/public/` host, no-network dry-run guarantee, nested secret/token/signature/cookie redaction, live-mode signed request/response redaction (including token redaction in error messages), missing-credential handling, and network error reporting.

## Configuration

Settings are loaded by `pydantic-settings` from process environment variables, then optional `backend/.env`, then the repository-root `.env`.

| Variable | Example / default | Notes |
| --- | --- | --- |
| `APP_ENV` | `development` | `development`, `test`, `staging`, or `production` |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` (case-insensitive) |
| `DATABASE_URL` | `postgresql+asyncpg://volt_pulse:volt_pulse_dev_password@localhost:5432/volt_pulse` | Must use a PostgreSQL async driver; validated as a PostgreSQL DSN |
| `PROVIDER_SECRET_KEY` | `replace-with-a-long-random-secret` | Reserved secret; placeholder rejected when `APP_ENV=production` |
| `API_TOKEN` | _(blank)_ | Optional shared API token; when set, `/api/v1/*` (except `/api/v1/health`) requires `Authorization: Bearer <token>` or `X-API-Key: <token>`. Blank disables auth. Never logged |
| `POSTGRES_USER` | `volt_pulse` | Docker Compose only |
| `POSTGRES_PASSWORD` | `volt_pulse_dev_password` | Docker Compose only; change outside local development |
| `POSTGRES_DB` | `volt_pulse` | Docker Compose only |
| `POSTGRES_PORT` | `5432` | Host port, bound to `127.0.0.1` |
| `BACKEND_PORT` | `8000` | Compose host port for the FastAPI container (bound to `127.0.0.1`) |
| `FRONTEND_PORT` | `5173` | Compose host port for the Nginx dashboard container |
| `DB_ECHO` | `false` | Optional SQLAlchemy SQL echo toggle |
| `POLLING_ENABLED` | `false` (Compose: `true`) | Start the background poller in the FastAPI lifespan when `true` |
| `POLL_INTERVAL_SECONDS` | `30` | Poll interval in seconds; must be `>= 5` |
| `LOW_BATTERY_SOC_THRESHOLD` | `20.0` | Legacy single SoC threshold percentage (`0..100`) for service-level defaults; app alerts use `ALERT_SOC_THRESHOLDS` |
| `MAX_SOC_GAP_SECONDS` | `1800` | Gap longer than this re-anchors SoC from OCV instead of Coulomb counting |
| `TELEMETRY_STALE_SECONDS` | `900` | Emit one `telemetry_stale` alert after this many seconds without a new sample; `0` disables the watchdog |
| `ALERT_SOC_THRESHOLDS` | `30,20` | Comma-separated SoC alert thresholds. The lowest is critical; each fires once until SoC recovers above `threshold + hysteresis` |
| `ALERT_SOC_HYSTERESIS_PCT` | `5.0` | Recovery hysteresis in SoC percentage points before a threshold can fire again (`0..100`) |
| `ALERT_HIGH_DISCHARGE_AMPS` | `0` | Optional sustained high-discharge threshold in amps; `0` disables the alert (for example `45.0`) |
| `ALERT_HIGH_DISCHARGE_SECONDS` | `180` | Seconds discharge must remain above `ALERT_HIGH_DISCHARGE_AMPS` before alerting |
| `SMARTESS_BASE_URL` | `https://web.dessmonitor.com/public/` | SmartESS / DessMonitor API base URL; trailing slash normalized |
| `SMARTESS_AUTH_URL` | `https://api.valueclouds.com/ppr/web/dis/account/pub/authSource` | Signed JSON login endpoint for the modern web-portal flow |
| `SMARTESS_API_BASE_URL` | `https://api.valueclouds.com` | Modern web microservice origin used for `queryDeviceEnergyFlow` |
| `SMARTESS_USERNAME` | _(blank)_ | SmartESS account username/email. Not exposed to the frontend |
| `SMARTESS_PASSWORD` | _(blank)_ | SmartESS password (stored as `SecretStr`, scrubbed from logs/errors) |
| `SMARTESS_COMPANY_KEY` | `bnrl_frRFjEz8Mkn` | Public DessMonitor client company key |
| `SMARTESS_DEVCODE` | _(blank)_ | Optional fallback device devcode when listing/ID omits it |
| `SMARTESS_DEVADDR` | `1` | Device address index used in signed telemetry requests |
| `SMARTESS_PN` | _(blank)_ | Optional fallback product number / device listing fallback |
| `SMARTESS_SN` | _(blank)_ | Optional fallback serial number / device listing fallback |
| `SMARTESS_TIMEOUT_SECONDS` | `15` | Explicit `httpx` timeout for SmartESS requests |
| `TELEGRAM_ALERTS_ENABLED` | `false` | Master switch for Telegram event alerts |
| `TELEGRAM_BOT_TOKEN` | _(blank)_ | Bot token from @BotFather (stored as `SecretStr`; never logged) |
| `TELEGRAM_CHAT_ID` | _(blank)_ | Target chat/channel id for alerts |
| `TELEGRAM_ENABLED_EVENTS` | `grid_lost,grid_restored,low_battery,soc_calibrated,telemetry_stale,telemetry_recovered,high_discharge` | Comma-separated event types that trigger alerts; whitespace trimmed, blanks ignored |
| `TELEGRAM_TIMEOUT_SECONDS` | `10` | Explicit `httpx` timeout for Telegram requests; must be `> 0` |
| `TELEGRAM_ALERT_LOCALE` | `en` | Alert/chart locale (`en` or `uk`); unsupported values fall back to `en` |
| `DISPLAY_TIMEZONE` | `Europe/Kyiv` | IANA timezone used to format Telegram alert and `/mute` timestamps (for example `EET`/`EEST`); validated on startup, invalid names fail fast. Database timestamps remain UTC |
| `TELEGRAM_BOT_COMMANDS_ENABLED` | `false` (Render: `true`) | Enable Telegram bot command polling (`/status`, `/today`, `/yesterday`, `/charts`, `/mute`, `/help`) |
| `TELEGRAM_BOT_POLL_INTERVAL_SECONDS` | `5` | Delay between Telegram bot `getUpdates` poll cycles; must be `> 0` |

All SmartESS values are optional: leaving them blank keeps mock devices fully functional, while a `smartess` poll fails cleanly with a clear "credentials are not configured" error. Compose passes these variables from the root `.env` into the backend container and always overrides `DATABASE_URL` to point at the `postgres` service.

Logs are emitted as single-line JSON with UTC timestamps, level, logger, message, and any structured `extra` fields. Uvicorn loggers are routed through the same formatter. The `httpx`/`httpcore` loggers are pinned to `WARNING` so query-string session tokens, signatures, and Telegram bot tokens in request paths are never written to logs.

### Telegram alerts

Optional Telegram notifications are sent whenever `TelemetryService` emits an enabled `DeviceEvent` (`grid_lost`, `grid_restored`, `low_battery`, `soc_calibrated`, `telemetry_stale`, `telemetry_recovered`, `high_discharge`). Setup:

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Find the target chat id (for a private chat, message the bot and read `getUpdates`; for a group/channel, add the bot and use the negative chat id).
3. Set in `.env` (never commit real values):

   ```bash
   TELEGRAM_ALERTS_ENABLED=true
   TELEGRAM_BOT_TOKEN=<your-bot-token>
   TELEGRAM_CHAT_ID=<your-chat-id>
   TELEGRAM_ENABLED_EVENTS=grid_lost,grid_restored,low_battery,soc_calibrated,telemetry_stale,telemetry_recovered,high_discharge
   TELEGRAM_TIMEOUT_SECONDS=10
   TELEGRAM_ALERT_LOCALE=en
   DISPLAY_TIMEZONE=Europe/Kyiv
   ```

4. Verify without waiting for a real outage:

   ```bash
   curl -X POST http://127.0.0.1:8000/api/v1/notifications/test
   ```

   Returns `200 {"sent": true, "channel": "telegram"}` on success, `400` when alerting is disabled or missing the token/chat id, and `502` with a token-free detail when Telegram rejects the request.

Messages are plain text (no Markdown parsing) with a severity tag, event label, device name, local timestamp, and the event message. Timestamps are stored in the database as UTC and converted for display to `DISPLAY_TIMEZONE` with the active short zone label (for example `25 груд., 09:47 EET` in Ukrainian or `2026-12-25 09:47 EET` in English; summer dates show `EEST`). `grid_restored` messages include the outage duration and current battery SoC; `telemetry_stale` reports how long telemetry has been missing; `high_discharge` reports the sustained discharge current and duration.

Smart alert state (per-device SoC threshold hysteresis, high-discharge timers, and stale/recovered edges) is encapsulated in `app/services/alerts.py`. It is process-local and best-effort: `DeviceEvent` rows remain the database source of truth, and a process restart simply re-arms edge detection. Quiet-mode `/mute` state is also in-memory and shared between the notifier and bot poller; it resets on restart. While muted, non-critical alerts (including `telemetry_stale`, `high_discharge`, `grid_restored`, and upper SoC thresholds) are suppressed, but critical alerts such as the lowest SoC threshold are still delivered.

Alerting is strictly best-effort: a disabled, misconfigured, slow, or failing Telegram endpoint logs a structured warning and returns `False`, and never interrupts telemetry ingestion, `POST /poll`, or the background poller. Bot tokens are held in `SecretStr`, never logged, and the `httpx`/`httpcore` loggers stay pinned at `WARNING` so the token embedded in the Bot API URL cannot leak into logs.

#### Daily chart delivery and bot commands

Send the daily chart to Telegram on demand:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/devices/<device_id>/notifications/daily-charts?locale=uk"
```

The chart is uploaded with `sendPhoto` (multipart) so Telegram shows it inline as an image, with a localized caption summarizing outages, grid voltage, and consumption. If rendering fails, a text-only summary is sent instead (`mode: "text_fallback"`).

Optional bot command polling is off by default. Enable it with:

```bash
TELEGRAM_BOT_COMMANDS_ENABLED=true
TELEGRAM_BOT_POLL_INTERVAL_SECONDS=5
```

The bot answers **only** messages and inline-button callbacks from the configured `TELEGRAM_CHAT_ID`; every other chat or callback is ignored silently. On startup it registers its command list once via Telegram `setMyCommands` (localized for `TELEGRAM_ALERT_LOCALE`; a failure is logged and is non-fatal). Commands and buttons are localized in `en`/`uk`:

- `/status` — grid state (`ONLINE`/`OFFLINE`/`UNKNOWN`), how long the current state has lasted, battery voltage/current/power/SoC, and estimated runtime while discharging (or charging/idle status). Includes **Refresh** (`status:refresh`) and **Today's Chart** (`charts:<today_kyiv>`) buttons.
- `/today` — today's chart and summary in `Europe/Kyiv`.
- `/yesterday` — yesterday's text summary in `Europe/Kyiv`.
- `/charts [YYYY-MM-DD]` — chart for a specific Kyiv-local date (default today). Invalid dates return a localized error; future dates are rejected. Chart messages include **← Prev day**, **Refresh**, and **Next day →** buttons, with future navigation guarded server-side and reported through `answerCallbackQuery`.
- `/mute [2h|30m|8h|off]` — mute non-critical alerts for a duration, unmute, or show current mute status. Commands still respond while muted; the lowest SoC threshold remains critical and bypasses mute.
- `/help` — command list.

The bot advances its update offset one update at a time only after handling succeeds, keeps exponential backoff with Telegram `retry_after` support, and logs `409 Conflict` without crashing.

## Domain and provider design

- **Canonical models** live in `app/domain/telemetry.py`: `TelemetrySnapshot`, `DeviceInfo`, `AuthSession`, `BatteryProfile`, `InverterMode`, `BatteryChemistry`, and `NominalVoltage`.
- **Battery current convention:** `TelemetrySnapshot.battery_current` is strictly normalized: positive means charging, negative means discharging. `battery_power` follows the same sign convention.
- **Battery overrides:** `BatteryProfile` fields left as `None`, or `chemistry=AUTO`, are resolved by `SoCEngine.resolve_profile()`. `AUTO` falls back to `AGM`; a missing nominal voltage is inferred from observed voltage (`<18 V` -> 12 V, `<36 V` -> 24 V, otherwise 48 V); omitted thresholds, tail current, capacity (`100 Ah`), and efficiency use chemistry defaults scaled by `nominal_voltage / 12` for voltages and tail current. Explicit overrides always win.
- **SoC engine:** `SoCEngine` in `app/domain/soc_engine.py` is pure Python with no database or I/O access. It initializes and re-anchors from chemistry-specific OCV curves after gaps longer than 30 minutes (`ocv_init`), integrates trapezoidal current with charge efficiency while charging (`coulomb`), snaps to 100% at full-charge voltage within the tail-current window (`full_calibration`), ignores duplicate or out-of-order timestamps, and estimates runtime hours only while discharging above the idle threshold. `SoCState` and `ResolvedBatteryProfile` are immutable. The charge ETA is calculated dynamically from capacity, SoC, current and charge efficiency when charging at least 1 A and below 99.5% SoC. Invalid estimates or estimates over seven days return `null`.
- **Provider contract:** `BaseInverterProvider` defines async `authenticate`, `list_devices`, and `fetch_latest` methods. Providers translate vendor payloads into the canonical models.
- **Registry:** `ProviderRegistry` registers provider factories by case-insensitive name and resolves them with `get(name)`. Unknown names raise `UnknownProviderError` listing the available providers. `build_default_registry(settings=None)` returns a registry containing `"mock"` and `"smartess"`; the SmartESS provider is registered as a shared instance so its cached `AuthSession` survives across polls until near expiry, while the mock provider creates a fresh instance per poll.
- **SmartESS provider:** `SmartEssProvider` implements the signed DessMonitor query-string protocol (`authSource`, `webQueryDeviceEs`, `querySPDeviceLastData`, optional `queryDeviceEnergyFlow`) with explicit timeouts, credential/secret redaction, flexible payload parsing, strict battery-current normalization, and mode inference as described under [SmartESS provider](#smartess--dessmonitor-provider-appproviderssmartesspy). `TelemetryService.poll_device()` injects `Settings.smartess_credentials()` for `"smartess"` devices when explicit `provider_credentials` are not passed, and `BackgroundPoller` forwards the same credentials for each polled SmartESS device.
- **Mock provider:** `MockInverterProvider` tracks one in-memory tick counter per device. With an injectable clock for reproducible timestamps, `fetch_latest` repeats:

| Call | Inverter mode | `battery_current` | `raw_soc` | `raw_payload["cycle_phase"]` |
| --- | --- | --- | --- | --- |
| 1st, 3rd, ... | `grid` | `+25.0` A (charging) | `62.0` | `charge` |
| 2nd, 4th, ... | `battery` | `-18.0` A (discharging) | `61.0` | `discharge` |

  `battery_power` is computed from the phase's voltage and current (`+1320.0` W charging, `-921.6` W discharging), and the raw payload records the simulation tick.

## Database schema and migrations

ORM models live in `app/db/models.py` and share the typed declarative `Base` from `app/db/base.py` (re-exported with all models from `app/db`). The runtime engine and `get_db` dependency remain in `app/core/db.py`.

| Table | Purpose | Key constraints and indexes |
| --- | --- | --- |
| `devices` | Registered inverters | UUID primary key; unique `(provider, external_device_id)`; indexed provider and external ID |
| `battery_profiles` | Optional per-device battery overrides | One-to-one with `devices` via unique `device_id`; `ON DELETE CASCADE`; chemistry, voltage, capacity, efficiency, tail-current, and internal-resistance checks |
| `telemetry_samples` | Normalized telemetry readings plus calculated SoC metadata | `BIGSERIAL` primary key; `device_id` cascade FK; JSONB `raw_payload`; composite descending index `(device_id, timestamp DESC)` and timestamp/device indexes |
| `device_events` | Device event log | `BIGSERIAL` primary key; `device_id` cascade FK; severity check (`info`, `warning`, `critical`); nullable JSONB metadata |

Alembic is configured for an async engine in `backend/alembic/env.py`. The URL comes from `DATABASE_URL` via `get_settings()`, and `target_metadata` is `Base.metadata` imported from `app.db`. Revisions:

- `0001_initial_schema.py` — initial tables, indexes, and constraints.
- `0002_add_internal_resistance.py` — adds the nullable `battery_profiles.internal_resistance_ohms` column with a `0..10` Ω check constraint (reversible).

```bash
cd backend
uv run alembic upgrade head
uv run alembic check
```

To inspect or revert the schema:

```bash
uv run alembic downgrade base
uv run alembic upgrade head
```

After changing models, generate and review a new revision:

```bash
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head
```

An offline sanity check that does not require a database is `uv run alembic upgrade head --sql`.

## Scope boundaries

Not implemented on purpose:

- Multiple SmartESS accounts or per-device vendor credentials (one account from the backend `.env` is used for all `smartess` devices; explicit `provider_credentials` remain supported programmatically)
- Writing/control commands to inverters (the provider and probe are read-only)
- Encryption-at-rest for vendor credentials beyond `.env`/environment separation (`PROVIDER_SECRET_KEY` is still reserved for a future credential store)
- Push/WebSocket updates in the dashboard beyond manual polling, background polling, and the optional 15-second auto-refresh
- User accounts, multi-tenant access control, or alert notifications beyond the device events log
- Scheduler features beyond the optional single-task in-process poller
