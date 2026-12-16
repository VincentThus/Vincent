---
name: video-zh-sub
description: >-
  Use this skill when the user wants to download an overseas video (such as from
  YouTube, X, Vimeo, or other yt-dlp supported sites) and generate bilingual
  Chinese-original subtitles (SRT and ASS), with optional soft-subtitle muxing or
  hard-subtitle burn-in via ffmpeg.
---

# Video Download and Bilingual Chinese Subtitle Skill

Automate downloading an overseas video, retrieving or transcribing source subtitles,
translating them into Simplified Chinese with an OpenAI-compatible LLM API, and
optionally embedding or burning bilingual subtitles into the output video.

## Prerequisites

1. Verify local tools and API configuration before running a job:
   ```bash
   python .agents/skills/video-zh-sub/scripts/run_pipeline.py check --json
   ```
2. Ensure `yt_dlp` and `ffmpeg` are present and `llm_api_key_set` is `true`.
   - If `llm_api_key_set` is `false`, consult [Provider Configuration](./references/providers.md)
     and ask the user to set `LLM_API_KEY` (or configure `.env`) instead of guessing keys.
   - If a video has no downloadable subtitles and `faster_whisper_installed` is `false`,
     install `faster-whisper` with `pip install faster-whisper` before retrying.

## Workflow

1. **Full pipeline from URL** (subtitles only):
   ```bash
   python .agents/skills/video-zh-sub/scripts/run_pipeline.py run "<VIDEO_URL>" -o output --json
   ```
   This downloads the video, prefers manual subtitles, falls back to auto-generated
   captions, and falls back to local Whisper transcription when no captions exist.

2. **With subtitle burn-in or soft muxing**:
   - Hard burn-in into MP4 (renders styled ASS bilingual subtitles directly on frames):
     ```bash
     python .agents/skills/video-zh-sub/scripts/run_pipeline.py run "<VIDEO_URL>" -o output --burn hard --json
     ```
   - Soft subtitle track inside MKV (fast, no video re-encoding):
     ```bash
     python .agents/skills/video-zh-sub/scripts/run_pipeline.py run "<VIDEO_URL>" -o output --burn soft --json
     ```

3. **Network proxy or login-protected videos**:
   - Pass `--proxy http://127.0.0.1:7890` (or set `VIDEO_PROXY`) when accessing overseas sites behind a proxy.
   - Pass `--cookies-from-browser chrome` (or `--cookies-file cookies.txt`) only when the user explicitly wants to use browser cookies for age-restricted or login-gated videos.

4. **Standalone subcommands for partial work**:
   - Translate an existing local `.srt` or `.vtt` file:
     ```bash
     python .agents/skills/video-zh-sub/scripts/run_pipeline.py translate path/to/video.en.vtt --json
     ```
   - Burn an already generated `.ass` or `.srt` file into a local video:
     ```bash
     python .agents/skills/video-zh-sub/scripts/run_pipeline.py burn video.mp4 video.bilingual.ass -o video.zh.mp4 --mode hard --json
     ```

## Validation

After `run` completes, inspect the JSON output and verify:
- `cue_count` is greater than 0.
- `bilingual_srt_path` and `bilingual_ass_path` exist and are non-empty.
- When `--burn hard` or `--burn soft` was requested, `output_video_path` exists and has non-zero file size.
- Spot-check the first few lines of `bilingual_srt_path` to confirm Chinese translations align with the source timestamps.
