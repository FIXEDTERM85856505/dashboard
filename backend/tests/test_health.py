from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.db.session import get_db
from app.main import app


class HealthySession:
    def execute(self, statement: object) -> None:
        del statement


class UnavailableSession:
    def execute(self, statement: object) -> None:
        del statement
        raise OperationalError("SELECT 1", {}, Exception("database unavailable"))


def test_health_returns_ok_when_database_is_available() -> None:
    app.dependency_overrides[get_db] = lambda: HealthySession()

    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "application": "ok",
        "database": "ok",
    }


def test_health_returns_degraded_without_exposing_database_error() -> None:
    app.dependency_overrides[get_db] = lambda: UnavailableSession()

    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "application": "ok",
        "database": "unavailable",
    }
    assert "database unavailable" not in response.text
