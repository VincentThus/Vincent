# video-zh-sub

一个用于下载外网视频并自动生成中英双语字幕（支持软字幕封装与硬字幕烧录）的 Agent Skill 与 Python CLI 工具。

## 核心能力

- **视频与字幕下载**：基于 `yt-dlp`，优先拉取人工字幕，其次尝试自动字幕，支持代理与浏览器 Cookies。
- **WebVTT 清洗与去重**：自动清理 YouTube 滚动字幕中的行内时间标签、HTML 实体与重复行。
- **Whisper 语音转录回退**：当视频无可用字幕时，自动通过 `ffmpeg` 提取 16kHz 单声道音频，调用本地 `faster-whisper`（或 `whisper` CLI）生成带时间轴的源字幕。
- **批量上下文翻译**：使用 Python 标准库调用任意 OpenAI 兼容接口（DeepSeek、OpenAI、Gemini 兼容端点、Ollama 等），按批次翻译并保留上下文一致性，支持缺行校验、自动重试与二分拆批兜底。
- **双语字幕与视频烧录**：同时生成纯中文字幕（`.zh.srt`）、中英双语字幕（`.bilingual.srt`）以及带样式的双语 ASS 字幕（`.bilingual.ass`），支持通过 `ffmpeg` 进行无损软字幕封装（MKV）或硬字幕烧录（MP4，已处理 Windows 滤镜路径转义）。
- **开箱即用的 Agent Skill**：内置 `.agents/skills/video-zh-sub/SKILL.md`，在 Antigravity 或兼容 Agent Skill 规范的客户端中打开仓库即可自动发现并调用。

## 目录结构

```text
.
├── .agents/skills/video-zh-sub/
│   ├── SKILL.md                  # Agent Skill 说明与触发规范
│   ├── references/providers.md   # 大模型接口配置参考
│   └── scripts/run_pipeline.py   # 免安装启动脚本
├── src/video_zh_sub/
│   ├── cli.py                    # 命令行入口 (check / run / translate / burn)
│   ├── config.py                 # 环境变量与 .env 配置加载
│   ├── downloader.py             # yt-dlp 下载与字幕优先级选择
│   ├── subtitles.py              # SRT/VTT 解析、去重与双语 SRT/ASS 渲染
│   ├── transcriber.py            # ffmpeg 音频提取与 Whisper 转录回退
│   ├── translator.py             # 分批 LLM 字幕翻译与严格 ID 对齐
│   ├── burner.py                 # ffmpeg 软封装与硬字幕烧录
│   └── pipeline.py               # 端到端编排器
└── tests/                        # 单元测试与 ffmpeg 实测
```

## 快速开始

### 1. 环境准备

需要本机已安装 Python 3.10+、`yt-dlp` 和 `ffmpeg`。如需在无字幕视频上启用本地语音转录，可额外安装 `faster-whisper`：

```bash
pip install yt-dlp faster-whisper
```

如需以可编辑模式安装 CLI 命令 `video-zh-sub`：

```bash
pip install -e .
```

也可以不安装，直接通过 `.agents/skills/video-zh-sub/scripts/run_pipeline.py` 运行。

### 2. 配置翻译接口

复制 `.env.example` 为 `.env` 并填写你的 API Key：

```env
LLM_API_KEY=your_api_key_here
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat
# VIDEO_PROXY=http://127.0.0.1:7890
```

更多服务商配置见 [.agents/skills/video-zh-sub/references/providers.md](.agents/skills/video-zh-sub/references/providers.md)。

### 3. 检查环境

```bash
python .agents/skills/video-zh-sub/scripts/run_pipeline.py check --json
```

### 4. 运行完整流程

下载视频并生成中英双语字幕文件：

```bash
python .agents/skills/video-zh-sub/scripts/run_pipeline.py run "https://www.youtube.com/watch?v=..." -o output
```

下载并直接烧录中英双语硬字幕到 MP4（可选 `--burn soft` 封装为 MKV 软字幕）：

```bash
python .agents/skills/video-zh-sub/scripts/run_pipeline.py run "https://www.youtube.com/watch?v=..." -o output --burn hard --proxy http://127.0.0.1:7890
```

仅翻译本地已有的 `.srt` 或 `.vtt` 字幕：

```bash
python .agents/skills/video-zh-sub/scripts/run_pipeline.py translate demo.en.vtt
```

仅将字幕烧录到本地视频：

```bash
python .agents/skills/video-zh-sub/scripts/run_pipeline.py burn demo.mp4 demo.bilingual.ass -o demo.zh.mp4 --mode hard
```

## 运行测试

项目内置标准库 `unittest` 测试套件（包含调用本机真实 `ffmpeg` 的合成视频字幕烧录测试）：

```bash
python -m unittest discover -s tests -v
```

## License

MIT
