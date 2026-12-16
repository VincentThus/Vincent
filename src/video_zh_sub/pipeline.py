"""End-to-end orchestration for downloading, transcribing, translating, and burning."""

from __future__ import annotations

import importlib.util
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from .burner import burn_subtitles
from .config import PipelineConfig
from .downloader import DownloadResult, download_video_and_subs
from .subtitles import (
    BilingualCue,
    SubtitleCue,
    parse_subtitle_file,
    render_bilingual_ass,
    render_bilingual_srt,
    render_srt,
    render_zh_only_srt,
)
from .transcriber import transcribe_video
from .translator import ChatCompletionFn, translate_cues


@dataclass(frozen=True)
class PipelineArtifacts:
    """Paths and metadata produced by a completed pipeline run."""

    video_path: Path
    source_subtitle_path: Path
    subtitle_source: str  # manual | auto | whisper | local
    zh_srt_path: Path
    bilingual_srt_path: Path
    bilingual_ass_path: Path
    output_video_path: Path | None
    cue_count: int

    def to_dict(self) -> dict[str, object]:
        raw = asdict(self)
        return {
            k: (str(v) if isinstance(v, Path) else v)
            for k, v in raw.items()
        }


def check_environment(config: PipelineConfig) -> dict[str, object]:
    """Inspect local binaries, Python whisper availability, and LLM configuration."""
    return {
        "yt_dlp": shutil.which("yt-dlp"),
        "ffmpeg": shutil.which("ffmpeg"),
        "faster_whisper_installed": importlib.util.find_spec("faster_whisper") is not None,
        "whisper_cli": shutil.which("whisper"),
        "llm_api_key_set": bool(config.llm_api_key),
        "llm_base_url": config.llm_base_url,
        "llm_model": config.llm_model,
        "proxy": config.proxy,
    }


def write_bilingual_outputs(
    bilingual_cues: list[BilingualCue],
    output_dir: Path,
    stem: str,
    config: PipelineConfig,
) -> tuple[Path, Path, Path]:
    """Write zh-only SRT, bilingual SRT, and styled bilingual ASS files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    zh_srt_path = output_dir / f"{stem}.zh.srt"
    bilingual_srt_path = output_dir / f"{stem}.bilingual.srt"
    bilingual_ass_path = output_dir / f"{stem}.bilingual.ass"

    zh_srt_path.write_text(render_zh_only_srt(bilingual_cues), encoding="utf-8")
    bilingual_srt_path.write_text(
        render_bilingual_srt(bilingual_cues, order=config.bilingual_order),
        encoding="utf-8",
    )
    bilingual_ass_path.write_text(
        render_bilingual_ass(
            bilingual_cues,
            font_name=config.subtitle_font,
            order=config.bilingual_order,
        ),
        encoding="utf-8",
    )
    return zh_srt_path, bilingual_srt_path, bilingual_ass_path


def translate_existing_subtitle(
    subtitle_path: Path,
    output_dir: Path,
    config: PipelineConfig,
    complete_fn: ChatCompletionFn | None = None,
) -> tuple[Path, Path, Path, int]:
    """Parse an existing SRT/VTT file, translate to Chinese, and render bilingual files."""
    cues = parse_subtitle_file(subtitle_path)
    if not cues:
        raise ValueError(f"No valid subtitle cues found in {subtitle_path}")
    bilingual = translate_cues(cues, config=config, complete_fn=complete_fn)
    zh_srt, bi_srt, bi_ass = write_bilingual_outputs(
        bilingual_cues=bilingual,
        output_dir=output_dir,
        stem=subtitle_path.stem,
        config=config,
    )
    return zh_srt, bi_srt, bi_ass, len(bilingual)


def run_video_pipeline(
    url: str,
    output_dir: Path,
    config: PipelineConfig,
    download_fn: Callable[[str, Path, PipelineConfig], DownloadResult] = download_video_and_subs,
    transcribe_fn: Callable[[Path, Path, PipelineConfig], list[SubtitleCue]] = transcribe_video,
    complete_fn: ChatCompletionFn | None = None,
    burn_fn: Callable[..., Path] = burn_subtitles,
) -> PipelineArtifacts:
    """Execute download -> subtitle/Whisper -> translate -> optional burn/mux."""
    output_dir.mkdir(parents=True, exist_ok=True)
    download = download_fn(url, output_dir, config)

    cues: list[SubtitleCue] = []
    subtitle_source = download.subtitle_source
    source_sub_path = download.subtitle_path

    if source_sub_path is not None and source_sub_path.is_file():
        cues = parse_subtitle_file(source_sub_path)

    if not cues:
        cues = transcribe_fn(download.video_path, output_dir, config)
        if not cues:
            raise RuntimeError("Transcription returned zero subtitle cues.")
        source_sub_path = output_dir / f"{download.video_path.stem}.source.srt"
        source_sub_path.write_text(render_srt(cues), encoding="utf-8")
        subtitle_source = "whisper"

    bilingual = translate_cues(cues, config=config, complete_fn=complete_fn)
    zh_srt, bi_srt, bi_ass = write_bilingual_outputs(
        bilingual_cues=bilingual,
        output_dir=output_dir,
        stem=download.video_path.stem,
        config=config,
    )

    output_video_path: Path | None = None
    if config.burn_mode == "hard":
        target_video = output_dir / f"{download.video_path.stem}.zh_hardsub.mp4"
        output_video_path = burn_fn(
            video_path=download.video_path,
            subtitle_path=bi_ass,
            output_path=target_video,
            mode="hard",
        )
    elif config.burn_mode == "soft":
        target_video = output_dir / f"{download.video_path.stem}.zh_softsub.mkv"
        output_video_path = burn_fn(
            video_path=download.video_path,
            subtitle_path=bi_ass,
            output_path=target_video,
            mode="soft",
        )

    assert source_sub_path is not None
    return PipelineArtifacts(
        video_path=download.video_path,
        source_subtitle_path=source_sub_path,
        subtitle_source=subtitle_source,
        zh_srt_path=zh_srt,
        bilingual_srt_path=bi_srt,
        bilingual_ass_path=bi_ass,
        output_video_path=output_video_path,
        cue_count=len(bilingual),
    )
