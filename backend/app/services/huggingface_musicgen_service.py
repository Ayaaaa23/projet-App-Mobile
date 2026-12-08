import json
import logging
from collections.abc import Iterable
from io import BytesIO
from urllib.parse import urljoin, urlparse
import wave

import httpx2

from backend.app.services.music_service import MusicServiceError

logger = logging.getLogger(__name__)


class HuggingFaceMusicGenService:
    def __init__(self, space_url: str) -> None:
        self.space_url = space_url.rstrip("/") + "/"

    def generate_instrumental(self, prompt: str) -> bytes:
        try:
            with httpx2.Client(timeout=300.0, follow_redirects=True) as client:
                submit_response = client.post(
                    urljoin(self.space_url, "gradio_api/call/predict_batched"),
                    json={"data": [prompt, None]},
                )
                if submit_response.status_code >= 400:
                    self._raise_for_status(submit_response.status_code)
                submit_payload = submit_response.json()
                event_id = (
                    submit_payload.get("event_id")
                    if isinstance(submit_payload, dict)
                    else None
                )
                if not isinstance(event_id, str) or not event_id:
                    raise MusicServiceError(
                        502,
                        "MusicGen n'a pas confirmé la génération de la musique.",
                    )

                with client.stream(
                    "GET",
                    urljoin(
                        self.space_url,
                        f"gradio_api/call/predict_batched/{event_id}",
                    ),
                ) as event_response:
                    if event_response.status_code >= 400:
                        self._raise_for_status(event_response.status_code)
                    result = self._read_completion(event_response.iter_lines())

                audio_url = self._get_audio_url(result)
                self._validate_audio_host(audio_url)
                audio_response = client.get(audio_url)
                if audio_response.status_code >= 400:
                    self._raise_for_status(audio_response.status_code)
                audio = audio_response.content
        except MusicServiceError:
            raise
        except httpx2.HTTPError:
            logger.warning("MusicGen request failed due to a network error")
            raise MusicServiceError(
                503,
                "Impossible de joindre MusicGen pour le moment. Réessaie plus tard.",
            ) from None
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            logger.warning("MusicGen returned an invalid response")
            raise MusicServiceError(
                502,
                "MusicGen a renvoyé une réponse audio invalide.",
            ) from None

        try:
            with wave.open(BytesIO(audio), "rb") as generated_audio:
                if generated_audio.getnframes() <= 0:
                    raise wave.Error("empty audio")
        except (wave.Error, EOFError):
            raise MusicServiceError(
                502,
                "MusicGen n'a pas renvoyé un fichier WAV valide.",
            ) from None
        return audio

    @staticmethod
    def _read_completion(lines: Iterable[str | bytes]) -> object:
        event_name = ""
        for raw_line in lines:
            line = raw_line.decode("utf-8") if isinstance(raw_line, bytes) else raw_line
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                if event_name == "error":
                    error_text = line[5:].strip().lower()
                    if "quota" in error_text or "zerogpu" in error_text:
                        raise MusicServiceError(
                            429,
                            "Le quota gratuit de MusicGen est atteint. Réessaie demain.",
                        )
                    raise MusicServiceError(
                        503,
                        "MusicGen n'a pas pu générer la musique. Réessaie plus tard.",
                    )
                if event_name == "complete":
                    return json.loads(line[5:].strip())
        raise MusicServiceError(
            502,
            "MusicGen n'a pas terminé la génération de la musique.",
        )

    @staticmethod
    def _get_audio_url(result: object) -> str:
        if isinstance(result, dict):
            result = result.get("data")
        if isinstance(result, list) and result and isinstance(result[0], list):
            result = result[0]
        if not isinstance(result, list) or not result or not isinstance(result[0], dict):
            raise MusicServiceError(502, "MusicGen n'a renvoyé aucun fichier audio.")

        audio_file = result[0]
        audio_url = audio_file.get("url")
        if not isinstance(audio_url, str) or not audio_url:
            audio_path = audio_file.get("path")
            if not isinstance(audio_path, str) or not audio_path:
                raise MusicServiceError(
                    502,
                    "MusicGen n'a renvoyé aucun fichier audio.",
                )
            audio_url = f"gradio_api/file={audio_path}"
        return audio_url

    def _validate_audio_host(self, audio_url: str) -> None:
        parsed_url = urlparse(urljoin(self.space_url, audio_url))
        space_host = urlparse(self.space_url).hostname
        if (
            parsed_url.scheme != "https"
            or parsed_url.hostname != space_host
            or parsed_url.port is not None
        ):
            raise MusicServiceError(
                502,
                "MusicGen a renvoyé une adresse de fichier invalide.",
            )

    @staticmethod
    def _raise_for_status(status_code: int) -> None:
        if status_code == 429:
            raise MusicServiceError(
                429,
                "Le quota gratuit de MusicGen est atteint. Réessaie demain.",
            )
        if status_code >= 500:
            raise MusicServiceError(
                503,
                "MusicGen est temporairement indisponible. Réessaie plus tard.",
            )
        raise MusicServiceError(
            502,
            "MusicGen a refusé la demande. Vérifie le service puis réessaie.",
        )
