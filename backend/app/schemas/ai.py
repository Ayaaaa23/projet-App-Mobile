from typing import Literal

from pydantic import BaseModel, Field

from backend.app.models.enums import AdLanguage


class SlogansRequest(BaseModel):
    brand_id: int = Field(gt=0)
    language: AdLanguage
    tone: str | None = Field(default=None, min_length=1, max_length=80)
    count: int = Field(default=3, ge=1, le=10)


class ScriptRequest(BaseModel):
    brand_id: int = Field(gt=0)
    language: AdLanguage
    tone: str | None = Field(default=None, min_length=1, max_length=80)
    duration_seconds: Literal[15, 30, 60] = 30
    slogan: str | None = Field(default=None, min_length=1, max_length=500)


class GeneratedSlogans(BaseModel):
    slogans: list[str] = Field(min_length=1, max_length=10)


class GeneratedScript(BaseModel):
    slogan: str = Field(min_length=1, max_length=500)
    script: str = Field(min_length=1, max_length=10000)


class SlogansResponse(BaseModel):
    brand_id: int
    language: AdLanguage
    slogans: list[str]


class ScriptResponse(BaseModel):
    brand_id: int
    language: AdLanguage
    slogan: str
    script: str
