"""Settings, read from the environment or a local .env file."""

from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, DotEnvSettingsSource, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
    ):
        """Let keys in .env beat keys left over in the terminal.

        A key listed there but left blank is off, and wins too. Otherwise a key
        from somewhere else would be used, and billed, without anyone noticing.
        Only a local copy has a .env, so a hosted server is unaffected. Other
        settings keep the usual order, so MOCK=1 on the command line still works.
        """
        with_blanks = DotEnvSettingsSource(
            settings_cls, env_file=dotenv_settings.env_file, env_ignore_empty=False
        )

        def local_keys() -> dict:
            return {k: v for k, v in with_blanks().items() if k.endswith("_api_key")}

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

    # 0 turns a limit off.
    sessions_per_ip_per_hour: int = 40
    turns_per_ip_per_minute: int = 60
    turns_per_session: int = 60
    # How many proxies of our own the requests pass through. See the README.
    proxy_hops: int = 0
    access_code: SecretStr = SecretStr("")

    def summary(self) -> str:
        """What is switched on, for the log. Never includes a key."""
        keys = {"gemini": self.gemini_api_key, "groq": self.groq_api_key}
        language = [name for name, key in keys.items() if key.get_secret_value()]
        if self.first_model_provider == "groq":
            language.reverse()
        speech = bool(self.deepgram_api_key.get_secret_value())
        return "language={} speech={} access_code={}".format(
            "mock" if self.mock else ",".join(language) or "off",
            "mock" if self.mock else "deepgram" if speech else "off",
            "on" if self.access_code.get_secret_value() else "off",
        )

    def missing_keys(self) -> list[str]:
        if self.mock:
            return []
        missing = []
        if not (self.gemini_api_key.get_secret_value() or self.groq_api_key.get_secret_value()):
            missing.append("GEMINI_API_KEY")
        if not self.deepgram_api_key.get_secret_value():
            missing.append("DEEPGRAM_API_KEY")
        return missing
