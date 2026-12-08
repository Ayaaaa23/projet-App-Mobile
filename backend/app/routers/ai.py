from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.dependencies import get_current_user, get_db
from backend.app.models import Brand, User
from backend.app.schemas.ai import (
    ScriptRequest,
    ScriptResponse,
    SlogansRequest,
    SlogansResponse,
)
from backend.app.services.gemini_text_service import GeminiTextService
from backend.app.services.text_service import (
    BrandBrief,
    TextService,
    TextServiceError,
)

router = APIRouter(prefix="/ai", tags=["ai"])


def get_text_service() -> TextService:
    return GeminiTextService(
        api_key=settings.gemini_api_key,
        model=settings.gemini_text_model,
    )


def get_owned_brand(db: Session, brand_id: int, user_id: int) -> Brand:
    brand = db.scalar(
        select(Brand).where(Brand.id == brand_id, Brand.user_id == user_id)
    )
    if brand is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Marque introuvable.",
        )
    return brand


def to_brand_brief(brand: Brand) -> BrandBrief:
    return BrandBrief(
        name=brand.name,
        sector=brand.sector,
        description=brand.description,
        target=brand.target,
    )


@router.post("/slogans", response_model=SlogansResponse)
def generate_slogans(
    request: SlogansRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    text_service: Annotated[TextService, Depends(get_text_service)],
) -> SlogansResponse:
    brand = get_owned_brand(db, request.brand_id, current_user.id)
    try:
        slogans = text_service.generate_slogans(
            brand=to_brand_brief(brand),
            language=request.language,
            tone=request.tone or brand.tone,
            count=request.count,
        )
    except TextServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    return SlogansResponse(
        brand_id=brand.id,
        language=request.language,
        slogans=slogans,
    )


@router.post("/script", response_model=ScriptResponse)
def generate_script(
    request: ScriptRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    text_service: Annotated[TextService, Depends(get_text_service)],
) -> ScriptResponse:
    brand = get_owned_brand(db, request.brand_id, current_user.id)
    try:
        content = text_service.generate_script(
            brand=to_brand_brief(brand),
            language=request.language,
            tone=request.tone or brand.tone,
            duration_seconds=request.duration_seconds,
            slogan=request.slogan,
        )
    except TextServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    return ScriptResponse(
        brand_id=brand.id,
        language=request.language,
        slogan=content.slogan,
        script=content.script,
    )
