"""Tests for ffmpeg subtitle burn-in and soft muxing."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from video_zh_sub.burner import (
    build_hardsub_command,
    build_softsub_command,
    burn_subtitles,
    escape_ffmpeg_filter_path,
)
from video_zh_sub.subtitles import BilingualCue, render_bilingual_ass


class BurnerTests(unittest.TestCase):
    def test_escape_ffmpeg_filter_path_escapes_colon_and_brackets(self) -> None:
        raw = Path("C:/videos/demo [abc]/sub.bilingual.ass")
        escaped = escape_ffmpeg_filter_path(raw)
        self.assertIn(r"\:", escaped)
        self.assertIn(r"\[abc\]", escaped)
        self.assertNotIn("\\/", escaped)

    def test_build_commands(self) -> None:
        hard = build_hardsub_command(Path("in.mp4"), Path("sub.ass"), Path("out.mp4"))
        self.assertIn("-vf", hard)
        self.assertTrue(any(arg.startswith("ass=filename='") for arg in hard))

        soft = build_softsub_command(Path("in.mp4"), Path("sub.ass"), Path("out.mkv"))
        self.assertIn("-c:s", soft)
        self.assertIn("ass", soft)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_real_ffmpeg_hardsub_and_softsub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "clip [test123]"
            root.mkdir(parents=True, exist_ok=True)
            input_mp4 = root / "sample.mp4"
            ass_path = root / "sample.bilingual.ass"

            # Synthesize a tiny 1-second video + silent audio track using real ffmpeg
            gen = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=320x240:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=r=16000:cl=mono",
                    "-shortest",
                    "-c:v",
                    "libx264",
                    "-c:a",
                    "aac",
                    str(input_mp4),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(gen.returncode, 0, msg=gen.stderr)

            ass_content = render_bilingual_ass(
                [
                    BilingualCue(
                        index=1,
                        start_ms=0,
                        end_ms=900,
                        original_text="Hello world",
                        translated_text="你好，世界",
                    )
                ]
            )
            ass_path.write_text(ass_content, encoding="utf-8")

            hard_out = root / "sample.hard.mp4"
            burn_subtitles(input_mp4, ass_path, hard_out, mode="hard", preset="ultrafast")
            self.assertTrue(hard_out.is_file())
            self.assertGreater(hard_out.stat().st_size, 1000)

            soft_out = root / "sample.soft.mkv"
            burn_subtitles(input_mp4, ass_path, soft_out, mode="soft")
            self.assertTrue(soft_out.is_file())
            self.assertGreater(soft_out.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
