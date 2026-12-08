from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AdMuse API"
    app_version: str = "0.1.0"
    environment: str = "development"
    database_url: str = "sqlite:///./admuse.db"
    cors_origins: str = "http://localhost:8080,http://127.0.0.1:8080"
    jwt_secret_key: SecretStr
    jwt_access_token_minutes: int = 60
    gemini_api_key: SecretStr | None = None
    gemini_text_model: str = "gemini-3.5-flash-lite"
    gemini_tts_model: str = "gemini-3.8-flash-tts"
    audio_storage_dir: Path = Path(__file__).resolve().parents[2] / "storage"
    musicgen_space_url: str = "https://facebook-musicgen.hf.space"
    ffmpeg_path: str = "ffmpeg"

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret_key(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")
        return value

    @field_validator("jwt_access_token_minutes")
    @classmethod
    def validate_jwt_access_token_minutes(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("JWT_ACCESS_TOKEN_MINUTES must be positive")
        return value

    @property
    def allowed_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]


settings = Settings()
