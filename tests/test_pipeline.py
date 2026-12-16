"""End-to-end mocked pipeline and CLI launcher tests."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from video_zh_sub.config import PipelineConfig
from video_zh_sub.downloader import DownloadResult
from video_zh_sub.pipeline import run_video_pipeline
from video_zh_sub.subtitles import SubtitleCue


class PipelineTests(unittest.TestCase):
    def test_pipeline_with_downloaded_vtt_subtitle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            video = out_dir / "demo [id1].mp4"
            vtt = out_dir / "demo [id1].en.vtt"
            video.write_bytes(b"fake-mp4")
            vtt.write_text(
                "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nWelcome everyone\n",
                encoding="utf-8",
            )

            def fake_download(url: str, dest: Path, cfg: PipelineConfig) -> DownloadResult:
                return DownloadResult(
                    video_path=video,
                    subtitle_path=vtt,
                    title="demo",
                    video_id="id1",
                    subtitle_source="manual",
                )

            def fake_complete(_messages: list[dict[str, str]]) -> str:
                return json.dumps({"1": "欢迎大家"}, ensure_ascii=False)

            artifacts = run_video_pipeline(
                url="https://example.com/video",
                output_dir=out_dir,
                config=PipelineConfig(burn_mode="none"),
                download_fn=fake_download,
                complete_fn=fake_complete,
            )

            self.assertEqual(artifacts.subtitle_source, "manual")
            self.assertEqual(artifacts.cue_count, 1)
            self.assertTrue(artifacts.zh_srt_path.is_file())
            self.assertTrue(artifacts.bilingual_srt_path.is_file())
            self.assertTrue(artifacts.bilingual_ass_path.is_file())
            self.assertIn("欢迎大家\nWelcome everyone", artifacts.bilingual_srt_path.read_text(encoding="utf-8"))

    def test_pipeline_falls_back_to_whisper_when_no_subtitle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            video = out_dir / "nosub [id2].mp4"
            video.write_bytes(b"fake-mp4")

            def fake_download(url: str, dest: Path, cfg: PipelineConfig) -> DownloadResult:
                return DownloadResult(
                    video_path=video,
                    subtitle_path=None,
                    title="nosub",
                    video_id="id2",
                    subtitle_source="none",
                )

            def fake_transcribe(vp: Path, wd: Path, cfg: PipelineConfig) -> list[SubtitleCue]:
                return [SubtitleCue(1, 500, 2500, "No captions on this video")]

            def fake_complete(_messages: list[dict[str, str]]) -> str:
                return json.dumps({"1": "这个视频没有自带字幕"}, ensure_ascii=False)

            artifacts = run_video_pipeline(
                url="https://example.com/nosub",
                output_dir=out_dir,
                config=PipelineConfig(burn_mode="none"),
                download_fn=fake_download,
                transcribe_fn=fake_transcribe,
                complete_fn=fake_complete,
            )

            self.assertEqual(artifacts.subtitle_source, "whisper")
            self.assertTrue(artifacts.source_subtitle_path.is_file())
            self.assertIn("这个视频没有自带字幕", artifacts.zh_srt_path.read_text(encoding="utf-8"))

    def test_skill_launcher_check_command(self) -> None:
        script = REPO_ROOT / ".agents" / "skills" / "video-zh-sub" / "scripts" / "run_pipeline.py"
        proc = subprocess.run(
            [sys.executable, str(script), "check", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        report = json.loads(proc.stdout)
        self.assertIn("yt_dlp", report)
        self.assertIn("ffmpeg", report)
        self.assertIn("llm_api_key_set", report)


if __name__ == "__main__":
    unittest.main()
