"""Configuration loader for video-zh-sub."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


def load_dotenv_file(dotenv_path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file without overwriting existing env vars."""
    parsed: dict[str, str] = {}
    if not dotenv_path.is_file():
        return parsed

    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            parsed[key] = value
    return parsed


@dataclass
class PipelineConfig:
    """Runtime settings for downloading, transcribing, translating, and burning."""

    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_model: str = "deepseek-chat"
    target_lang: str = "zh-CN"
    source_lang: str = "auto"
    batch_size: int = 25
    max_retries: int = 3
    request_timeout: float = 90.0
    proxy: str | None = None
    cookies_from_browser: str | None = None
    cookies_file: Path | None = None
    whisper_model: str = "small"
    whisper_device: str = "auto"
    whisper_compute_type: str = "int8"
    subtitle_font: str = "Microsoft YaHei"
    burn_mode: str = "none"  # none | soft | hard
    bilingual_order: str = "zh-top"  # zh-top | orig-top
    video_format: str = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/best"

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        dotenv_path: Path | None = None,
    ) -> "PipelineConfig":
        """Build configuration from environment variables with optional .env fallback."""
        merged: dict[str, str] = {}
        if dotenv_path is not None:
            merged.update(load_dotenv_file(dotenv_path))
        source_env = os.environ if env is None else env
        merged.update({k: v for k, v in source_env.items() if v is not None})

        api_key = (
            merged.get("LLM_API_KEY")
            or merged.get("OPENAI_API_KEY")
            or merged.get("DEEPSEEK_API_KEY")
            or ""
        )
        base_url = (
            merged.get("LLM_BASE_URL")
            or merged.get("OPENAI_BASE_URL")
            or "https://api.deepseek.com/v1"
        )
        model = merged.get("LLM_MODEL") or merged.get("OPENAI_MODEL") or "deepseek-chat"
        proxy = (
            merged.get("VIDEO_PROXY")
            or merged.get("HTTPS_PROXY")
            or merged.get("HTTP_PROXY")
            or None
        )
        cookies_file_raw = merged.get("YTDLP_COOKIES_FILE")
        cookies_file = Path(cookies_file_raw) if cookies_file_raw else None

        return cls(
            llm_api_key=api_key.strip(),
            llm_base_url=base_url.strip().rstrip("/"),
            llm_model=model.strip(),
            proxy=proxy.strip() if proxy else None,
            cookies_from_browser=merged.get("YTDLP_COOKIES_FROM_BROWSER") or None,
            cookies_file=cookies_file,
            whisper_model=merged.get("WHISPER_MODEL", "small").strip() or "small",
            whisper_device=merged.get("WHISPER_DEVICE", "auto").strip() or "auto",
            whisper_compute_type=merged.get("WHISPER_COMPUTE_TYPE", "int8").strip() or "int8",
            subtitle_font=merged.get("SUBTITLE_FONT", "Microsoft YaHei").strip()
            or "Microsoft YaHei",
        )
