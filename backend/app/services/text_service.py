from dataclasses import dataclass
from typing import Protocol

from backend.app.models.enums import AdLanguage


@dataclass(frozen=True)
class BrandBrief:
    name: str
    sector: str
    description: str | None
    target: str | None


@dataclass(frozen=True)
class ScriptContent:
    slogan: str
    script: str


class TextServiceError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class TextService(Protocol):
    def generate_slogans(
        self,
        brand: BrandBrief,
        language: AdLanguage,
        tone: str,
        count: int,
    ) -> list[str]: ...

    def generate_script(
        self,
        brand: BrandBrief,
        language: AdLanguage,
        tone: str,
        duration_seconds: int,
        slogan: str | None,
    ) -> ScriptContent: ...
