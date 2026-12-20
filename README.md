# Klynt

Klynt is a self-hostable trading platform in development. The product plan covers manual orders, built-in and custom strategies, a bring-your-own-provider strategy chatbot, server-side automation, and trade notifications. Portfolio-aware market and news monitoring is planned for a later phase.

[Product requirements](docs/PRD.md) · [Original product brief](docs/product-brief.md) · [Deploying to a server](docs/deployment.md)

## Run the starter stack

With Docker and the Docker Compose plugin installed, run:

```sh
cp .env.example .env
docker compose up --build --wait
```

Open [the web starter](http://localhost:8080) or [the API docs](http://localhost:8080/api/docs). The Compose gateway, PostgreSQL, and Redis bind to loopback by default. The example credentials are for local development.

```sh
scripts/smoke.sh
docker compose down
```

Compose retains PostgreSQL and Redis data in named volumes. Alembic runs before the API and Celery worker start.

## Develop locally

Use Node.js 24 with npm, Python 3.12 with uv, and the same example environment file.

```sh
npm ci
uv sync --locked --extra strategy
docker compose up -d postgres redis
uv run alembic upgrade head
```

Run each command in its own terminal as needed:

| Command | Starts |
| --- | --- |
| `npm run dev:web` | Next.js at [localhost:3000](http://localhost:3000) |
| `npm run dev:mobile` | Expo development server for the React Native starter |
| `uv run uvicorn backend.api.main:app --reload` | FastAPI at [localhost:8000/api/docs](http://localhost:8000/api/docs) |
| `uv run celery -A backend.workers.celery_app:app worker --loglevel=INFO` | Celery worker |
| `uv run --locked python -m backend.mcp.server` | FastMCP over stdio for an MCP client |

Point an MCP client at the shown command with this repo as its working directory. The starter exposes one read-only status tool.

To start metrics and tracing locally, set `OTLP_TRACES_ENDPOINT=http://otel:4318/v1/traces` in `.env`, then run `docker compose --profile monitoring up -d --build --wait`. Grafana runs at [localhost:3001](http://localhost:3001) with the provisioned Prometheus data source. The OpenTelemetry collector writes received traces to its container logs.

## What works today (Phase 0)

Paper trading only; no real orders can be placed. After `docker compose up`, open the API docs and call `POST /api/v1/setup` once to create the admin account and a paper account.

- **Order path:** every order passes the risk engine (`backend/risk`) and the central execution service (`backend/execution`). Broker calls use idempotent client order IDs; a timed-out submission is looked up at the broker and never blindly resent.
- **Paper broker:** simulated fills against a simulated random-walk price feed (`backend/brokers/paper`, `backend/market_data`). These prices are not market data.
- **Safety:** emergency stop, daily loss limit, stale-quote and fat-finger checks, duplicate detection, a hash-chained audit log and a transactional event outbox.
- **API:** setup, login and sessions, instruments, quotes, candles, watchlists, orders, positions, portfolio, risk policy and audit.

`uv run pytest` runs the unit, integration and PRD 27.2 acceptance tests.

## Repository layout

| Path | Contents |
| --- | --- |
| `apps/web` | Next.js App Router, TypeScript, Tailwind, shadcn configuration, Lightweight Charts and React Flow dependencies |
| `apps/mobile` | Expo and React Native starter |
| `backend` | FastAPI, Pydantic settings, SQLAlchemy, Celery, FastMCP, and Python packages for the PRD domains |
| `packages` | Shared UI workspace and reserved broker SDK, strategy SDK, and shared-types directories |
| `migrations` | Alembic environment and revision template |
| `infrastructure` | Docker builds, Caddy, and optional OpenTelemetry, Prometheus, and Grafana configuration |
| `tests`, `scripts`, `examples` | Verification, development scripts, and reserved examples |

The working starter includes service health and readiness checks. The domain packages are scaffolds for authentication, paper and live order execution, strategies, AI, market data, and notifications. NumPy and TA-Lib are available through the Python `strategy` extra. The backtesting library and the open-source license are still open decisions in the PRD.
