from pydantic import BaseModel, Field

from backend.app.models.enums import AdLanguage


class VoiceOptionResponse(BaseModel):
    id: str
    name: str
    gender: str | None
    language_code: str | None
    region_code: str | None
    accent: str | None
    description: str | None


class VoiceListResponse(BaseModel):
    language: AdLanguage
    voices: list[VoiceOptionResponse]
    note: str | None = None


class VoiceGenerationRequest(BaseModel):
    voice_id: str = Field(min_length=1, max_length=120)
    style: str | None = Field(default=None, max_length=500)
