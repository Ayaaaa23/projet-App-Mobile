from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class BrandCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    sector: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    target: str | None = Field(default=None, max_length=500)
    tone: str = Field(min_length=1, max_length=80)


class BrandUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    sector: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    target: str | None = Field(default=None, max_length=500)
    tone: str | None = Field(default=None, min_length=1, max_length=80)


class BrandResponse(BaseModel):
    id: int
    user_id: int
    name: str
    sector: str
    description: str | None
    target: str | None
    tone: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
