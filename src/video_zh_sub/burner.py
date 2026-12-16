"""Subtitle muxing (soft subtitles) and burn-in (hard subtitles) using ffmpeg."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def require_ffmpeg() -> str:
    """Return the path to ffmpeg or raise a clear RuntimeError."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg was not found on PATH. Install ffmpeg first.")
    return exe


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path for use inside an ffmpeg filter argument on Windows/POSIX."""
    normalized = path.resolve().as_posix()
    escaped = (
        normalized.replace("\\", "/")
        .replace(":", r"\:")
        .replace("'", r"\'")
        .replace("[", r"\[")
        .replace("]", r"\]")
        .replace(",", r"\,")
        .replace(";", r"\;")
    )
    return escaped


def build_hardsub_command(
    video_path: Path,
    subtitle_path: Path,
    output_path: Path,
    ffmpeg_bin: str = "ffmpeg",
    crf: int = 20,
    preset: str = "medium",
) -> list[str]:
    """Build an ffmpeg command that burns ASS or SRT subtitles into the video stream."""
    escaped_sub = escape_ffmpeg_filter_path(subtitle_path)
    filter_name = "ass" if subtitle_path.suffix.lower() == ".ass" else "subtitles"
    vf_arg = f"{filter_name}=filename='{escaped_sub}'"
    return [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-vf",
        vf_arg,
        "-c:v",
        "libx264",
        "-crf",
        str(crf),
        "-preset",
        preset,
        "-c:a",
        "copy",
        str(output_path),
    ]


def build_softsub_command(
    video_path: Path,
    subtitle_path: Path,
    output_path: Path,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """Build an ffmpeg command that muxes subtitles as a selectable track without re-encoding."""
    sub_codec = "mov_text" if output_path.suffix.lower() == ".mp4" else "srt"
    if subtitle_path.suffix.lower() == ".ass" and output_path.suffix.lower() != ".mp4":
        sub_codec = "ass"
    return [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(subtitle_path),
        "-c:v",
        "copy",
        "-c:a",
        "copy",
        "-c:s",
        sub_codec,
        "-metadata:s:s:0",
        "language=zho",
        "-metadata:s:s:0",
        "title=Bilingual Chinese",
        str(output_path),
    ]


def burn_subtitles(
    video_path: Path,
    subtitle_path: Path,
    output_path: Path,
    mode: str = "hard",
    crf: int = 20,
    preset: str = "medium",
) -> Path:
    """Embed subtitles into a video file via hard burn-in or soft muxing."""
    ffmpeg_bin = require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if mode == "hard":
        cmd = build_hardsub_command(
            video_path=video_path,
            subtitle_path=subtitle_path,
            output_path=output_path,
            ffmpeg_bin=ffmpeg_bin,
            crf=crf,
            preset=preset,
        )
    elif mode == "soft":
        cmd = build_softsub_command(
            video_path=video_path,
            subtitle_path=subtitle_path,
            output_path=output_path,
            ffmpeg_bin=ffmpeg_bin,
        )
    else:
        raise ValueError(f"Unsupported burn mode: {mode!r}. Expected 'hard' or 'soft'.")

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffmpeg subtitle {mode} operation failed (code {proc.returncode}):\n"
            f"{proc.stderr.strip()}"
        )
    return output_path
