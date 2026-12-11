"""Health endpoint tests."""

from fastapi.testclient import TestClient

from app.config import clear_settings_cache, get_settings
from app.main import create_app


def test_demo_page_is_served() -> None:
    clear_settings_cache()
    client = TestClient(create_app())

    response = client.get("/")

    assert response.status_code == 200
    assert "Secure Knowledge Assistant" in response.text
    assert "POST /ask" in response.text


def test_health_returns_200() -> None:
    clear_settings_cache()
    client = TestClient(create_app())

    response = client.get("/health")

    assert response.status_code == 200


def test_health_response_json_structure() -> None:
    clear_settings_cache()
    client = TestClient(create_app())

    response = client.get("/health")
    body = response.json()

    assert body == {"status": "healthy"}


def test_openapi_available_in_development() -> None:
    clear_settings_cache()
    settings = get_settings()
    assert settings.expose_openapi is True

    client = TestClient(create_app())
    assert client.get("/openapi.json").status_code == 200