"""Command-line interface for video-zh-sub."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .burner import burn_subtitles
from .config import PipelineConfig
from .pipeline import check_environment, run_video_pipeline, translate_existing_subtitle


def _add_shared_config_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--env-file", type=Path, default=Path(".env"), help="Optional .env file path.")
    parser.add_argument("--api-key", help="Override LLM_API_KEY.")
    parser.add_argument("--base-url", help="Override LLM_BASE_URL (OpenAI-compatible endpoint).")
    parser.add_argument("--model", help="Override LLM_MODEL.")
    parser.add_argument("--proxy", help="HTTP/SOCKS5 proxy URL for yt-dlp and API requests.")
    parser.add_argument("--source-lang", default="auto", help="Source language code or 'auto'.")
    parser.add_argument("--batch-size", type=int, default=25, help="Subtitle cues per LLM request.")
    parser.add_argument("--font", help="Font name for ASS subtitles (default: Microsoft YaHei).")
    parser.add_argument(
        "--order",
        choices=("zh-top", "orig-top"),
        default="zh-top",
        help="Bilingual line order.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output.")


def _apply_cli_overrides(config: PipelineConfig, args: argparse.Namespace) -> PipelineConfig:
    if getattr(args, "api_key", None):
        config.llm_api_key = args.api_key
    if getattr(args, "base_url", None):
        config.llm_base_url = args.base_url.rstrip("/")
    if getattr(args, "model", None):
        config.llm_model = args.model
    if getattr(args, "proxy", None):
        config.proxy = args.proxy
    if getattr(args, "source_lang", None):
        config.source_lang = args.source_lang
    if getattr(args, "batch_size", None):
        config.batch_size = args.batch_size
    if getattr(args, "font", None):
        config.subtitle_font = args.font
    if getattr(args, "order", None):
        config.bilingual_order = args.order
    if getattr(args, "cookies_from_browser", None):
        config.cookies_from_browser = args.cookies_from_browser
    if getattr(args, "cookies_file", None):
        config.cookies_file = args.cookies_file
    if getattr(args, "whisper_model", None):
        config.whisper_model = args.whisper_model
    if getattr(args, "burn", None):
        config.burn_mode = args.burn
    return config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="video-zh-sub",
        description="Download overseas videos and generate bilingual Chinese subtitles.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Verify yt-dlp, ffmpeg, Whisper, and API config.")
    p_check.add_argument("--env-file", type=Path, default=Path(".env"))
    p_check.add_argument("--json", action="store_true", dest="as_json")

    p_run = sub.add_parser("run", help="Download a video, generate bilingual subtitles, and optionally burn them.")
    p_run.add_argument("url", help="Video URL supported by yt-dlp.")
    p_run.add_argument("-o", "--output-dir", type=Path, default=Path("output"), help="Output directory.")
    p_run.add_argument(
        "--burn",
        choices=("none", "soft", "hard"),
        default="none",
        help="Subtitle embedding mode: none (files only), soft (mux track), or hard (burn-in).",
    )
    p_run.add_argument("--cookies-from-browser", help="Browser name for yt-dlp cookies (e.g. chrome, edge).")
    p_run.add_argument("--cookies-file", type=Path, help="Netscape cookies.txt path for yt-dlp.")
    p_run.add_argument("--whisper-model", help="Whisper model size (tiny/base/small/medium/large-v3).")
    _add_shared_config_args(p_run)

    p_trans = sub.add_parser("translate", help="Translate an existing local SRT or VTT file into bilingual Chinese subtitles.")
    p_trans.add_argument("subtitle", type=Path, help="Path to source .srt or .vtt file.")
    p_trans.add_argument("-o", "--output-dir", type=Path, default=None, help="Output directory (defaults to subtitle folder).")
    _add_shared_config_args(p_trans)

    p_burn = sub.add_parser("burn", help="Burn or soft-mux an existing subtitle file into a local video.")
    p_burn.add_argument("video", type=Path, help="Input video path.")
    p_burn.add_argument("subtitle", type=Path, help="Input .ass or .srt subtitle path.")
    p_burn.add_argument("-o", "--output", type=Path, required=True, help="Output video file path.")
    p_burn.add_argument("--mode", choices=("hard", "soft"), default="hard", help="Hard burn-in or soft mux.")
    p_burn.add_argument("--crf", type=int, default=20, help="H.264 CRF quality for hard burn-in.")
    p_burn.add_argument("--preset", default="medium", help="H.264 preset for hard burn-in.")
    p_burn.add_argument("--json", action="store_true", dest="as_json")

    return parser


def _print_result(data: dict[str, object], as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    for key, value in data.items():
        print(f"{key}: {value}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    env_file = getattr(args, "env_file", Path(".env"))
    config = PipelineConfig.from_env(dotenv_path=env_file)
    config = _apply_cli_overrides(config, args)

    try:
        if args.command == "check":
            report = check_environment(config)
            _print_result(report, args.as_json)
            ok = bool(report["yt_dlp"] and report["ffmpeg"])
            return 0 if ok else 1

        if args.command == "run":
            artifacts = run_video_pipeline(
                url=args.url,
                output_dir=args.output_dir,
                config=config,
            )
            _print_result(artifacts.to_dict(), args.as_json)
            return 0

        if args.command == "translate":
            out_dir = args.output_dir or args.subtitle.parent
            zh_srt, bi_srt, bi_ass, count = translate_existing_subtitle(
                subtitle_path=args.subtitle,
                output_dir=out_dir,
                config=config,
            )
            _print_result(
                {
                    "source_subtitle": str(args.subtitle),
                    "zh_srt_path": str(zh_srt),
                    "bilingual_srt_path": str(bi_srt),
                    "bilingual_ass_path": str(bi_ass),
                    "cue_count": count,
                },
                args.as_json,
            )
            return 0

        if args.command == "burn":
            out_video = burn_subtitles(
                video_path=args.video,
                subtitle_path=args.subtitle,
                output_path=args.output,
                mode=args.mode,
                crf=args.crf,
                preset=args.preset,
            )
            _print_result({"output_video_path": str(out_video), "mode": args.mode}, args.as_json)
            return 0

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
