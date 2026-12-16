"""Tests for subtitle parsing, cleaning, deduplication, and bilingual rendering."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from video_zh_sub.subtitles import (
    BilingualCue,
    parse_subtitle_text,
    parse_timestamp,
    render_bilingual_ass,
    render_bilingual_srt,
    render_zh_only_srt,
)


class SubtitleTests(unittest.TestCase):
    def test_parse_timestamp_formats(self) -> None:
        self.assertEqual(parse_timestamp("00:01:02,345"), 62_345)
        self.assertEqual(parse_timestamp("01:02.5"), 62_500)
        self.assertEqual(parse_timestamp("01:00:00.050"), 3_600_050)

    def test_parse_youtube_rolling_vtt_deduplicates_lines(self) -> None:
        vtt = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:02.000 align:start position:0%
Hello <00:00:00.500><c>world &amp; friends</c>

00:00:02.000 --> 00:00:04.000
Hello world &amp; friends
Welcome to the tutorial.

00:00:04.050 --> 00:00:06.000
Welcome to the tutorial.
"""
        cues = parse_subtitle_text(vtt)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0].text, "Hello world & friends")
        self.assertEqual(cues[0].start_ms, 0)
        self.assertEqual(cues[0].end_ms, 2000)
        self.assertEqual(cues[1].text, "Welcome to the tutorial.")
        self.assertEqual(cues[1].start_ms, 2000)
        self.assertEqual(cues[1].end_ms, 6000)

    def test_render_bilingual_srt_and_ass(self) -> None:
        cues = [
            BilingualCue(
                index=1,
                start_ms=1000,
                end_ms=3500,
                original_text="Hello {world}",
                translated_text="你好，世界",
            )
        ]
        zh_srt = render_zh_only_srt(cues)
        self.assertIn("00:00:01,000 --> 00:00:03,500", zh_srt)
        self.assertIn("你好，世界", zh_srt)
        self.assertNotIn("Hello", zh_srt)

        bi_srt = render_bilingual_srt(cues, order="zh-top")
        self.assertIn("你好，世界\nHello {world}", bi_srt)

        bi_srt_orig_top = render_bilingual_srt(cues, order="orig-top")
        self.assertIn("Hello {world}\n你好，世界", bi_srt_orig_top)

        ass = render_bilingual_ass(cues, font_name="Microsoft YaHei", order="zh-top")
        self.assertIn("Style: Zh,Microsoft YaHei", ass)
        self.assertIn(r"Dialogue: 0,0:00:01.00,0:00:03.50,Zh,,0,0,0,,你好，世界\N{\rOrig}Hello \{world\}", ass)


if __name__ == "__main__":
    unittest.main()
