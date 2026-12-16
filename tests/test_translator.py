"""Tests for batch LLM subtitle translation, retries, and split fallback."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from video_zh_sub.config import PipelineConfig
from video_zh_sub.subtitles import SubtitleCue
from video_zh_sub.translator import parse_translation_json, translate_cues


class TranslatorTests(unittest.TestCase):
    def test_parse_translation_json_strips_code_fence(self) -> None:
        raw = '```json\n{"1": "第一句", "2": "第二句"}\n```'
        parsed = parse_translation_json(raw, [1, 2])
        self.assertEqual(parsed, {1: "第一句", 2: "第二句"})

    def test_translate_cues_passes_context_across_batches(self) -> None:
        cues = [
            SubtitleCue(1, 0, 1000, "First line"),
            SubtitleCue(2, 1000, 2000, "Second line"),
            SubtitleCue(3, 2000, 3000, "Third line"),
        ]
        seen_prompts: list[str] = []

        def fake_complete(messages: list[dict[str, str]]) -> str:
            user_msg = messages[-1]["content"]
            seen_prompts.append(user_msg)
            if '"1"' in user_msg:
                return json.dumps({"1": "第一行", "2": "第二行"}, ensure_ascii=False)
            return json.dumps({"3": "第三行"}, ensure_ascii=False)

        cfg = PipelineConfig(batch_size=2, max_retries=1)
        result = translate_cues(cues, config=cfg, complete_fn=fake_complete, sleep_fn=lambda _: None)

        self.assertEqual(len(result), 3)
        self.assertEqual([c.translated_text for c in result], ["第一行", "第二行", "第三行"])
        # Second batch prompt should include previous translated context
        self.assertIn("First line => 第一行", seen_prompts[1])
        self.assertIn("Second line => 第二行", seen_prompts[1])

    def test_translate_cues_splits_batch_when_full_batch_fails(self) -> None:
        cues = [
            SubtitleCue(1, 0, 1000, "Alpha"),
            SubtitleCue(2, 1000, 2000, "Beta"),
        ]

        def flaky_complete(messages: list[dict[str, str]]) -> str:
            user_msg = messages[-1]["content"]
            if '"1"' in user_msg and '"2"' in user_msg:
                return '{"1": "缺失第二条"}'
            if '"1"' in user_msg:
                return '{"1": "阿尔法"}'
            return '{"2": "贝塔"}'

        cfg = PipelineConfig(batch_size=2, max_retries=1)
        result = translate_cues(cues, config=cfg, complete_fn=flaky_complete, sleep_fn=lambda _: None)
        self.assertEqual([c.translated_text for c in result], ["阿尔法", "贝塔"])


if __name__ == "__main__":
    unittest.main()
