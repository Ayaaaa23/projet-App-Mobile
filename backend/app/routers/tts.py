from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.dependencies import get_current_user, get_db
from backend.app.models import Ad, User
from backend.app.models.enums import AdLanguage
from backend.app.schemas.tts import (
    VoiceGenerationRequest,
    VoiceListResponse,
    VoiceOptionResponse,
)
from backend.app.services.gemini_tts_service import GeminiTTSService
from backend.app.services.tts_service import (
    TTSService,
    TTSServiceError,
    VoiceOption,
)

router = APIRouter(tags=["tts"])


def get_tts_service() -> TTSService:
    return GeminiTTSService(
        api_key=settings.gemini_api_key,
        model=settings.gemini_tts_model,
    )


def get_audio_storage_dir() -> Path:
    return settings.audio_storage_dir


def _to_voice_response(voice: VoiceOption) -> VoiceOptionResponse:
    return VoiceOptionResponse(
        id=voice.id,
        name=voice.name,
        gender=voice.gender,
        language_code=voice.language_code,
        region_code=voice.region_code,
        accent=voice.accent,
        description=voice.description,
    )


@router.get("/voices", response_model=VoiceListResponse)
def list_voices(
    language: AdLanguage,
    _: Annotated[User, Depends(get_current_user)],
    tts_service: Annotated[TTSService, Depends(get_tts_service)],
) -> VoiceListResponse:
    try:
        voices = tts_service.list_voices(language)
    except TTSServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    note = None
    if language is AdLanguage.DZ:
        note = (
            "Gemini ne répertorie pas explicitement la darija algérienne parmi "
            "ses langues TTS; la qualité de l'accent doit être validée à l'écoute."
        )
    return VoiceListResponse(
        language=language,
        voices=[_to_voice_response(voice) for voice in voices],
        note=note,
    )


@router.post(
    "/ads/{ad_id}/generate-voice",
    response_class=FileResponse,
    responses={200: {"content": {"audio/wav": {}}}},
)
def generate_ad_voice(
    ad_id: int,
    request: VoiceGenerationRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    tts_service: Annotated[TTSService, Depends(get_tts_service)],
    storage_dir: Annotated[Path, Depends(get_audio_storage_dir)],
) -> Response:
    ad = db.scalar(
        select(Ad).where(Ad.id == ad_id, Ad.user_id == current_user.id)
    )
    if ad is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Publicité introuvable.",
        )
    if not ad.script:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="La publicité ne contient aucun script à lire.",
        )

    try:
        audio_bytes = tts_service.synthesize(
            text=ad.script,
            language=ad.language,
            voice_id=request.voice_id,
            style=request.style,
        )
    except TTSServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None

    voice_dir = storage_dir / "voices" / str(current_user.id)
    voice_path = voice_dir / f"ad-{ad.id}-{uuid4().hex}.wav"
    try:
        voice_dir.mkdir(parents=True, exist_ok=True)
        voice_path.write_bytes(audio_bytes)
    except OSError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Impossible d'enregistrer le fichier audio.",
        ) from None

    ad.voice = request.voice_id
    ad.voice_path = str(voice_path.resolve())
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        voice_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Impossible d'enregistrer la voix sur la publicité.",
        ) from None

    return FileResponse(
        path=voice_path,
        media_type="audio/wav",
        filename=f"ad-{ad.id}-voice.wav",
    )
