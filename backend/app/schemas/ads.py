from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.app.models.enums import AdLanguage, AdStatus


class AdCreate(BaseModel):
    brand_id: int = Field(gt=0)
    language: AdLanguage
    slogan: str | None = Field(default=None, max_length=500)
    script: str | None = Field(default=None, max_length=10000)
    voice: str | None = Field(default=None, max_length=120)
    music_style: str | None = Field(default=None, max_length=120)
    music_prompt: str | None = Field(default=None, max_length=2000)
    duration_seconds: int | None = Field(default=None, ge=1)


class AdUpdate(BaseModel):
    brand_id: int | None = Field(default=None, gt=0)
    language: AdLanguage | None = None
    slogan: str | None = Field(default=None, max_length=500)
    script: str | None = Field(default=None, max_length=10000)
    voice: str | None = Field(default=None, max_length=120)
    music_style: str | None = Field(default=None, max_length=120)
    music_prompt: str | None = Field(default=None, max_length=2000)
    duration_seconds: int | None = Field(default=None, ge=1)


class AdResponse(BaseModel):
    id: int
    user_id: int
    brand_id: int
    language: AdLanguage
    slogan: str | None
    script: str | None
    voice: str | None
    music_style: str | None
    music_prompt: str | None
    duration_seconds: int | None
    status: AdStatus
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
