"""Subtitle parsing, cleaning, deduplication, and bilingual SRT/ASS rendering."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

_TIMESTAMP_RE = re.compile(
    r"(?:(?P<h>\d{1,2}):)?(?P<m>\d{2}):(?P<s>\d{2})[.,](?P<ms>\d{1,3})"
)
_INLINE_TAG_RE = re.compile(r"<[^>]+>")
_ASS_OVERRIDE_RE = re.compile(r"\{[^}]*\}")
_WHITESPACE_RE = re.compile(r"[ \t]+")


@dataclass(frozen=True)
class SubtitleCue:
    """Single timed subtitle entry."""

    index: int
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class BilingualCue:
    """Timed subtitle entry containing both original and Chinese text."""

    index: int
    start_ms: int
    end_ms: int
    original_text: str
    translated_text: str


def parse_timestamp(raw: str) -> int:
    """Convert an SRT or WebVTT timestamp into milliseconds."""
    match = _TIMESTAMP_RE.search(raw.strip())
    if not match:
        raise ValueError(f"Invalid subtitle timestamp: {raw!r}")
    hours = int(match.group("h") or 0)
    minutes = int(match.group("m"))
    seconds = int(match.group("s"))
    ms_raw = match.group("ms").ljust(3, "0")[:3]
    milliseconds = int(ms_raw)
    return ((hours * 3600 + minutes * 60 + seconds) * 1000) + milliseconds


def format_srt_timestamp(ms: int) -> str:
    """Format milliseconds as HH:MM:SS,mmm for SRT."""
    clamped = max(0, int(ms))
    hours, rem = divmod(clamped, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_ass_timestamp(ms: int) -> str:
    """Format milliseconds as H:MM:SS.cc (centiseconds) for ASS."""
    clamped = max(0, int(ms))
    total_cs = clamped // 10
    hours, rem = divmod(total_cs, 360_000)
    minutes, rem = divmod(rem, 6_000)
    seconds, centis = divmod(rem, 100)
    return f"{hours:d}:{minutes:02d}:{seconds:02d}.{centis:02d}"


def clean_caption_text(raw_text: str) -> str:
    """Strip WebVTT/HTML/ASS inline tags and normalize whitespace."""
    unescaped = html.unescape(raw_text)
    no_tags = _INLINE_TAG_RE.sub("", unescaped)
    no_ass = _ASS_OVERRIDE_RE.sub("", no_tags)
    cleaned_lines: list[str] = []
    for line in no_ass.splitlines():
        normalized = _WHITESPACE_RE.sub(" ", line).strip()
        if normalized:
            cleaned_lines.append(normalized)
    return "\n".join(cleaned_lines)


def _strip_rolling_overlap(previous_text: str, current_text: str) -> str:
    """Remove duplicate prefix lines typical of YouTube rolling auto-captions."""
    prev_lines = [ln.strip() for ln in previous_text.splitlines() if ln.strip()]
    curr_lines = [ln.strip() for ln in current_text.splitlines() if ln.strip()]
    if not prev_lines or len(curr_lines) < 2:
        return current_text
    if curr_lines[0] == prev_lines[-1]:
        remaining = curr_lines[1:]
        if remaining:
            return "\n".join(remaining)
    return current_text


def deduplicate_cues(cues: Iterable[SubtitleCue], merge_gap_ms: int = 150) -> list[SubtitleCue]:
    """Clean rolling overlaps, drop empty or zero-duration cues, and re-index from 1."""
    result: list[SubtitleCue] = []
    for cue in cues:
        if cue.end_ms <= cue.start_ms:
            continue
        text = clean_caption_text(cue.text)
        if not text:
            continue

        if result:
            prev = result[-1]
            text = _strip_rolling_overlap(prev.text, text)
            if not text:
                continue
            if text == prev.text and cue.start_ms - prev.end_ms <= merge_gap_ms:
                result[-1] = SubtitleCue(
                    index=prev.index,
                    start_ms=prev.start_ms,
                    end_ms=max(prev.end_ms, cue.end_ms),
                    text=prev.text,
                )
                continue
            # Also drop tiny transitional cues whose text is a strict prefix of the next cue
            if (
                prev.end_ms - prev.start_ms <= 200
                and text.startswith(prev.text)
                and cue.start_ms - prev.end_ms <= merge_gap_ms
            ):
                result[-1] = SubtitleCue(
                    index=prev.index,
                    start_ms=prev.start_ms,
                    end_ms=cue.end_ms,
                    text=text,
                )
                continue

        result.append(
            SubtitleCue(
                index=len(result) + 1,
                start_ms=cue.start_ms,
                end_ms=cue.end_ms,
                text=text,
            )
        )
    return result


def parse_subtitle_text(content: str) -> list[SubtitleCue]:
    """Parse SRT or WebVTT content into cleaned, deduplicated SubtitleCue entries."""
    normalized = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n{2,}", normalized)
    raw_cues: list[SubtitleCue] = []

    for block in blocks:
        lines = [ln.rstrip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        header = lines[0].strip().upper()
        if header.startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue

        timing_idx = -1
        for idx, line in enumerate(lines):
            if "-->" in line:
                timing_idx = idx
                break
        if timing_idx == -1:
            continue

        timing_line = lines[timing_idx]
        start_raw, end_raw = timing_line.split("-->", 1)
        # WebVTT may append cue settings after end timestamp (e.g. "align:start position:0%")
        end_token = end_raw.strip().split()[0]
        try:
            start_ms = parse_timestamp(start_raw)
            end_ms = parse_timestamp(end_token)
        except ValueError:
            continue

        body = "\n".join(lines[timing_idx + 1 :])
        cleaned = clean_caption_text(body)
        if not cleaned:
            continue
        raw_cues.append(
            SubtitleCue(
                index=len(raw_cues) + 1,
                start_ms=start_ms,
                end_ms=end_ms,
                text=cleaned,
            )
        )

    return deduplicate_cues(raw_cues)


def parse_subtitle_file(path: Path) -> list[SubtitleCue]:
    """Read and parse an SRT or VTT file from disk."""
    content = path.read_text(encoding="utf-8", errors="replace")
    return parse_subtitle_text(content)


def render_srt(cues: Sequence[SubtitleCue]) -> str:
    """Render monolingual SubtitleCue entries to SRT format."""
    parts: list[str] = []
    for i, cue in enumerate(cues, start=1):
        start = format_srt_timestamp(cue.start_ms)
        end = format_srt_timestamp(cue.end_ms)
        parts.append(f"{i}\n{start} --> {end}\n{cue.text}\n")
    return "\n".join(parts)


def render_bilingual_srt(
    cues: Sequence[BilingualCue],
    order: str = "zh-top",
) -> str:
    """Render BilingualCue entries into an SRT string."""
    parts: list[str] = []
    for i, cue in enumerate(cues, start=1):
        start = format_srt_timestamp(cue.start_ms)
        end = format_srt_timestamp(cue.end_ms)
        zh = cue.translated_text.strip()
        orig = cue.original_text.strip()
        if order == "orig-top":
            body = f"{orig}\n{zh}" if orig and zh else (zh or orig)
        else:
            body = f"{zh}\n{orig}" if zh and orig else (zh or orig)
        parts.append(f"{i}\n{start} --> {end}\n{body}\n")
    return "\n".join(parts)


def render_zh_only_srt(cues: Sequence[BilingualCue]) -> str:
    """Render only the Chinese text of BilingualCue entries to SRT format."""
    mono = [
        SubtitleCue(
            index=cue.index,
            start_ms=cue.start_ms,
            end_ms=cue.end_ms,
            text=cue.translated_text.strip() or cue.original_text.strip(),
        )
        for cue in cues
    ]
    return render_srt(mono)


def _escape_ass_text(text: str) -> str:
    """Escape special ASS characters and convert newlines to \\N."""
    escaped = text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")
    lines = [ln.strip() for ln in escaped.splitlines() if ln.strip()]
    return r"\N".join(lines)


def render_bilingual_ass(
    cues: Sequence[BilingualCue],
    font_name: str = "Microsoft YaHei",
    order: str = "zh-top",
    play_res_x: int = 1920,
    play_res_y: int = 1080,
) -> str:
    """Render styled bilingual ASS subtitles suitable for ffmpeg burn-in."""
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {play_res_x}\n"
        f"PlayResY: {play_res_y}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Zh,{font_name},54,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,"
        "-1,0,0,0,100,100,0,0,1,2.6,1.2,2,60,60,36,1\n"
        f"Style: Orig,{font_name},36,&H00B8E8FF,&H000000FF,&H00101010,&H80000000,"
        "0,0,0,0,100,100,0,0,1,2.0,1.0,2,60,60,36,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    events: list[str] = []
    for cue in cues:
        start = format_ass_timestamp(cue.start_ms)
        end = format_ass_timestamp(cue.end_ms)
        zh = _escape_ass_text(cue.translated_text)
        orig = _escape_ass_text(cue.original_text)
        if not zh and not orig:
            continue
        if zh and orig:
            if order == "orig-top":
                text = f"{{\\rOrig}}{orig}\\N{{\\rZh}}{zh}"
            else:
                text = f"{zh}\\N{{\\rOrig}}{orig}"
        else:
            text = zh or orig
        events.append(f"Dialogue: 0,{start},{end},Zh,,0,0,0,,{text}")

    return header + "\n".join(events) + "\n"
