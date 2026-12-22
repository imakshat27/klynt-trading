import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_fastapi_instrumentator import Instrumentator
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from backend.api.backtest_routes import router as backtest_router
from backend.api.history_routes import router as history_router
from backend.api.routes import router
from backend.api.strategy_routes import router as strategy_router
from backend.api.suggestion_routes import router as suggestion_router
from backend.brokers.base.adapter import BrokerError
from backend.brokers.fyers.instruments import sync_instruments
from backend.brokers.fyers.routes import router as fyers_router
from backend.core.config import settings
from backend.core.database import SessionLocal, engine, session_scope
from backend.core.domain import ExecutionMode, OrderStatus
from backend.core.models import BrokerConnection, Order
from backend.core.runtime import Runtime
from backend.events.outbox import publish_pending
from backend.execution.service import ExecutionService
from backend.streaming.routes import quote_payload
from backend.streaming.routes import router as stream_router

logger = logging.getLogger(__name__)

redis = Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)


def market_cycle(runtime: Runtime) -> None:
    """One tick of the in-process paper market: move prices, match resting paper orders,
    reconcile the OMS with the paper broker, then relay outbox events."""
    updated = runtime.feed.tick()
    if runtime.hub.connections:
        # get_quote adds prev_close, so streamed quotes match GET /market/quotes exactly.
        quotes = (runtime.feed.get_quote(q.symbol) for q in updated)
        runtime.hub.publish_quotes([quote_payload(q) for q in quotes if q is not None])
    service = ExecutionService(runtime)
    for conn, broker in runtime.paper_brokers():
        if broker.match_open_orders():
            service.reconcile(conn.workspace_id, conn.id)
    track_live_orders(runtime, service)
    with session_scope(runtime.session_factory) as s:
        # Relay committed events: browsers of that workspace hear about fills straight away.
        # Notification workers (Telegram) subscribe here in Phase 2.
        def deliver(env: dict) -> None:
            logger.info("event %s %s", env["event_type"], env["event_id"])
            runtime.hub.publish_event(env)

        publish_pending(s, deliver)


LIVE_TRACK_SECONDS = 5.0


def track_live_orders(runtime: Runtime, service: ExecutionService, now: float | None = None) -> None:
    """Live orders fill at the exchange, not in Klynt. While a live connection has working orders,
    read its order book every few seconds so statuses and fills show up here."""
    now = time.monotonic() if now is None else now
    working = [s.value for s in OrderStatus if s.is_working]
    with session_scope(runtime.session_factory) as s:
        rows = s.execute(
            select(Order.workspace_id, Order.connection_id).where(
                Order.mode == ExecutionMode.LIVE.value, Order.status.in_(working)).distinct()
        ).all()
    for workspace_id, connection_id in rows:
        if now - runtime.live_tracked_at.get(connection_id, -1e9) < LIVE_TRACK_SECONDS:
            continue
        runtime.live_tracked_at[connection_id] = now
        try:
            service.reconcile(workspace_id, connection_id)
        except BrokerError as exc:  # e.g. the FYERS login expired; try again next round
            logger.warning("Couldn't check live orders: %s", exc)


async def _market_loop(runtime: Runtime) -> None:
    while True:
        try:
            await asyncio.to_thread(market_cycle, runtime)
            runtime.loop_status = "running"
        except Exception:  # keep the loop alive; health endpoint reports the failure
            runtime.loop_status = "degraded"
            logger.exception("Market loop cycle failed")
        await asyncio.sleep(settings.market_tick_seconds)


def _sync_fyers_instruments(runtime: Runtime) -> None:
    """Load FYERS' NSE stock list once a day while a FYERS connection exists."""
    with session_scope(runtime.session_factory) as s:
        has_fyers = s.scalars(select(BrokerConnection.id).where(BrokerConnection.broker == "fyers")).first()
    if has_fyers:
        sync_instruments(runtime.session_factory, runtime.http)


async def _instrument_loop(runtime: Runtime) -> None:
    while True:
        try:
            await asyncio.to_thread(_sync_fyers_instruments, runtime)
        except Exception:
            logger.exception("FYERS symbol master sync failed; keeping the previous list")
        await asyncio.sleep(6 * 3600)


def daily_prices_cycle(runtime: Runtime) -> None:
    """Fetch any recent days' NSE prices still missing (after the first import), then let the
    strategies running on paper trade through the new days."""
    try:
        runtime.history.catch_up(since=runtime.strategies.oldest_day())
    except Exception:  # days already stored can still be traded
        logger.exception("Price history catch-up failed; trying again later")
    runtime.strategies.advance_all()


async def _daily_prices_loop(runtime: Runtime) -> None:
    while True:
        try:
            await asyncio.to_thread(daily_prices_cycle, runtime)
        except Exception:
            logger.exception("Strategy runs could not move forward; trying again later")
        await asyncio.sleep(1800)


def create_app(runtime: Runtime | None = None, *, run_market_loop: bool | None = None) -> FastAPI:
    run_loop = settings.simulated_market if run_market_loop is None else run_market_loop

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        rt = app.state.runtime = runtime or Runtime(SessionLocal)
        rt.hub.bind(asyncio.get_running_loop())
        # Live (FYERS) prices go only to browsers following that connection.
        rt.live_quote_sink = lambda source, quotes: rt.hub.publish_quotes(
            [quote_payload(q) for q in quotes], source=source)
        rt.start_live_polling = run_loop
        tasks = [asyncio.create_task(_market_loop(rt)), asyncio.create_task(_instrument_loop(rt)),
                 asyncio.create_task(_daily_prices_loop(rt))] if run_loop else []
        yield
        for task in tasks:
            task.cancel()

    app = FastAPI(
        title="Klynt API",
        version="0.1.0",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    # Register routes flat rather than via include_router: FastAPI >=0.16x wraps included
    # routers in an object prometheus-fastapi-instrumentator 7.1 cannot read (no `.path`).
    app.router.routes.extend(router.routes)
    app.router.routes.extend(stream_router.routes)
    app.router.routes.extend(fyers_router.routes)
    app.router.routes.extend(history_router.routes)
    app.router.routes.extend(backtest_router.routes)
    app.router.routes.extend(strategy_router.routes)
    app.router.routes.extend(suggestion_router.routes)

    @app.exception_handler(BrokerError)
    async def broker_unavailable(_request, exc: BrokerError):
        # e.g. the FYERS login expired, or FYERS hasn't sent funds yet: say so plainly.
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/ready")
    def ready() -> dict[str, str]:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            redis.ping()
        except (SQLAlchemyError, RedisError):
            logger.warning("A readiness dependency is unavailable")
            raise HTTPException(status_code=503, detail="Dependencies unavailable") from None
        return {"status": "ready"}

    Instrumentator().instrument(app).expose(app, include_in_schema=False)

    if settings.otlp_traces_endpoint:
        provider = TracerProvider(resource=Resource.create({"service.name": "klynt-api"}))
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otlp_traces_endpoint)))
        FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
    return app


app = create_app()
