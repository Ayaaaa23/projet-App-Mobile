from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.database import create_tables
from backend.app.models import Ad, AdLanguage, AdStatus, Brand, RevokedToken, User


@pytest.fixture
def db_session():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    create_tables(test_engine)

    with Session(test_engine) as session:
        yield session

    test_engine.dispose()


def test_database_creates_expected_tables(db_session: Session) -> None:
    table_names = inspect(db_session.get_bind()).get_table_names()

    assert set(table_names) == {"users", "brands", "ads", "revoked_tokens"}


def test_models_persist_relations_and_defaults(db_session: Session) -> None:
    user = User(
        email="merchant@example.com",
        username="merchant",
        password_hash="hashed-password",
    )
    brand = Brand(
        user=user,
        name="Café du Centre",
        sector="Restauration",
        description="Café et pâtisseries",
        target=None,
        tone="Chaleureux",
    )
    ad = Ad(
        user=user,
        brand=brand,
        language=AdLanguage.DZ,
        duration_seconds=30,
    )
    revoked_token = RevokedToken(
        user=user,
        token_jti="token-id-123",
        expires_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
    )
    db_session.add(user)
    db_session.commit()

    assert user.id is not None
    assert brand.user_id == user.id
    assert ad.status is AdStatus.DRAFT
    assert ad.language is AdLanguage.DZ
    assert revoked_token.user_id == user.id
    assert user.created_at is not None


def test_user_email_must_be_unique(db_session: Session) -> None:
    db_session.add_all(
        [
            User(
                email="same@example.com",
                username="first",
                password_hash="hash-one",
            ),
            User(
                email="same@example.com",
                username="second",
                password_hash="hash-two",
            ),
        ]
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
