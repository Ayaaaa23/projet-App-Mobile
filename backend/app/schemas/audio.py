from pydantic import BaseModel

from backend.app.models.enums import AdStatus


class AudioStatusResponse(BaseModel):
    ad_id: int
    status: AdStatus
    audio_ready: bool
    error_message: str | None = None
