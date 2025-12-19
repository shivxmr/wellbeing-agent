from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv


def _get_env(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    value = value.strip()
    return value or None


@dataclass(frozen=True)
class Settings:
    environment: str
    log_level: str
    supabase_url: str
    supabase_service_key: str
    supabase_table: str

    gemini_api_key: str | None
    gemini_model: str
    llm_timeout_s: float
    llm_max_retries: int

    max_request_bytes: int
    wellbeing_content_path: str

    @classmethod
    def load(cls, env_file: str = ".env.local") -> "Settings":
        load_dotenv(env_file, override=False)

        environment = _get_env("ENVIRONMENT") or "local"
        log_level = _get_env("LOG_LEVEL") or "INFO"

        supabase_url = _get_env("SUPABASE_URL") or _get_env("NEXT_PUBLIC_SUPABASE_URL")
        supabase_service_key = _get_env("SUPABASE_SERVICE_KEY") or _get_env("NEXT_SUPABASE_SERVICE_KEY")
        supabase_table = _get_env("WELLBEING_SUPABASE_TABLE") or "wellbeing-agent"
        gemini_api_key = _get_env("GEMINI_API_KEY")
        gemini_model = _get_env("GEMINI_MODEL") or "models/gemini-2.0-flash"

        llm_timeout_s = float(_get_env("LLM_TIMEOUT_S") or "20")
        llm_max_retries = int(_get_env("LLM_MAX_RETRIES") or "2")

        max_request_bytes = int(_get_env("MAX_REQUEST_BYTES") or str(200_000))
        wellbeing_content_path = _get_env("WELLBEING_CONTENT_PATH") or "wellbeing_content.json"

        if not supabase_url:
            raise RuntimeError(
                "Missing Supabase URL. Set `SUPABASE_URL` or `NEXT_PUBLIC_SUPABASE_URL` in `.env.local`."
            )
        if not supabase_service_key:
            raise RuntimeError(
                "Missing Supabase service key. Set `SUPABASE_SERVICE_KEY` or `NEXT_SUPABASE_SERVICE_KEY` in `.env.local`."
            )

        return cls(
            environment=environment,
            log_level=log_level,
            supabase_url=supabase_url,
            supabase_service_key=supabase_service_key,
            supabase_table=supabase_table,
            gemini_api_key=gemini_api_key,
            gemini_model=gemini_model,
            llm_timeout_s=llm_timeout_s,
            llm_max_retries=llm_max_retries,
            max_request_bytes=max_request_bytes,
            wellbeing_content_path=wellbeing_content_path,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings.load()
