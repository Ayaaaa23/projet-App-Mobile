from collections.abc import Generator

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.main import create_app
from backend.app.models.enums import AdLanguage
from backend.app.routers.ai import get_text_service
from backend.app.services.gemini_text_service import GeminiTextService
from backend.app.services.text_service import (
    BrandBrief,
    ScriptContent,
    TextServiceError,
)
from pydantic import SecretStr


class StubTextService:
    def generate_slogans(
        self,
        brand: BrandBrief,
        language: AdLanguage,
        tone: str,
        count: int,
    ) -> list[str]:
        return [f"{brand.name} {language.value} {tone} {index}" for index in range(count)]

    def generate_script(
        self,
        brand: BrandBrief,
        language: AdLanguage,
        tone: str,
        duration_seconds: int,
        slogan: str | None,
    ) -> ScriptContent:
        return ScriptContent(
            slogan=slogan or f"{brand.name} {tone}",
            script=f"{language.value} {duration_seconds}",
        )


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
    app.dependency_overrides[get_text_service] = StubTextService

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


def create_brand(client: TestClient, headers: dict[str, str]) -> int:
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
    return response.json()["id"]


def test_ai_routes_use_owned_brand_and_requested_options(client: TestClient) -> None:
    headers = register(client, "ai-owner@example.com")
    other_headers = register(client, "ai-other@example.com")
    brand_id = create_brand(client, headers)

    slogans = client.post(
        "/ai/slogans",
        headers=headers,
        json={"brand_id": brand_id, "language": "dz", "count": 2},
    )
    script = client.post(
        "/ai/script",
        headers=headers,
        json={
            "brand_id": brand_id,
            "language": "ar",
            "duration_seconds": 15,
            "slogan": "مرحبا بكم",
        },
    )
    foreign_brand = client.post(
        "/ai/slogans",
        headers=other_headers,
        json={"brand_id": brand_id, "language": "fr"},
    )
    unauthorized = client.post(
        "/ai/slogans",
        json={"brand_id": brand_id, "language": "fr"},
    )

    assert slogans.status_code == 200
    assert len(slogans.json()["slogans"]) == 2
    assert slogans.json()["language"] == "dz"
    assert script.status_code == 200
    assert script.json()["slogan"] == "مرحبا بكم"
    assert script.json()["script"] == "ar 15"
    assert foreign_brand.status_code == 404
    assert unauthorized.status_code == 401


def test_gemini_service_parses_structured_output_and_enforces_exact_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeInteraction:
        output_text = '{"slogans":["أهلا","مرحبا"]}'

    class FakeInteractions:
        def create(self, **kwargs: object) -> FakeInteraction:
            assert kwargs["model"] == "gemini-3.5-flash-lite"
            assert kwargs["response_format"]["mime_type"] == "application/json"
            assert kwargs["response_format"]["schema"]["required"] == ["slogans"]
            assert "الدارجة الجزائرية" in kwargs["input"]
            return FakeInteraction()

    class FakeClient:
        interactions = FakeInteractions()

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

    monkeypatch.setattr(
        "backend.app.services.gemini_text_service.genai.Client",
        lambda **_: FakeClient(),
    )
    service = GeminiTextService(
        api_key=SecretStr("test-key-not-a-real-credential"),
        model="gemini-3.5-flash-lite",
    )

    slogans = service.generate_slogans(
        brand=BrandBrief("متجر", "تجارة", None, None),
        language=AdLanguage.DZ,
        tone="مرح",
        count=2,
    )

    assert slogans == ["أهلا", "مرحبا"]


def test_gemini_service_reports_missing_key_and_quota_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brand = BrandBrief("Shop", "Retail", None, None)
    service_without_key = GeminiTextService(api_key=None, model="test-model")

    with pytest.raises(TextServiceError) as missing_key:
        service_without_key.generate_slogans(brand, AdLanguage.FR, "friendly", 1)

    class FakeInteractions:
        def create(self, **_: object) -> None:
            from google.genai.errors import APIError

            raise APIError(
                429,
                {"message": "quota exceeded", "status": "RESOURCE_EXHAUSTED"},
            )

    class FakeClient:
        interactions = FakeInteractions()

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

    monkeypatch.setattr(
        "backend.app.services.gemini_text_service.genai.Client",
        lambda **_: FakeClient(),
    )
    service = GeminiTextService(
        api_key=SecretStr("test-key-not-a-real-credential"),
        model="test-model",
    )

    with pytest.raises(TextServiceError) as rate_limit:
        service.generate_slogans(brand, AdLanguage.FR, "friendly", 1)

    assert missing_key.value.status_code == 503
    assert rate_limit.value.status_code == 429
