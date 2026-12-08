from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.dependencies import get_current_user, get_db
from backend.app.models import Ad, Brand, User
from backend.app.schemas.ads import AdCreate, AdResponse, AdUpdate
from backend.app.schemas.common import PageResponse

router = APIRouter(prefix="/ads", tags=["ads"])


def get_owned_ad(db: Session, ad_id: int, user_id: int) -> Ad:
    ad = db.scalar(select(Ad).where(Ad.id == ad_id, Ad.user_id == user_id))
    if ad is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Publicité introuvable.",
        )
    return ad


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


@router.post("", response_model=AdResponse, status_code=status.HTTP_201_CREATED)
def create_ad(
    request: AdCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Ad:
    get_owned_brand(db, request.brand_id, current_user.id)
    ad = Ad(
        user_id=current_user.id,
        **request.model_dump(),
    )
    db.add(ad)
    db.commit()
    db.refresh(ad)
    return ad


@router.get("", response_model=PageResponse[AdResponse])
def list_ads(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PageResponse[AdResponse]:
    filters = Ad.user_id == current_user.id
    total = db.scalar(select(func.count()).select_from(Ad).where(filters)) or 0
    ads = db.scalars(
        select(Ad)
        .where(filters)
        .order_by(Ad.created_at.desc(), Ad.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageResponse(
        items=ads,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{ad_id}", response_model=AdResponse)
def read_ad(
    ad_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Ad:
    return get_owned_ad(db, ad_id, current_user.id)


@router.patch("/{ad_id}", response_model=AdResponse)
def update_ad(
    ad_id: int,
    request: AdUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Ad:
    ad = get_owned_ad(db, ad_id, current_user.id)
    updates = request.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Au moins un champ doit être fourni.",
        )
    if any(
        updates[field] is None
        for field in ("brand_id", "language")
        if field in updates
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="La marque et la langue ne peuvent pas être nulles.",
        )
    if "brand_id" in updates:
        get_owned_brand(db, updates["brand_id"], current_user.id)
    for field, value in updates.items():
        setattr(ad, field, value)
    db.commit()
    db.refresh(ad)
    return ad


@router.delete("/{ad_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ad(
    ad_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    ad = get_owned_ad(db, ad_id, current_user.id)
    db.delete(ad)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
