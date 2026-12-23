"""Settings, read from the environment or a local .env file."""

from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
    ):
        """Let keys in .env beat keys left over in the terminal.

        Only a local copy has a .env, so a hosted server is unaffected. Other
        settings keep the usual order, so MOCK=1 on the command line still works.
        """

        def local_keys() -> dict:
            return {k: v for k, v in dotenv_settings().items() if k.endswith("_api_key")}

        return init_settings, local_keys, env_settings, dotenv_settings, file_secret_settings

    mock: bool = False
    log_level: str = "INFO"

    first_model_provider: Literal["gemini", "groq"] = "gemini"

    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    gemini_thinking_level: str = "minimal"

    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "openai/gpt-oss-120b"
    groq_reasoning_effort: str = "low"

    deepgram_api_key: SecretStr = SecretStr("")
    deepgram_stt_model: str = "nova-3"
    deepgram_language: str = "en-AU"
    deepgram_margaret_voice: str = "aura-2-pandora-en"
    deepgram_margaret_speed: float = 0.9
    deepgram_system_voice: str = "aura-2-hyperion-en"
    deepgram_mip_opt_out: bool = True

    # Per attempt. Each call gets at most one retry.
    model_timeout_s: float = 8
    speech_timeout_s: float = 10

    session_ttl_minutes: float = 60
    max_sessions: int = 200
    max_audio_mb: float = 10

    def missing_keys(self) -> list[str]:
        if self.mock:
            return []
        missing = []
        if not (self.gemini_api_key.get_secret_value() or self.groq_api_key.get_secret_value()):
            missing.append("GEMINI_API_KEY")
        if not self.deepgram_api_key.get_secret_value():
            missing.append("DEEPGRAM_API_KEY")
        return missing
