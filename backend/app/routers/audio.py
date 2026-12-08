import logging
import math
from pathlib import Path
from typing import Annotated, Callable
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.dependencies import get_current_user, get_db
from backend.app.models import Ad, Brand, User
from backend.app.models.enums import AdStatus
from backend.app.schemas.audio import AudioStatusResponse
from backend.app.services.audio_mixer import (
    AudioMixingError,
    find_ffmpeg,
    mix_voice_and_music,
    wav_duration_seconds,
)
from backend.app.services.huggingface_musicgen_service import (
    HuggingFaceMusicGenService,
)
from backend.app.services.music_service import MusicService, MusicServiceError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["audio"])

SessionFactory = Callable[[], Session]


def get_music_service() -> MusicService:
    return HuggingFaceMusicGenService(settings.musicgen_space_url)


def get_audio_storage_dir() -> Path:
    return settings.audio_storage_dir


def get_ffmpeg_executable() -> str | None:
    return find_ffmpeg(settings.ffmpeg_path)


def _music_prompt(brand: Brand, ad: Ad) -> str:
    context = ad.music_prompt or (
        f"Background music for a {brand.sector} business, "
        f"with a {brand.tone} mood and {ad.music_style or 'soft'} style."
    )
    return (
        "Instrumental background music only. No vocals, no singing, no lyrics, "
        "no speech. Keep it subtle under a spoken advertising voice. "
        f"{context}"
    )[:2000]


def _status_response(ad: Ad) -> AudioStatusResponse:
    audio_ready = bool(ad.audio_path and Path(ad.audio_path).is_file())
    return AudioStatusResponse(
        ad_id=ad.id,
        status=ad.status,
        audio_ready=audio_ready,
        error_message=ad.error_message,
    )


def _mark_failed(
    session_factory: SessionFactory,
    ad_id: int,
    detail: str,
) -> None:
    try:
        with session_factory() as session:
            ad = session.get(Ad, ad_id)
            if ad is not None:
                ad.status = AdStatus.FAILED
                ad.error_message = detail[:2000]
                session.commit()
    except Exception:
        logger.exception("Could not save failed audio status for ad %s", ad_id)


def _generate_audio_task(
    ad_id: int,
    user_id: int,
    prompt: str,
    duration_seconds: int,
    storage_dir: Path,
    ffmpeg_executable: str,
    music_service: MusicService,
    session_factory: SessionFactory,
) -> None:
    with session_factory() as session:
        ad = session.scalar(select(Ad).where(Ad.id == ad_id, Ad.user_id == user_id))
        if ad is None or not ad.voice_path:
            logger.error("Audio task cannot find voice input for ad %s", ad_id)
            _mark_failed(session_factory, ad_id, "Le fichier voix est introuvable.")
            return
        voice_path = Path(ad.voice_path)
        existing_music_path = Path(ad.music_path) if ad.music_path else None
        reuse_music = (
            ad.music_prompt == prompt
            and existing_music_path is not None
            and existing_music_path.is_file()
        )

    music_path = (
        existing_music_path
        if reuse_music and existing_music_path is not None
        else storage_dir / "music" / str(user_id) / f"ad-{ad_id}-{uuid4().hex}.wav"
    )
    output_path = storage_dir / "ads" / str(user_id) / f"ad-{ad_id}-{uuid4().hex}.mp3"

    try:
        if not reuse_music:
            music_bytes = music_service.generate_instrumental(prompt)
            music_path.parent.mkdir(parents=True, exist_ok=True)
            music_path.write_bytes(music_bytes)
            with session_factory() as session:
                ad = session.scalar(
                    select(Ad).where(Ad.id == ad_id, Ad.user_id == user_id)
                )
                if ad is None:
                    raise AudioMixingError("La publicité a été supprimée.")
                ad.music_path = str(music_path.resolve())
                ad.music_prompt = prompt
                session.commit()

        mix_voice_and_music(
            voice_path=voice_path,
            music_path=music_path,
            output_path=output_path,
            ffmpeg_executable=ffmpeg_executable,
            duration_seconds=duration_seconds,
        )
        with session_factory() as session:
            ad = session.scalar(
                select(Ad).where(Ad.id == ad_id, Ad.user_id == user_id)
            )
            if ad is None:
                raise AudioMixingError("La publicité a été supprimée.")
            ad.audio_path = str(output_path.resolve())
            ad.duration_seconds = duration_seconds
            ad.status = AdStatus.READY
            ad.error_message = None
            session.commit()
    except MusicServiceError as exc:
        logger.warning("MusicGen failed for ad %s: %s", ad_id, exc.detail)
        output_path.unlink(missing_ok=True)
        _mark_failed(session_factory, ad_id, exc.detail)
    except AudioMixingError as exc:
        logger.warning("Audio mix failed for ad %s: %s", ad_id, exc)
        output_path.unlink(missing_ok=True)
        _mark_failed(session_factory, ad_id, str(exc))
    except OSError:
        logger.exception("Audio files could not be stored for ad %s", ad_id)
        output_path.unlink(missing_ok=True)
        _mark_failed(
            session_factory,
            ad_id,
            "Impossible d'enregistrer les fichiers audio.",
        )
    except Exception:
        logger.exception("Unexpected audio generation failure for ad %s", ad_id)
        output_path.unlink(missing_ok=True)
        _mark_failed(
            session_factory,
            ad_id,
            "Une erreur interne est survenue pendant la génération audio.",
        )


@router.post(
    "/ads/{ad_id}/generate-audio",
    response_model=AudioStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_ad_audio(
    ad_id: int,
    background_tasks: BackgroundTasks,
    request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    music_service: Annotated[MusicService, Depends(get_music_service)],
    storage_dir: Annotated[Path, Depends(get_audio_storage_dir)],
    ffmpeg_executable: Annotated[str | None, Depends(get_ffmpeg_executable)],
) -> AudioStatusResponse:
    ad = db.scalar(select(Ad).where(Ad.id == ad_id, Ad.user_id == current_user.id))
    if ad is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Publicité introuvable.",
        )
    if ad.status is AdStatus.GENERATING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La génération audio est déjà en cours.",
        )
    if (
        ad.status is AdStatus.READY
        and ad.audio_path
        and Path(ad.audio_path).is_file()
    ):
        response.status_code = status.HTTP_200_OK
        return _status_response(ad)
    if not ad.voice_path or not Path(ad.voice_path).is_file():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Génère d'abord la voix de cette publicité.",
        )
    if ffmpeg_executable is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="FFmpeg est requis pour mixer la voix et la musique.",
        )
    brand = db.scalar(
        select(Brand).where(
            Brand.id == ad.brand_id,
            Brand.user_id == current_user.id,
        )
    )
    if brand is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Marque introuvable.",
        )

    try:
        voice_duration = wav_duration_seconds(Path(ad.voice_path))
    except AudioMixingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None

    duration_seconds = max(3, math.ceil(voice_duration + 2))
    prompt = _music_prompt(brand, ad)
    ad.status = AdStatus.GENERATING
    ad.error_message = None
    ad.audio_path = None
    ad.music_prompt = prompt
    db.commit()
    background_tasks.add_task(
        _generate_audio_task,
        ad.id,
        current_user.id,
        prompt,
        duration_seconds,
        storage_dir,
        ffmpeg_executable,
        music_service,
        request.app.state.session_factory,
    )
    return _status_response(ad)


@router.get(
    "/ads/{ad_id}/status",
    response_model=AudioStatusResponse,
)
def get_audio_status(
    ad_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AudioStatusResponse:
    ad = db.scalar(select(Ad).where(Ad.id == ad_id, Ad.user_id == current_user.id))
    if ad is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Publicité introuvable.",
        )
    return _status_response(ad)
