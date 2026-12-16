# LLM Provider Configuration Reference

`video-zh-sub` calls any OpenAI-compatible `/chat/completions` endpoint using Python's
standard library (`urllib.request`). Configure credentials via environment variables or
a local `.env` file in the working directory.

## DeepSeek (Default)

```env
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat
```

## OpenAI

```env
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

## Google Gemini (OpenAI-Compatible Endpoint)

```env
LLM_API_KEY=AIza...
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-2.5-flash
```

## Local Ollama

```env
LLM_API_KEY=ollama
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_MODEL=qwen2.5:14b
```

## Proxy and Cookies

- Set `VIDEO_PROXY=http://127.0.0.1:7890` (or pass `--proxy`) to route `yt-dlp` and API
  requests through a local HTTP/SOCKS5 proxy.
- Pass `--cookies-from-browser edge` or `--cookies-from-browser chrome` if a site
  requires login cookies.
