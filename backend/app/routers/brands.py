from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.dependencies import get_current_user, get_db
from backend.app.models import Brand, User
from backend.app.schemas.brands import BrandCreate, BrandResponse, BrandUpdate
from backend.app.schemas.common import PageResponse

router = APIRouter(prefix="/brands", tags=["brands"])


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


@router.post(
    "",
    response_model=BrandResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_brand(
    request: BrandCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Brand:
    brand = Brand(user_id=current_user.id, **request.model_dump())
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return brand


@router.get("", response_model=PageResponse[BrandResponse])
def list_brands(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PageResponse[BrandResponse]:
    filters = Brand.user_id == current_user.id
    total = db.scalar(select(func.count()).select_from(Brand).where(filters)) or 0
    brands = db.scalars(
        select(Brand)
        .where(filters)
        .order_by(Brand.created_at.desc(), Brand.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageResponse(
        items=brands,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{brand_id}", response_model=BrandResponse)
def read_brand(
    brand_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Brand:
    return get_owned_brand(db, brand_id, current_user.id)


@router.patch("/{brand_id}", response_model=BrandResponse)
def update_brand(
    brand_id: int,
    request: BrandUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Brand:
    brand = get_owned_brand(db, brand_id, current_user.id)
    updates = request.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Au moins un champ doit être fourni.",
        )
    if any(
        updates[field] is None
        for field in ("name", "sector", "tone")
        if field in updates
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Le nom, le secteur et le ton ne peuvent pas être nuls.",
        )
    for field, value in updates.items():
        setattr(brand, field, value)
    db.commit()
    db.refresh(brand)
    return brand


@router.delete("/{brand_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_brand(
    brand_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    brand = get_owned_brand(db, brand_id, current_user.id)
    db.delete(brand)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
