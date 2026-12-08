from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.security import decode_access_token
from backend.app.models import RevokedToken, User

bearer_scheme = HTTPBearer(auto_error=False)


def authentication_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentification invalide ou expirée.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_token_payload(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
    ],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    if credentials is None:
        raise authentication_error()

    try:
        payload = decode_access_token(credentials.credentials)
    except JWTError:
        raise authentication_error() from None

    subject = payload.get("sub")
    token_id = payload.get("jti")
    expires_at = payload.get("exp")
    if (
        not isinstance(subject, str)
        or not subject.isdecimal()
        or not isinstance(token_id, str)
        or not token_id
        or isinstance(expires_at, bool)
        or not isinstance(expires_at, (int, float))
    ):
        raise authentication_error()

    revoked_token = db.scalar(
        select(RevokedToken).where(RevokedToken.token_jti == token_id)
    )
    if revoked_token is not None:
        raise authentication_error()

    return payload


def get_current_user(
    payload: Annotated[dict[str, object], Depends(get_token_payload)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    user_id = int(payload["sub"])
    user = db.get(User, user_id)
    if user is None:
        raise authentication_error()
    return user
