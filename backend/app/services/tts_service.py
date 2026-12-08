from dataclasses import dataclass
import re
import unicodedata
from typing import Protocol

from backend.app.models.enums import AdLanguage

_ARABIC_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")


@dataclass(frozen=True)
class VoiceOption:
    id: str
    name: str
    gender: str | None
    language_code: str | None
    region_code: str | None
    accent: str | None
    description: str | None


class TTSServiceError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class TTSService(Protocol):
    def list_voices(self, language: AdLanguage) -> list[VoiceOption]: ...

    def synthesize(
        self,
        text: str,
        language: AdLanguage,
        voice_id: str,
        style: str | None = None,
    ) -> bytes: ...


def normalize_tts_script(text: str, language: AdLanguage) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    normalized = _ARABIC_DIACRITICS.sub("", normalized).replace("\u0640", "")
    normalized = "".join(
        character
        for character in normalized
        if unicodedata.category(character) != "Cf"
        and not unicodedata.category(character).startswith("S")
    )
    normalized = re.sub(r"\s+", " ", normalized).strip()

    if language in (AdLanguage.AR, AdLanguage.DZ) and any(
        unicodedata.category(character) == "Nd" for character in normalized
    ):
        raise TTSServiceError(
            422,
            "En arabe et en darija, écris les nombres en toutes lettres avant la synthèse.",
        )
    if not normalized:
        raise TTSServiceError(422, "Le script est vide après normalisation.")
    return normalized
