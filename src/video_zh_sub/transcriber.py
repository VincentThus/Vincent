"""Whisper transcription fallback when a video has no downloadable subtitles."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .config import PipelineConfig
from .subtitles import SubtitleCue, deduplicate_cues, parse_subtitle_file


def extract_audio_wav(video_path: Path, output_wav: Path, ffmpeg_bin: str = "ffmpeg") -> Path:
    """Extract 16kHz mono PCM audio from a video file for Whisper."""
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(output_wav),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffmpeg audio extraction failed (code {proc.returncode}):\n{proc.stderr.strip()}"
        )
    return output_wav


def _transcribe_with_faster_whisper(
    audio_path: Path,
    config: PipelineConfig,
) -> list[SubtitleCue]:
    from faster_whisper import WhisperModel  # type: ignore[import-not-found]

    model = WhisperModel(
        config.whisper_model,
        device=config.whisper_device,
        compute_type=config.whisper_compute_type,
    )
    lang = None if config.source_lang.lower() == "auto" else config.source_lang
    segments, _info = model.transcribe(
        str(audio_path),
        language=lang,
        vad_filter=True,
    )
    raw: list[SubtitleCue] = []
    for idx, seg in enumerate(segments, start=1):
        text = seg.text.strip()
        if not text:
            continue
        raw.append(
            SubtitleCue(
                index=idx,
                start_ms=int(round(seg.start * 1000)),
                end_ms=int(round(seg.end * 1000)),
                text=text,
            )
        )
    return deduplicate_cues(raw)


def _transcribe_with_whisper_cli(
    audio_path: Path,
    output_dir: Path,
    config: PipelineConfig,
    whisper_bin: str,
) -> list[SubtitleCue]:
    cmd = [
        whisper_bin,
        str(audio_path),
        "--model",
        config.whisper_model,
        "--output_format",
        "srt",
        "--output_dir",
        str(output_dir),
    ]
    if config.source_lang.lower() != "auto":
        cmd.extend(["--language", config.source_lang])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"whisper CLI failed (code {proc.returncode}):\n{proc.stderr.strip()}"
        )
    expected_srt = output_dir / f"{audio_path.stem}.srt"
    if not expected_srt.is_file():
        raise FileNotFoundError(f"Expected Whisper SRT output not found: {expected_srt}")
    return parse_subtitle_file(expected_srt)


def transcribe_video(
    video_path: Path,
    work_dir: Path,
    config: PipelineConfig,
) -> list[SubtitleCue]:
    """Transcribe speech from a video using faster-whisper or whisper CLI."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg was not found on PATH and is required to extract audio.")

    wav_path = work_dir / f"{video_path.stem}.16k.wav"
    extract_audio_wav(video_path, wav_path, ffmpeg_bin=ffmpeg_bin)

    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        whisper_bin = shutil.which("whisper")
        if whisper_bin:
            return _transcribe_with_whisper_cli(
                audio_path=wav_path,
                output_dir=work_dir,
                config=config,
                whisper_bin=whisper_bin,
            )
        raise RuntimeError(
            "No local Whisper backend found. Install faster-whisper with: "
            "pip install faster-whisper"
        ) from None

    return _transcribe_with_faster_whisper(audio_path=wav_path, config=config)
