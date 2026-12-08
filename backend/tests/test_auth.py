from collections.abc import Generator

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.main import create_app


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    app = create_app(test_engine)

    def override_get_db() -> Generator[Session, None, None]:
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    test_engine.dispose()


def register_user(client: TestClient) -> dict[str, object]:
    response = client.post(
        "/auth/register",
        json={
            "username": "Commerçant",
            "email": "merchant@example.com",
            "password": "un-mot-de-passe-solide",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_register_login_and_get_current_user(client: TestClient) -> None:
    registered = register_user(client)
    token = registered["access_token"]

    me_response = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    login_response = client.post(
        "/auth/login",
        json={
            "email": "MERCHANT@example.com",
            "password": "un-mot-de-passe-solide",
        },
    )

    assert me_response.status_code == 200
    assert me_response.json()["email"] == "merchant@example.com"
    assert login_response.status_code == 200
    assert login_response.json()["token_type"] == "bearer"


def test_register_rejects_duplicate_email_and_invalid_input(
    client: TestClient,
) -> None:
    register_user(client)

    duplicate = client.post(
        "/auth/register",
        json={
            "username": "Autre",
            "email": "MERCHANT@example.com",
            "password": "un-autre-mot-de-passe",
        },
    )
    invalid = client.post(
        "/auth/register",
        json={
            "username": "Valide",
            "email": "not-an-email",
            "password": "court",
        },
    )

    assert duplicate.status_code == 409
    assert invalid.status_code == 422


def test_login_rejects_invalid_credentials(client: TestClient) -> None:
    response = client.post(
        "/auth/login",
        json={"email": "missing@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401


def test_logout_revokes_access_token(client: TestClient) -> None:
    token = register_user(client)["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    logout_response = client.post("/auth/logout", headers=headers)
    me_response = client.get("/auth/me", headers=headers)

    assert logout_response.status_code == 204
    assert me_response.status_code == 401


def test_protected_route_rejects_missing_or_invalid_token(
    client: TestClient,
) -> None:
    missing_token = client.get("/auth/me")
    invalid_token = client.get(
        "/auth/me",
        headers={"Authorization": "Bearer invalid"},
    )

    assert missing_token.status_code == 401
    assert invalid_token.status_code == 401
