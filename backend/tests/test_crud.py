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


def register(client: TestClient, email: str) -> dict[str, str]:
    response = client.post(
        "/auth/register",
        json={
            "username": "Merchant",
            "email": email,
            "password": "un-mot-de-passe-solide",
        },
    )
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_brand(client: TestClient, headers: dict[str, str]) -> dict[str, object]:
    response = client.post(
        "/brands",
        headers=headers,
        json={
            "name": "Café du Centre",
            "sector": "Restauration",
            "description": "Café et pâtisseries",
            "tone": "Chaleureux",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_brand_crud_and_pagination(client: TestClient) -> None:
    headers = register(client, "brand@example.com")
    other_headers = register(client, "brand-other@example.com")
    first = create_brand(client, headers)
    second = client.post(
        "/brands",
        headers=headers,
        json={"name": "Boulangerie", "sector": "Commerce", "tone": "Familial"},
    ).json()

    page = client.get("/brands?page=1&page_size=1", headers=headers)
    updated = client.patch(
        f"/brands/{first['id']}",
        headers=headers,
        json={"tone": "Énergique"},
    )
    foreign_read = client.get(f"/brands/{first['id']}", headers=other_headers)
    foreign_update = client.patch(
        f"/brands/{first['id']}",
        headers=other_headers,
        json={"tone": "Modifié"},
    )
    foreign_delete = client.delete(f"/brands/{first['id']}", headers=other_headers)
    deleted = client.delete(f"/brands/{second['id']}", headers=headers)
    missing = client.get(f"/brands/{second['id']}", headers=headers)

    assert page.status_code == 200
    assert page.json()["total"] == 2
    assert len(page.json()["items"]) == 1
    assert updated.status_code == 200
    assert updated.json()["tone"] == "Énergique"
    assert foreign_read.status_code == 404
    assert foreign_update.status_code == 404
    assert foreign_delete.status_code == 404
    assert deleted.status_code == 204
    assert missing.status_code == 404


def test_ads_crud_and_brand_ownership(client: TestClient) -> None:
    owner_headers = register(client, "ad-owner@example.com")
    other_headers = register(client, "ad-other@example.com")
    brand = create_brand(client, owner_headers)

    created = client.post(
        "/ads",
        headers=owner_headers,
        json={
            "brand_id": brand["id"],
            "language": "dz",
            "duration_seconds": 30,
            "script": "مرحبا بكم",
        },
    )
    ad_id = created.json()["id"]
    updated = client.patch(
        f"/ads/{ad_id}",
        headers=owner_headers,
        json={"script": "أهلا وسهلا"},
    )
    listed = client.get("/ads", headers=owner_headers)
    foreign_read = client.get(f"/ads/{ad_id}", headers=other_headers)
    foreign_list = client.get("/ads", headers=other_headers)
    foreign_create = client.post(
        "/ads",
        headers=other_headers,
        json={"brand_id": brand["id"], "language": "fr"},
    )
    foreign_brand = create_brand(client, other_headers)
    foreign_brand_update = client.patch(
        f"/ads/{ad_id}",
        headers=owner_headers,
        json={"brand_id": foreign_brand["id"]},
    )
    deleted = client.delete(f"/ads/{ad_id}", headers=owner_headers)

    assert created.status_code == 201
    assert created.json()["status"] == "draft"
    assert "audio_path" not in created.json()
    assert updated.status_code == 200
    assert updated.json()["script"] == "أهلا وسهلا"
    assert listed.json()["total"] == 1
    assert foreign_read.status_code == 404
    assert foreign_list.json()["total"] == 0
    assert foreign_create.status_code == 404
    assert foreign_brand_update.status_code == 404
    assert deleted.status_code == 204


def test_crud_requires_auth_and_rejects_invalid_updates(client: TestClient) -> None:
    assert client.get("/brands").status_code == 401
    assert client.get("/ads").status_code == 401

    headers = register(client, "invalid-update@example.com")
    brand = create_brand(client, headers)
    empty_update = client.patch(f"/brands/{brand['id']}", headers=headers, json={})
    null_name = client.patch(
        f"/brands/{brand['id']}",
        headers=headers,
        json={"name": None},
    )
    invalid_page = client.get("/ads?page=0", headers=headers)

    assert empty_update.status_code == 422
    assert null_name.status_code == 422
    assert invalid_page.status_code == 422
