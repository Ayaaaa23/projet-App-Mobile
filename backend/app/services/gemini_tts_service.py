import base64
from io import BytesIO
import logging
import wave

from google import genai
from google.genai.errors import APIError
import httpx2
from pydantic import SecretStr

from backend.app.models.enums import AdLanguage
from backend.app.services.tts_service import (
    TTSServiceError,
    VoiceOption,
    normalize_tts_script,
)

logger = logging.getLogger(__name__)

_LANGUAGE_STYLES = {
    AdLanguage.FR: "Parle en français naturel, avec une diction claire et chaleureuse.",
    AdLanguage.EN: "Speak in natural English with clear, warm advertising delivery.",
    AdLanguage.AR: "اقرأ النص بالعربية الفصحى الواضحة وبنطق طبيعي.",
    AdLanguage.DZ: (
        "تحدث بالدارجة الجزائرية المحكية بلكنة جزائرية طبيعية، وليس بالفصحى "
        "ولا بلهجة مغاربية أخرى."
    ),
}


def _raise_provider_error(error: APIError) -> None:
    logger.warning("Gemini TTS request failed with HTTP status %s", error.code)
    if error.code == 429:
        raise TTSServiceError(
            429,
            "Quota ou limite de débit Gemini TTS atteint. Réessaie plus tard.",
        ) from None
    if error.code in (401, 403):
        raise TTSServiceError(
            502,
            "Gemini TTS a refusé la clé ou le projet. Vérifie la configuration Gemini.",
        ) from None
    if error.code == 402:
        raise TTSServiceError(
            502,
            "Le compte Gemini nécessite une vérification de facturation ou de crédit.",
        ) from None
    if error.code >= 500:
        raise TTSServiceError(
            503,
            "Le service Gemini TTS est temporairement indisponible.",
        ) from None
    raise TTSServiceError(
        502,
        "Gemini TTS n'a pas pu traiter la demande.",
    ) from None


class GeminiTTSService:
    def __init__(self, api_key: SecretStr | None, model: str) -> None:
        self._api_key = api_key
        self._model = model

    def list_voices(self, language: AdLanguage) -> list[VoiceOption]:
        client = self._create_client()
        try:
            with client:
                voices = []
                page_token = None
                while True:
                    response = client.voices.list(
                        type_=["prebuilt"],
                        page_size=1000,
                        page_token=page_token,
                    )
                    for voice in response.voices or []:
                        option = self._to_voice_option(voice)
                        if option is not None and self._matches_language(
                            option, language
                        ):
                            voices.append(option)
                    page_token = response.next_page_token
                    if not page_token:
                        break
                return voices
        except APIError as exc:
            _raise_provider_error(exc)
        except httpx2.HTTPError:
            logger.warning("Gemini voice catalog request failed due to a network error")
            raise TTSServiceError(
                503,
                "Impossible de joindre le catalogue vocal Gemini pour le moment.",
            ) from None

    def synthesize(
        self,
        text: str,
        language: AdLanguage,
        voice_id: str,
        style: str | None = None,
    ) -> bytes:
        normalized_text = normalize_tts_script(text, language)
        style_instruction = _LANGUAGE_STYLES[language]
        if style and style.strip():
            style_instruction = f"{style_instruction} {style.strip()}"

        client = self._create_client()
        try:
            with client:
                interaction = client.interactions.create(
                    model=self._model,
                    input=[
                        {
                            "type": "user_input",
                            "content": [
                                {
                                    "type": "text",
                                    "text": normalized_text,
                                    "annotations": [
                                        {
                                            "type": "speech_metadata",
                                            "style": style_instruction,
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                    response_format={"type": "audio"},
                    generation_config={
                        "speech_config": [{"voice": voice_id}],
                    },
                )
        except APIError as exc:
            _raise_provider_error(exc)
        except httpx2.HTTPError:
            logger.warning("Gemini TTS request failed due to a network error")
            raise TTSServiceError(
                503,
                "Impossible de joindre Gemini TTS pour le moment. Réessaie plus tard.",
            ) from None

        audio = interaction.output_audio
        if audio is None or not audio.data:
            raise TTSServiceError(502, "Gemini TTS a renvoyé un audio vide.")
        try:
            audio_bytes = base64.b64decode(audio.data, validate=True)
            with wave.open(BytesIO(audio_bytes), "rb") as wave_file:
                if (
                    wave_file.getnchannels() < 1
                    or wave_file.getframerate() < 1
                    or wave_file.getnframes() < 1
                ):
                    raise TTSServiceError(502, "Gemini TTS a renvoyé un WAV invalide.")
        except (EOFError, ValueError, wave.Error) as exc:
            raise TTSServiceError(502, "Gemini TTS a renvoyé un WAV invalide.") from exc
        return audio_bytes

    def _create_client(self) -> genai.Client:
        if self._api_key is None or not self._api_key.get_secret_value().strip():
            raise TTSServiceError(
                503,
                "Le service Gemini n'est pas configuré. Ajoute GEMINI_API_KEY au fichier backend/.env.",
            )
        return genai.Client(
            api_key=self._api_key.get_secret_value(),
            http_options={"api_version": "v1beta"},
        )

    @staticmethod
    def _to_voice_option(voice: object) -> VoiceOption | None:
        voice_id = getattr(voice, "id", None)
        if not isinstance(voice_id, str) or not voice_id:
            return None
        return VoiceOption(
            id=voice_id,
            name=getattr(voice, "display_name", None) or voice_id,
            gender=getattr(voice, "gender", None),
            language_code=getattr(voice, "language_code", None),
            region_code=getattr(voice, "region_code", None),
            accent=getattr(voice, "accent", None),
            description=getattr(voice, "description", None),
        )

    @staticmethod
    def _matches_language(voice: VoiceOption, language: AdLanguage) -> bool:
        language_code = (voice.language_code or "").casefold()
        region_code = (voice.region_code or "").casefold()
        accent = (voice.accent or "").casefold()
        if language is AdLanguage.DZ:
            return (
                language_code.startswith("ar-dz")
                or region_code == "dz"
                or "alger" in accent
            )
        return language_code == language.value or language_code.startswith(
            f"{language.value}-"
        )
