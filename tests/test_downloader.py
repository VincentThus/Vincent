"""Tests for yt-dlp command generation and subtitle language selection."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from video_zh_sub.config import PipelineConfig
from video_zh_sub.downloader import build_download_command, select_subtitle_file


class DownloaderTests(unittest.TestCase):
    def test_select_subtitle_prefers_english_and_explicit_lang(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fr = root / "clip.fr.vtt"
            en_vtt = root / "clip.en.vtt"
            en_srt = root / "clip.en.srt"
            ja_srt = root / "clip.ja.srt"
            for p in (fr, en_vtt, en_srt, ja_srt):
                p.write_text("dummy", encoding="utf-8")

            chosen_auto = select_subtitle_file([fr, en_vtt, en_srt, ja_srt], preferred_lang="auto")
            self.assertEqual(chosen_auto, en_srt)

            chosen_ja = select_subtitle_file([fr, en_vtt, en_srt, ja_srt], preferred_lang="ja")
            self.assertEqual(chosen_ja, ja_srt)

    def test_build_download_command_includes_proxy_and_cookies(self) -> None:
        cfg = PipelineConfig(
            proxy="http://127.0.0.1:7890",
            cookies_from_browser="chrome",
            source_lang="en",
        )
        cmd = build_download_command(
            url="https://example.com/watch?v=123",
            output_dir=Path("out"),
            config=cfg,
            include_auto_subs=True,
        )
        self.assertIn("--proxy", cmd)
        self.assertIn("http://127.0.0.1:7890", cmd)
        self.assertIn("--cookies-from-browser", cmd)
        self.assertIn("chrome", cmd)
        self.assertIn("--write-auto-subs", cmd)
        self.assertIn("en.*,en", cmd)


if __name__ == "__main__":
    unittest.main()
