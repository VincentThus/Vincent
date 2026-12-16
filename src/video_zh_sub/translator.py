"""Batch context-aware subtitle translator using an OpenAI-compatible LLM API."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Callable, Mapping, Sequence

from .config import PipelineConfig
from .subtitles import BilingualCue, SubtitleCue

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)

ChatCompletionFn = Callable[[list[dict[str, str]]], str]


def _build_system_prompt(target_lang: str) -> str:
    return (
        f"You are a professional video subtitle translator translating into {target_lang} "
        "(Simplified Chinese). Keep translations natural, concise, and faithful to the speaker's "
        "tone and technical terms. Never merge or split cue IDs. Return ONLY a valid JSON object "
        "mapping each string cue ID to its Chinese translation."
    )


def _build_user_prompt(
    batch: Sequence[SubtitleCue],
    previous_context: Sequence[BilingualCue],
) -> str:
    payload = {str(cue.index): cue.text for cue in batch}
    lines: list[str] = []
    if previous_context:
        ctx_items = [
            f"{cue.original_text} => {cue.translated_text}"
            for cue in previous_context[-3:]
        ]
        lines.append("Recent context (for terminology and pronoun consistency only, do NOT include in output):")
        lines.extend(f"- {item}" for item in ctx_items)
        lines.append("")
    lines.append("Translate the following subtitle JSON object values into Simplified Chinese.")
    lines.append("Return ONLY a JSON object with the exact same keys:")
    lines.append(json.dumps(payload, ensure_ascii=False, indent=2))
    return "\n".join(lines)


def parse_translation_json(raw_response: str, expected_ids: Sequence[int]) -> dict[int, str]:
    """Extract and validate a cue-id-to-translation mapping from LLM output."""
    cleaned = _CODE_FENCE_RE.sub("", raw_response.strip()).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]

    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("LLM response JSON must be an object mapping cue IDs to strings.")

    result: dict[int, str] = {}
    for cue_id in expected_ids:
        key = str(cue_id)
        if key not in data:
            raise ValueError(f"Missing cue ID {key} in translation output.")
        value = data[key]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Empty or non-string translation for cue ID {key}.")
        result[cue_id] = value.strip()
    return result


class OpenAICompatClient:
    """Zero-dependency HTTP client for OpenAI-compatible /chat/completions APIs."""

    def __init__(self, config: PipelineConfig) -> None:
        self.config = config

    def complete(self, messages: list[dict[str, str]]) -> str:
        if not self.config.llm_api_key:
            raise RuntimeError(
                "LLM_API_KEY is not configured. Set LLM_API_KEY (or OPENAI_API_KEY) "
                "in your environment or .env file."
            )
        endpoint = f"{self.config.llm_base_url.rstrip('/')}/chat/completions"
        body = json.dumps(
            {
                "model": self.config.llm_model,
                "temperature": 0.2,
                "messages": messages,
            }
        ).encode("utf-8")

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.llm_api_key}",
        }
        request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")

        if self.config.proxy:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler(
                    {"http": self.config.proxy, "https": self.config.proxy}
                )
            )
        else:
            opener = urllib.request.build_opener()

        with opener.open(request, timeout=self.config.request_timeout) as resp:
            raw = resp.read().decode("utf-8")
        payload = json.loads(raw)
        choices = payload.get("choices") or []
        if not choices:
            raise RuntimeError(f"Unexpected LLM API response with no choices: {raw[:300]}")
        content = choices[0].get("message", {}).get("content")
        if not isinstance(content, str):
            raise RuntimeError(f"Unexpected LLM message content: {raw[:300]}")
        return content


def translate_cues(
    cues: Sequence[SubtitleCue],
    config: PipelineConfig,
    complete_fn: ChatCompletionFn | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[BilingualCue]:
    """Translate subtitle cues in batches while preserving exact timing and alignment."""
    if not cues:
        return []

    caller = complete_fn or OpenAICompatClient(config).complete
    system_prompt = _build_system_prompt(config.target_lang)
    batch_size = max(1, int(config.batch_size))
    results: list[BilingualCue] = []

    for start_idx in range(0, len(cues), batch_size):
        batch = cues[start_idx : start_idx + batch_size]
        expected_ids = [cue.index for cue in batch]
        mapping = _translate_batch_with_retry(
            batch=batch,
            expected_ids=expected_ids,
            previous_context=results,
            system_prompt=system_prompt,
            caller=caller,
            max_retries=config.max_retries,
            sleep_fn=sleep_fn,
        )
        for cue in batch:
            results.append(
                BilingualCue(
                    index=cue.index,
                    start_ms=cue.start_ms,
                    end_ms=cue.end_ms,
                    original_text=cue.text,
                    translated_text=mapping[cue.index],
                )
            )

    return results


def _translate_batch_with_retry(
    batch: Sequence[SubtitleCue],
    expected_ids: Sequence[int],
    previous_context: Sequence[BilingualCue],
    system_prompt: str,
    caller: ChatCompletionFn,
    max_retries: int,
    sleep_fn: Callable[[float], None],
) -> Mapping[int, str]:
    last_error: Exception | None = None
    attempts = max(1, int(max_retries))
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": _build_user_prompt(batch, previous_context)},
    ]

    for attempt in range(attempts):
        try:
            raw = caller(messages)
            return parse_translation_json(raw, expected_ids)
        except (ValueError, json.JSONDecodeError, urllib.error.URLError, RuntimeError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                sleep_fn(min(2.0**attempt, 8.0))

    # Split failing multi-cue batch in half as a deterministic fallback before raising
    if len(batch) > 1:
        mid = len(batch) // 2
        left = _translate_batch_with_retry(
            batch=batch[:mid],
            expected_ids=[c.index for c in batch[:mid]],
            previous_context=previous_context,
            system_prompt=system_prompt,
            caller=caller,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
        )
        right = _translate_batch_with_retry(
            batch=batch[mid:],
            expected_ids=[c.index for c in batch[mid:]],
            previous_context=previous_context,
            system_prompt=system_prompt,
            caller=caller,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
        )
        combined = dict(left)
        combined.update(right)
        return combined

    raise RuntimeError(
        f"Failed to translate cue {expected_ids[0]} after {attempts} attempts: {last_error}"
    ) from last_error
