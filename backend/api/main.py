import logging

from fastapi import FastAPI, HTTPException
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_fastapi_instrumentator import Instrumentator
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.core.config import settings
from backend.core.database import engine

logger = logging.getLogger(__name__)
app = FastAPI(
    title="Klynt API",
    version="0.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

redis = Redis.from_url(
    settings.redis_url, socket_connect_timeout=2, socket_timeout=2
)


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
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otlp_traces_endpoint))
    )
    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
