"""Settings, read from the environment or a local .env file."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mock: bool = False
    log_level: str = "INFO"

    session_ttl_minutes: float = 60
    max_sessions: int = 200
    max_audio_mb: float = 10
