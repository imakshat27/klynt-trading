"""Shared fixtures. Imports are inside fixtures so each layer can be tested on its own."""

import pytest
from sqlalchemy.orm import sessionmaker

from backend.core.database import make_engine, session_scope


@pytest.fixture
def session_factory(tmp_path):
    from backend.models import metadata

    # File-backed SQLite: separate connections like Postgres, so commit boundaries are real.
    engine = make_engine(f"sqlite:///{tmp_path / 'klynt-test.db'}")
    metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def feed():
    from backend.market_data.feed import DEMO_INSTRUMENTS, SimulatedFeed

    return SimulatedFeed({sym: px for sym, _, _, px in DEMO_INSTRUMENTS}, seed=1)


@pytest.fixture
def runtime(session_factory, feed):
    from backend.core.runtime import Runtime

    return Runtime(session_factory, feed)


@pytest.fixture
def workspace(session_factory):
    """A workspace with a default paper connection, instruments and a risk policy."""
    from backend.core.models import BrokerConnection, Instrument, RiskPolicy, Workspace
    from backend.market_data.feed import DEMO_INSTRUMENTS

    with session_scope(session_factory) as s:
        ws = Workspace(name="Test")
        s.add(ws)
        s.flush()
        conn = BrokerConnection(workspace_id=ws.id, broker="paper", mode="paper", label="Paper", is_default=True)
        s.add_all([conn, RiskPolicy(workspace_id=ws.id)])
        for symbol, name, sector, _ in DEMO_INSTRUMENTS:
            s.add(Instrument(symbol=symbol, exchange="NSE", name=name, sector=sector))
        s.flush()
        return {"workspace_id": ws.id, "connection": conn}


@pytest.fixture
def service(runtime):
    from backend.execution.service import ExecutionService

    return ExecutionService(runtime)


@pytest.fixture
def broker(runtime, workspace):
    return runtime.broker(workspace["connection"])


@pytest.fixture
def client(runtime):
    from fastapi.testclient import TestClient

    from backend.api.main import create_app
    from backend.api.routes import login_throttle

    login_throttle.reset_all()
    app = create_app(runtime, run_market_loop=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def authed(client):
    r = client.post("/api/v1/setup", json={"email": "admin@example.com", "password": "correct-horse-battery",
                                           "paper_starting_cash": "500000"})
    assert r.status_code == 201, r.text
    client.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return client
