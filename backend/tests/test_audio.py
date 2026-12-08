from collections.abc import Generator
from io import BytesIO
from pathlib import Path
import wave

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.main import create_app
from backend.app.models import Ad
from backend.app.models.enums import AdStatus
from backend.app.routers.audio import (
    get_audio_storage_dir,
    get_ffmpeg_executable,
    get_music_service,
)
from backend.app.services.huggingface_musicgen_service import (
    HuggingFaceMusicGenService,
)


def wav_bytes() -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as audio_file:
        audio_file.setnchannels(1)
        audio_file.setsampwidth(2)
        audio_file.setframerate(24000)
        audio_file.writeframes(b"\x00\x00" * 2400)
    return buffer.getvalue()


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
    app.dependency_overrides[get_audio_storage_dir] = lambda: tmp_path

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


def create_ad_with_voice(
    client: TestClient,
    headers: dict[str, str],
    voice_path: Path,
) -> int:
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
            "music_style": "acoustique",
            "script": "Bonjour et bienvenue.",
        },
    ).json()
    with Session(client.app.state.test_engine) as session:
        saved_ad = session.get(Ad, ad["id"])
        assert saved_ad is not None
        saved_ad.voice_path = str(voice_path.resolve())
        session.commit()
    return ad["id"]


def test_audio_generation_runs_in_background_and_reuses_ready_result(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    voice_path = tmp_path / "voice.wav"
    voice_path.write_bytes(wav_bytes())
    headers = register(client, "audio@example.com")
    ad_id = create_ad_with_voice(client, headers, voice_path)

    class StubMusicService:
        calls = 0

        def generate_instrumental(self, prompt: str) -> bytes:
            self.calls += 1
            assert "Instrumental background music only" in prompt
            assert "No vocals" in prompt
            assert "Restauration" in prompt
            return wav_bytes()

    music_service = StubMusicService()

    def fake_mix(**kwargs: object) -> None:
        output_path = kwargs["output_path"]
        assert isinstance(output_path, Path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"test-mp3")

    monkeypatch.setattr(
        "backend.app.routers.audio.mix_voice_and_music",
        fake_mix,
    )
    client.app.dependency_overrides[get_music_service] = lambda: music_service
    client.app.dependency_overrides[get_ffmpeg_executable] = lambda: "ffmpeg"

    response = client.post(
        f"/ads/{ad_id}/generate-audio",
        headers=headers,
    )
    status_response = client.get(
        f"/ads/{ad_id}/status",
        headers=headers,
    )

    assert response.status_code == 202
    assert response.json()["status"] == AdStatus.GENERATING.value
    assert status_response.status_code == 200
    assert status_response.json()["status"] == AdStatus.READY.value
    assert status_response.json()["audio_ready"] is True
    assert music_service.calls == 1

    repeated = client.post(
        f"/ads/{ad_id}/generate-audio",
        headers=headers,
    )
    assert repeated.status_code == 200
    assert repeated.json()["audio_ready"] is True
    assert music_service.calls == 1


def test_audio_generation_requires_ffmpeg_and_voice(
    client: TestClient,
    tmp_path: Path,
) -> None:
    headers = register(client, "audio-preflight@example.com")
    brand = client.post(
        "/brands",
        headers=headers,
        json={"name": "Café", "sector": "Restauration", "tone": "Chaleureux"},
    ).json()
    ad = client.post(
        "/ads",
        headers=headers,
        json={"brand_id": brand["id"], "language": "fr"},
    ).json()

    no_voice = client.post(
        f"/ads/{ad['id']}/generate-audio",
        headers=headers,
    )
    assert no_voice.status_code == 422

    voice_path = tmp_path / "voice.wav"
    voice_path.write_bytes(wav_bytes())
    with Session(client.app.state.test_engine) as session:
        saved_ad = session.get(Ad, ad["id"])
        assert saved_ad is not None
        saved_ad.voice_path = str(voice_path.resolve())
        session.commit()

    client.app.dependency_overrides[get_ffmpeg_executable] = lambda: None
    no_ffmpeg = client.post(
        f"/ads/{ad['id']}/generate-audio",
        headers=headers,
    )
    assert no_ffmpeg.status_code == 503
    assert "FFmpeg" in no_ffmpeg.json()["detail"]


def test_musicgen_service_uses_published_batched_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    generated_wav = wav_bytes()

    class FakeResponse:
        status_code = 200
        content = generated_wav

        def __init__(self, payload: object = None, lines: list[str] | None = None):
            self.payload = payload
            self.lines = lines or []

        def json(self) -> object:
            return self.payload

        def iter_lines(self) -> list[str]:
            return self.lines

    class FakeStream:
        def __enter__(self) -> FakeResponse:
            return FakeResponse(
                lines=[
                    "event: complete",
                    'data: [{"url":"/gradio_api/file=/tmp/music.wav"}]',
                ]
            )

        def __exit__(self, *_: object) -> None:
            return None

    class FakeClient:
        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, url: str, json: dict[str, object]) -> FakeResponse:
            assert url.endswith("/gradio_api/call/predict_batched")
            assert json["data"] == ["instrumental, no vocals", None]
            return FakeResponse(payload={"event_id": "test-event"})

        def stream(self, method: str, url: str) -> FakeStream:
            assert method == "GET"
            assert url.endswith("/gradio_api/call/predict_batched/test-event")
            return FakeStream()

        def get(self, url: str) -> FakeResponse:
            assert url.endswith("/gradio_api/file=/tmp/music.wav")
            return FakeResponse()

    monkeypatch.setattr(
        "backend.app.services.huggingface_musicgen_service.httpx2.Client",
        lambda **_: FakeClient(),
    )

    service = HuggingFaceMusicGenService(
        "https://facebook-musicgen.hf.space",
    )
    result = service.generate_instrumental("instrumental, no vocals")

    assert result == generated_wav
