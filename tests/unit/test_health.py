from fastapi.testclient import TestClient

from backend.api.main import create_app


def test_api_health_is_available_without_infrastructure() -> None:
    with TestClient(create_app(run_market_loop=False)) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
