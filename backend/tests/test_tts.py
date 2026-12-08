import base64
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import wave
from collections.abc import Generator

from fastapi.testclient import TestClient
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.main import create_app
from backend.app.models import Ad
from backend.app.models.enums import AdLanguage
from backend.app.routers.tts import get_audio_storage_dir, get_tts_service
from backend.app.services.gemini_tts_service import GeminiTTSService
from backend.app.services.tts_service import (
    TTSServiceError,
    VoiceOption,
    normalize_tts_script,
)


def wav_bytes() -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x00\x00" * 100)
    return buffer.getvalue()


class StubTTSService:
    def list_voices(self, language: AdLanguage) -> list[VoiceOption]:
        return [
            VoiceOption(
                id="Kore",
                name="Kore",
                gender="female",
                language_code="fr-FR" if language is AdLanguage.FR else "ar-DZ",
                region_code="DZ" if language is AdLanguage.DZ else "FR",
                accent="Algerian" if language is AdLanguage.DZ else "French",
                description="Voice for tests",
            )
        ]

    def synthesize(
        self,
        text: str,
        language: AdLanguage,
        voice_id: str,
        style: str | None = None,
    ) -> bytes:
        return wav_bytes()


@pytest.fixture
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    app = create_app(test_engine)
    app.state.test_engine = test_engine

    def override_get_db() -> Generator[Session, None, None]:
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_tts_service] = StubTTSService
    app.dependency_overrides[get_audio_storage_dir] = lambda: tmp_path

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    test_engine.dispose()


def register(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/auth/register",
        json={
            "username": "Merchant",
            "email": "tts@example.com",
            "password": "un-mot-de-passe-solide",
        },
    )
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_normalize_arabic_script_removes_diacritics_and_symbols() -> None:
    normalized = normalize_tts_script(
        "مَرْحَبًا 🎉\nبِكُمْ",
        AdLanguage.DZ,
    )

    assert normalized == "مرحبا بكم"
    with pytest.raises(TTSServiceError) as error:
        normalize_tts_script("مرحبا 15", AdLanguage.DZ)
    assert error.value.status_code == 422


def test_gemini_tts_uses_beta_model_and_returns_wav(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_audio = wav_bytes()

    class FakeInteractions:
        def create(self, **kwargs: object) -> SimpleNamespace:
            assert kwargs["model"] == "gemini-3.8-flash-tts"
            assert kwargs["response_format"] == {"type": "audio"}
            assert kwargs["input"][0]["content"][0]["text"] == "مرحبا بكم"
            style = kwargs["input"][0]["content"][0]["annotations"][0]["style"]
            assert "الدارجة الجزائرية" in style
            assert kwargs["generation_config"]["speech_config"] == [
                {"voice": "Kore"}
            ]
            return SimpleNamespace(
                output_audio=SimpleNamespace(
                    data=base64.b64encode(expected_audio).decode("ascii")
                )
            )

    class FakeClient:
        interactions = FakeInteractions()

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

    def create_client(**kwargs: object) -> FakeClient:
        assert kwargs["http_options"] == {"api_version": "v1beta"}
        return FakeClient()

    monkeypatch.setattr(
        "backend.app.services.gemini_tts_service.genai.Client",
        create_client,
    )
    service = GeminiTTSService(
        api_key=SecretStr("test-key-not-a-real-credential"),
        model="gemini-3.8-flash-tts",
    )

    result = service.synthesize(
        text="مَرْحَبًا 🎉 بِكُمْ",
        language=AdLanguage.DZ,
        voice_id="Kore",
    )

    assert result == expected_audio


def test_gemini_voice_catalog_filters_by_language_and_darija_region(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    voices = [
        SimpleNamespace(
            id="fr-voice",
            display_name="French voice",
            gender="female",
            language_code="fr-FR",
            region_code="FR",
            accent="French",
            description="French voice",
        ),
        SimpleNamespace(
            id="dz-voice",
            display_name="Algerian voice",
            gender="male",
            language_code="ar",
            region_code="DZ",
            accent="Algerian",
            description="Algerian Arabic",
        ),
        SimpleNamespace(
            id="en-voice",
            display_name="English voice",
            gender="male",
            language_code="en-US",
            region_code="US",
            accent="American",
            description="English voice",
        ),
    ]

    class FakeVoices:
        def list(self, **kwargs: object) -> SimpleNamespace:
            assert kwargs["type_"] == ["prebuilt"]
            return SimpleNamespace(voices=voices, next_page_token=None)

    class FakeClient:
        voices = FakeVoices()

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

    monkeypatch.setattr(
        "backend.app.services.gemini_tts_service.genai.Client",
        lambda **_: FakeClient(),
    )
    service = GeminiTTSService(
        api_key=SecretStr("test-key-not-a-real-credential"),
        model="gemini-3.8-flash-tts",
    )

    french_voices = service.list_voices(AdLanguage.FR)
    darija_voices = service.list_voices(AdLanguage.DZ)

    assert [voice.id for voice in french_voices] == ["fr-voice"]
    assert [voice.id for voice in darija_voices] == ["dz-voice"]
    assert darija_voices[0].gender == "male"


def test_voice_endpoint_generates_and_saves_owned_ad_audio(
    client: TestClient,
) -> None:
    headers = register(client)
    voice_list = client.get("/voices?language=dz", headers=headers)
    brand = client.post(
        "/brands",
        headers=headers,
        json={"name": "Café", "sector": "Restauration", "tone": "Chaleureux"},
    ).json()
    ad = client.post(
        "/ads",
        headers=headers,
        json={
            "brand_id": brand["id"],
            "language": "fr",
            "script": "Bonjour et bienvenue.",
        },
    ).json()

    response = client.post(
        f"/ads/{ad['id']}/generate-voice",
        headers=headers,
        json={"voice_id": "Kore"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.content == wav_bytes()
    assert voice_list.status_code == 200
    assert voice_list.json()["voices"][0]["gender"] == "female"
    assert "pas explicitement" in voice_list.json()["note"]
    stored_files = list(Path(client.app.dependency_overrides[get_audio_storage_dir]()).rglob("*.wav"))
    assert len(stored_files) == 1
    with Session(client.app.state.test_engine) as session:
        saved_ad = session.get(Ad, ad["id"])
        assert saved_ad is not None
        assert saved_ad.voice == "Kore"
        assert saved_ad.voice_path == str(stored_files[0].resolve())
