"""Video and subtitle downloading via yt-dlp."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .config import PipelineConfig

PREFERRED_SUB_LANGS: tuple[str, ...] = (
    "en",
    "en-US",
    "en-GB",
    "en-orig",
    "ja",
    "ko",
    "fr",
    "de",
    "es",
)

VIDEO_EXTENSIONS: tuple[str, ...] = (".mp4", ".mkv", ".webm", ".mov", ".m4v")
SUBTITLE_EXTENSIONS: tuple[str, ...] = (".vtt", ".srt")


@dataclass(frozen=True)
class DownloadResult:
    """Artifacts produced by yt-dlp for a single URL."""

    video_path: Path
    subtitle_path: Path | None
    title: str
    video_id: str
    subtitle_source: str  # manual | auto | none


def require_yt_dlp() -> str:
    """Return the path to yt-dlp or raise a clear RuntimeError."""
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError(
            "yt-dlp was not found on PATH. Install it with: pip install yt-dlp"
        )
    return exe


def _build_common_args(config: PipelineConfig) -> list[str]:
    args: list[str] = []
    if config.proxy:
        args.extend(["--proxy", config.proxy])
    if config.cookies_from_browser:
        args.extend(["--cookies-from-browser", config.cookies_from_browser])
    elif config.cookies_file:
        args.extend(["--cookies", str(config.cookies_file)])
    return args


def select_subtitle_file(
    subtitle_files: Sequence[Path],
    preferred_lang: str = "auto",
) -> Path | None:
    """Choose the best downloaded subtitle file based on language priority."""
    candidates = [
        p for p in subtitle_files if p.suffix.lower() in SUBTITLE_EXTENSIONS and p.is_file()
    ]
    if not candidates:
        return None

    lang_order: list[str] = []
    if preferred_lang and preferred_lang.lower() != "auto":
        lang_order.append(preferred_lang.lower())
    for lang in PREFERRED_SUB_LANGS:
        if lang.lower() not in lang_order:
            lang_order.append(lang.lower())

    def score(path: Path) -> tuple[int, int, str]:
        name_lower = path.name.lower()
        # Extract language token from "<stem>.<lang>.<ext>"
        parts = name_lower.rsplit(".", 2)
        lang_token = parts[1] if len(parts) == 3 else ""
        lang_rank = len(lang_order) + 1
        for idx, target in enumerate(lang_order):
            if lang_token == target or lang_token.startswith(f"{target}-"):
                lang_rank = idx
                break
        # Prefer .srt over .vtt only as a tie-breaker
        ext_rank = 0 if path.suffix.lower() == ".srt" else 1
        return (lang_rank, ext_rank, name_lower)

    return min(candidates, key=score)


def build_download_command(
    url: str,
    output_dir: Path,
    config: PipelineConfig,
    include_auto_subs: bool = False,
    sub_langs: str | None = None,
    yt_dlp_bin: str = "yt-dlp",
) -> list[str]:
    """Build the yt-dlp command for downloading video and subtitles."""
    template = str(output_dir / "%(title).80B [%(id)s].%(ext)s")
    langs = sub_langs
    if not langs:
        if config.source_lang and config.source_lang.lower() != "auto":
            langs = f"{config.source_lang}.*,{config.source_lang}"
        else:
            langs = "en.*,en,ja,ko,fr,de,es"

    cmd = [
        yt_dlp_bin,
        "--no-playlist",
        "--restrict-filenames",
        "-f",
        config.video_format,
        "--merge-output-format",
        "mp4",
        "--write-subs",
        "--sub-langs",
        langs,
        "--sub-format",
        "srt/vtt/best",
        "--write-info-json",
        "-o",
        template,
    ]
    if include_auto_subs:
        cmd.append("--write-auto-subs")
    cmd.extend(_build_common_args(config))
    cmd.append(url)
    return cmd


def _find_downloaded_video(output_dir: Path, video_id: str | None = None) -> Path:
    videos = [
        p for p in output_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
    ]
    if video_id:
        matching = [p for p in videos if f"[{video_id}]" in p.name]
        if matching:
            return max(matching, key=lambda p: p.stat().st_mtime)
    if not videos:
        raise FileNotFoundError(f"No downloaded video file found in {output_dir}")
    return max(videos, key=lambda p: p.stat().st_mtime)


def _read_info_json(output_dir: Path) -> tuple[str, str]:
    info_files = sorted(
        output_dir.glob("*.info.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not info_files:
        return ("", "")
    try:
        payload = json.loads(info_files[0].read_text(encoding="utf-8", errors="replace"))
        return (str(payload.get("title", "")), str(payload.get("id", "")))
    except (OSError, json.JSONDecodeError):
        return ("", "")


def download_video_and_subs(
    url: str,
    output_dir: Path,
    config: PipelineConfig,
) -> DownloadResult:
    """Download video and prefer manual subtitles before falling back to auto subtitles."""
    yt_dlp_bin = require_yt_dlp()
    output_dir.mkdir(parents=True, exist_ok=True)

    # Pass 1: download video + manual subtitles only
    cmd_manual = build_download_command(
        url=url,
        output_dir=output_dir,
        config=config,
        include_auto_subs=False,
        yt_dlp_bin=yt_dlp_bin,
    )
    proc = subprocess.run(cmd_manual, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"yt-dlp failed with exit code {proc.returncode}:\n{proc.stderr.strip()}"
        )

    title, video_id = _read_info_json(output_dir)
    video_path = _find_downloaded_video(output_dir, video_id=video_id or None)
    stem_prefix = video_path.stem

    manual_subs = [
        p
        for p in output_dir.iterdir()
        if p.is_file()
        and p.name.startswith(stem_prefix)
        and p.suffix.lower() in SUBTITLE_EXTENSIONS
    ]
    chosen_manual = select_subtitle_file(manual_subs, preferred_lang=config.source_lang)
    if chosen_manual is not None:
        return DownloadResult(
            video_path=video_path,
            subtitle_path=chosen_manual,
            title=title or video_path.stem,
            video_id=video_id,
            subtitle_source="manual",
        )

    # Pass 2: skip video download and try auto-generated subtitles
    cmd_auto = build_download_command(
        url=url,
        output_dir=output_dir,
        config=config,
        include_auto_subs=True,
        yt_dlp_bin=yt_dlp_bin,
    )
    cmd_auto.insert(1, "--skip-download")
    subprocess.run(cmd_auto, capture_output=True, text=True, check=False)

    auto_subs = [
        p
        for p in output_dir.iterdir()
        if p.is_file()
        and p.name.startswith(stem_prefix)
        and p.suffix.lower() in SUBTITLE_EXTENSIONS
    ]
    chosen_auto = select_subtitle_file(auto_subs, preferred_lang=config.source_lang)
    return DownloadResult(
        video_path=video_path,
        subtitle_path=chosen_auto,
        title=title or video_path.stem,
        video_id=video_id,
        subtitle_source="auto" if chosen_auto else "none",
    )
