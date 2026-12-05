# AI 故事阅读短视频平台 V5（YoVoice CLI + 常驻 serve 双后端）

V5 在 V4（Python + OpenCV 运镜、FFmpeg 合成、YoVoice TTS 与逐字高亮字幕）基础上，增加 YoVoice 常驻 `serve` HTTP 后端，并保留 CLI 后端。两种后端统一通过 `scripts/generate_tts.py` 调度，由项目 `render_config.json` 中的 `tts.backend` 选择。

V5 同时修正了 CosyVoice 3 参考文本在 HTTP 请求中的传递方式：YoVoice v0.9.7 的 `Generation` 请求 Schema 明确声明顶层 `referenceText` 字段。serve 模式应将参考音频对应的原文放在 `referenceText`，不能把它放入 `modelOptions.cosyvoice3.reference_text`。

## 1. 当前完整流水线

```text
LLM 输出 story.json
       │
       ├── prepare_tts.py ──> build/tts_text/shot_001.txt ...
       │                           │
       │                           ▼
       │                 generate_tts.py（唯一 TTS 入口）
       │                           │
       │                    tts.backend 选择后端
       │                      ┌────┴────┐
       │                      │         │
       │                   CLI 模式   serve 模式
       │                      │         │
       │               yovoice generate  HTTP API
       │                      │         │
       │                      └────┬────┘
       │                           ▼
       │                 assets/voice/shot_001.wav ...
       │                           │
       │                           ▼
       │                 align_narration.py + YoVoice CLI
       │                 transcribe shot_001.wav --output .json
       │                           │
       │                           ▼
       │                 build/alignment/shot_001.json ...
       │                           │
       │                           ▼
       │                 subtitle_builder.py
       │                    ├── subtitles.ass（逐字 Karaoke）
       │                    └── subtitles.srt（对齐字幕）
       │                           │
静态图 ──> camera_motion.py / OpenCV ──┤
       │                           ▼
       └──────────────────> render.py + FFmpeg
                              ├── xfade 转场
                              ├── ASS / libass 字幕烧录
                              ├── 旁白、背景音乐、音效混合
                              └── final.mp4
```

## 2. 环境准备

建议 macOS Apple Silicon + Python 3.11/3.12 + YoVoice CLI/serve + FFmpeg。

```bash
brew install ffmpeg
ffmpeg -version
ffprobe -version
ffmpeg -hide_banner -filters | grep -E 'subtitles|ass|xfade'
yovoice --version
yovoice models list --json
```

FFmpeg 必须包含 `subtitles`/`ass`（libass）和 `xfade` 滤镜。OpenCV 运镜不依赖 `zoompan`。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

确保 YoVoice CLI 在 PATH 中，或者在 `render_config.json` 中配置 `tts.cli_path` / `alignment.cli_path` 的绝对路径。参考音频建议放在 `projects/<project>/assets/reference/`。

### 模型准备

- TTS：配置中默认示例为 `cosyvoice3-0.5b-q8`。CosyVoice3 需要参考音频；CLI 模式使用 `--reference`，并可使用 `--reference-text` 提供参考音频对应的准确文本。serve 模式会将参考音频上传到服务端音色库，并在生成请求中通过顶层 `referenceText` 传递参考原文。
- 时间戳：在 YoVoice 的 Settings → Models → Defaults 中，将语音识别默认模型设为 `qwen3-asr-0.6b-q8`。当前 `yovoice transcribe` CLI 根据 YoVoice 默认识别模型执行，脚本不会假设存在未经文档确认的 `--model` 参数。

## 3. 项目目录

```text
story_video_mvp/
├── prompts/story_generation_prompt.md
├── scripts/
│   ├── common.py
│   ├── camera_motion.py        # OpenCV 运镜
│   ├── prepare_tts.py          # story.json -> 逐镜 TXT
│   ├── yovoice_utils.py        # CLI 调用、日志、重试、临时文件
│   ├── yovoice_serve_client.py # YoVoice serve HTTP 客户端
│   ├── generate_tts.py         # 唯一 TTS 入口：按配置选择 CLI / serve
│   ├── align_narration.py      # 逐镜对齐 JSON
│   ├── subtitle_builder.py     # JSON -> ASS Karaoke + SRT
│   ├── validate.py
│   ├── check_yovoice_serve.py  # serve 状态、模型和 API 检查
│   └── render.py               # FFmpeg 视频/字幕/音频合成
├── tests/
└── projects/demo/
    ├── story.json
    ├── render_config.json
    ├── assets/
    │   ├── images/              # shot_001.png ...
    │   ├── voice/               # shot_001.wav ...
    │   ├── reference/           # shy_girl.wav（TTS 参考音频）
    │   ├── music/
    │   └── sfx/
    └── build/
        ├── tts_text/            # 每个分镜 TXT
        ├── alignment/           # 每个分镜 YoVoice JSON
        ├── subtitles.ass
        ├── subtitles.srt
        ├── logs/                # 每次 YoVoice 调用 stdout/stderr
        ├── shots/               # OpenCV 运镜中间视频
        ├── yovoice_serve_state.json # serve voice 缓存、requestId 和任务状态
        ├── video_only.mp4
        ├── audio_mix.m4a
        └── final.mp4
```

## 4. 一次性导出旁白 TXT

```bash
python scripts/prepare_tts.py projects/demo
```

生成：

```text
projects/demo/build/tts_text/
├── shot_001.txt
├── shot_002.txt
└── ...
```

`shot_id` 是整个流水线的关联键。TXT、WAV、对齐 JSON、图片全部使用同一个 ID。

## 5. YoVoice + CosyVoice3 自动生成 WAV

V5 只有一个正式 TTS 入口：

```bash
python scripts/generate_tts.py projects/demo --all
```

脚本读取 `projects/demo/render_config.json` 中的 `tts.backend`：

- `"cli"`：逐镜调用 `yovoice generate`。
- `"serve"`：调用 YoVoice 常驻 HTTP 服务。

不再使用独立的 `generate_tts_serve.py` 作为正式入口。

### 5.1 配置 `render_config.json`

CLI 和 serve 共用基础 TTS 配置。以下示例选择 serve 后端：

```json
"tts": {
  "backend": "serve",
  "cli_path": "yovoice",
  "model": "cosyvoice3-0.5b-q8",
  "reference": "assets/reference/shy_girl.wav",
  "reference_text": "欢迎来到空间站，系统已启动。",
  "options": {
    "speed": 1.0
  },
  "text_dir": "build/tts_text",
  "output_dir": "assets/voice",
  "timeout_sec": 1800,
  "retries": 0,
  "data_dir": null,
  "by_shot": {},
  "serve": {
    "base_url": "http://127.0.0.1:8080",
    "token_env": "YOVOICE_API_TOKEN",
    "request_timeout_sec": 30,
    "generation_timeout_sec": 1800,
    "queue_wait_timeout_sec": 1800,
    "poll_interval_sec": 3,
    "busy_retry_interval_sec": 3,
    "reference_voice_name": "story-narrator",
    "voice_id": null,
    "model_options_key": "cosyvoice3"
  }
}
```

切换为 CLI 后端，只需要将：

```json
"backend": "cli"
```

其余基础字段仍由同一个 `generate_tts.py` 读取。CLI 模式不需要 `serve` 子配置。

可配置字段：

| 字段 | 作用 |
|---|---|
| `backend` | TTS 后端，`cli` 或 `serve` |
| `cli_path` | YoVoice CLI 名称或绝对路径，供 CLI 后端使用 |
| `model` | 模型 ID，例如 `cosyvoice3-0.5b-q8` |
| `reference` | 参考音频，相对项目目录或绝对路径；CLI 通过 `--reference` 使用，serve 用于上传参考音色 |
| `reference_text` | 参考音频中实际说出的准确原文；CLI 映射为 `--reference-text`，serve 映射为 HTTP 顶层 `referenceText` |
| `voice` | 可选 CLI `--voice`，用于支持该参数的模型 |
| `voice_description` | 可选 CLI `--voice-description`；serve 是否支持取决于模型和 API Schema |
| `language` | 可选语言设置；serve 使用 HTTP `language` 字段 |
| `options` | 模型高级参数；CLI 映射为 `--option key=value`，serve 按 `model_options_key` 放入 `modelOptions` 的模型家族节点 |
| `extra_args` | 额外 CLI 参数数组；仅用于 YoVoice 确认支持的 CLI 参数 |
| `text_dir` | 逐镜 TXT 目录 |
| `output_dir` | WAV 输出目录 |
| `timeout_sec` | CLI 单次生成超时秒数 |
| `retries` | CLI 失败重试次数 |
| `data_dir` | 可选 YoVoice 数据目录，对应 CLI `--data-dir` |
| `by_shot` | 某个 shot 单独覆盖模型、参考音频、参考文本、语速等参数 |

`reference_text` 必须是参考音频中实际说出的文字，而不是当前分镜旁白。参考音频与文本不匹配，会影响语音克隆效果。

#### `by_shot` 分镜级覆盖

```json
"by_shot": {
  "shot_002": {
    "options": { "speed": 0.92 }
  }
}
```

`by_shot` 中配置的字段覆盖对应全局 TTS 字段。CosyVoice3 必须有有效的 `reference`（或在 serve 中配置有效 `voice_id`）；其他模型可依据各自要求使用 `reference`、`voice` 或 `voice_description`。

### 5.2 CLI 与 serve 的参考文本传递差异

两种后端读取同一份 `tts.reference_text`，但参数形式不同：

**CLI：**

```bash
yovoice generate \
  --model cosyvoice3-0.5b-q8 \
  --reference assets/reference/shy_girl.wav \
  --reference-text "欢迎来到空间站，系统已启动。" \
  --text-file build/tts_text/shot_001.txt \
  --output assets/voice/shot_001.wav
```

**serve：** 先通过 `POST /v1/voices?name=...` 上传参考音频，取得 `voiceId`；生成请求使用顶层 `referenceText`：

```json
{
  "text": "当前分镜旁白",
  "modelId": "cosyvoice3-0.5b-q8",
  "voiceId": "上传参考音频后返回的 voice ID",
  "referenceText": "欢迎来到空间站，系统已启动。",
  "modelOptions": {
    "cosyvoice3": {
      "speed": 1.0
    }
  }
}
```

这是 YoVoice v0.9.7 本机 `/docs/openapi.json` 的 `components.requestBodies.Generation` Schema 已确认的结构：

- `referenceText` 是 `Generation` 的顶层属性，描述为参考音频的文本转录。
- `modelOptions` 是独立的高级参数对象，按模型家族分组。
- `Generation` 的 `additionalProperties` 为 `false`，因此不要发送 Schema 未声明的顶层字段。
- 不要把参考文本放进 `modelOptions.cosyvoice3.reference_text`。该路径不是当前 v0.9.7 `Generation` Schema 声明的参考文本入口，曾导致 `paramsOutOfRange`。

注意大小写：HTTP 字段是 `referenceText`（驼峰命名）；项目配置字段仍是 `reference_text`（snake_case）。

### 5.3 只生成一个分镜

```bash
python scripts/generate_tts.py projects/demo --shot shot_001
```

### 5.4 批量生成全部分镜

```bash
python scripts/generate_tts.py projects/demo --all
```

批量默认遇到失败后继续处理其他分镜；需要遇错即停时：

```bash
python scripts/generate_tts.py projects/demo --all --fail-fast
```

检查执行计划，不实际调用 YoVoice：

```bash
python scripts/generate_tts.py projects/demo --all --dry-run
```

### 5.5 已有文件、强制重做与异常处理

- 默认策略是 **skip-existing**：`shot_001.wav` 已存在且有效就跳过，不重新消耗 TTS 推理时间。
- 需要重做某一个分镜：`python scripts/generate_tts.py projects/demo --shot shot_001 --force`。
- 全部强制重做：`python scripts/generate_tts.py projects/demo --all --force`。
- `--force` 不会先删除旧 WAV。脚本先让后端输出到临时 WAV，校验成功后再替换正式文件；失败时保留原有文件。
- CLI 后端会记录 YoVoice 命令、stdout、stderr、耗时和退出码。
- serve 后端会记录 `requestId`、任务状态与参数指纹；任务完成后下载 WAV，校验 RIFF/WAVE，再替换目标文件。
- YoVoice 返回非零退出码、HTTP 错误、超时、输出文件缺失或 WAV 头无效时，标记该 shot 失败并保留日志。

## 6. YoVoice 逐字时间戳生成

配置：

```json
"alignment": {
  "cli_path": "yovoice",
  "output_dir": "build/alignment",
  "expected_default_model": "qwen3-asr-0.6b-q8",
  "timeout_sec": 1800,
  "retries": 0,
  "extra_args": [],
  "data_dir": null
}
```

注意：`expected_default_model` 只是提醒和运行时提示；实际识别模型由 YoVoice 的默认模型设置决定。脚本调用的是：

```bash
yovoice transcribe assets/voice/shot_001.wav --output build/alignment/shot_001.json
```

单镜处理：

```bash
python scripts/align_narration.py projects/demo --shot shot_001
```

批量处理：

```bash
python scripts/align_narration.py projects/demo --all
```

强制重新对齐：

```bash
python scripts/align_narration.py projects/demo --shot shot_001 --force
```

每个 JSON 预期有以下结构：

```json
{
  "text": "清晨，小老鼠米米背上小背包。",
  "words": [
    {"word": "清", "start": 0.56, "end": 0.88},
    {"word": "晨", "start": 0.88, "end": 1.28}
  ],
  "captions": [
    {"start": 0.56, "end": 3.36, "text": "清晨，小老鼠米米背上小背包。"}
  ]
}
```

脚本按 `words[]` 的真实 `start/end` 创建逐字符时序。假如某个模型返回多字符 token，代码会在该 token 时间区间内均分字符时间；你现在实测的 Qwen3 ASR 0.6B 返回单字 token，因此不会触发该近似处理。

脚本以 TTS 实际朗读的文本为准绳：优先读取 `build/tts_text/shot_00x.txt`（缺失时回退 `story.json` 的 narration），与 JSON 的 `words[]` 逐字比对，标点差异不影响字符匹配。同位差异（如 ASR 把"家允"听成"嘉允"的同音字）会自动按 `tts_text` 修正回原文，时间戳保持不变，并打印 `[FIX]` 日志；`--force` 跳过已有 JSON 时同样会执行该修正。只有当 ASR 漏字或多识别字符、字符与时间映射不可信时，才保留识别文本并打印 `[WARN]`，此时请在成片前人工检查。`subtitle_builder.py` 的一致性警告保留为防御性检查（防止手工运行 `yovoice transcribe` 绕过本阶段）。

## 7. ASS 逐字高亮字幕

生成全部 ASS / SRT：

```bash
python scripts/subtitle_builder.py projects/demo
```

默认 `render_config.json` 已配置：

```json
"subtitles": {
  "enabled": true,
  "burn_in": true,
  "word_highlight": { "enabled": true },
  "output_ass": "build/subtitles.ass",
  "output_srt": "build/subtitles.srt",
  "font_name": "PingFang SC",
  "font_size": 64,
  "text_colour": "&H00FFFFFF",
  "highlight_colour": "&H0000D7FF",
  "outline_colour": "&H99000000",
  "outline": 3,
  "shadow": 0.8,
  "alignment": 2,
  "margin_v": 120,
  "margin_l": 60,
  "margin_r": 60,
  "max_chars_per_line": 16
}
```

- `word_highlight.enabled=true`：读取每个分镜 `build/alignment/<shot_id>.json`，生成 ASS Karaoke 逐字时间标签。
- `highlight_colour`：高亮填充色；`text_colour`：未高亮部分的颜色。
- 当前采用 ASS `\\kf`，每个汉字按其时间段渐进填充高亮色，已经读过的字符保持高亮，未读字符保持基础色，形成类似 Karaoke 的阅读进度效果。
- `alignment=2` 表示底部居中。竖屏建议字号约 56–72，具体应根据视频尺寸和字体试片调整。
- 同时输出对齐版 SRT；SRT 保留字幕文本和句段区间，但逐字高亮效果由 ASS 实现。
- `burn_in=true` 时，`render.py` 使用 FFmpeg `subtitles` 滤镜直接烧录 ASS。
- 如要退回普通句子字幕，将 `word_highlight.enabled` 设为 `false`，此时使用旧的文本长度估算 SRT；逐字对齐 JSON 不再是渲染必需项。

**字幕时间轴注意事项：** YoVoice JSON 的时间戳是相对于单段 WAV 的局部时间。字幕生成时会加上该分镜在最终视频/旁白时间轴中的起点；该起点考虑 xfade 重叠，不是简单累加 WAV 时长。

## 8. 完整执行命令

```bash
# 1. 从 story.json 生成分镜旁白 TXT
python scripts/prepare_tts.py projects/demo

# 2. 使用 render_config.json 中的 tts.backend 生成所有分镜 WAV
python scripts/generate_tts.py projects/demo --all

# 3. 生成每段 WAV 的逐字时间戳 JSON
python scripts/align_narration.py projects/demo --all

# 4. 检查图片、WAV、对齐 JSON 和 FFmpeg 滤镜
python scripts/validate.py projects/demo

# 5. 生成 ASS / SRT（render.py 也会自动生成）
python scripts/subtitle_builder.py projects/demo

# 6. OpenCV 运镜 + FFmpeg 转场/字幕/音频混合
python scripts/render.py projects/demo
```

单镜返工时只需重做对应阶段：

```bash
# 修改 shot_002 文本后重新生成该镜配音
python scripts/prepare_tts.py projects/demo
python scripts/generate_tts.py projects/demo --shot shot_002 --force

# 配音变化后必须重新对齐该镜
python scripts/align_narration.py projects/demo --shot shot_002 --force

# 再合成整条视频
python scripts/render.py projects/demo
```

## 9. TTS 耗时与批量处理策略

YoVoice CLI 模式下，重复执行 `generate` 命令可能反复加载模型。因此 CLI 后端的 `--all` 是顺序批处理器，不是单次加载模型后在同一个进程中连续生成全部 WAV。

serve 后端通过常驻 HTTP 服务复用已初始化的推理引擎，理论上可以避免每个 shot 都重新启动 CLI 和加载模型；但实际总耗时还包含 HTTP 提交、轮询、下载和首次参考音色上传开销。短分镜不保证 serve 一定比 CLI 快，必须使用相同文本、参考音频、参考文本、模型和参数实测。

推荐使用方式：

- 初次全量生成：`python scripts/generate_tts.py projects/demo --all`。
- 日常局部修改：`python scripts/generate_tts.py projects/demo --shot shot_00x --force`。
- 批量补齐缺失素材：再次执行 `--all`，已有 WAV 自动跳过。
- 确认要重做时才加 `--force`。
- 需要连续生成较多分镜、希望复用常驻模型时，选择 `tts.backend: "serve"`；只生成少量音频或希望沿用 CLI 时，选择 `tts.backend: "cli"`。

此前在参考文本尚未正确传入 serve 的阶段得到的 CLI/serve 耗时数据，不应作为同等输入条件下的性能对比。应在 referenceText 修复后重新测试。

## 10. 其他视频功能

V3 已有功能保持不变：

- OpenCV：`zoom_in`、`zoom_out`、`pan_left/right/up/down`、`zoom_pan`；采用绝对时间采样、亚像素仿射变换、smootherstep 和超采样。
- FFmpeg：`dissolve`、`wipeleft`、`slideleft`、`circleopen`、`pixelize`、`radial` 等 `xfade` 转场。
- 音频：逐镜旁白、循环背景音乐、按 shot_id 和 offset_sec 定位的音效。

背景音乐 / 音效配置沿用 V3：

```json
"audio": {
  "narration_volume": 1.0,
  "background_music": {
    "file": "assets/music/background.mp3",
    "volume": 0.12,
    "fade_out_sec": 1.5
  },
  "sound_effects": [
    {"shot_id": "shot_002", "file": "assets/sfx/bell.wav", "offset_sec": 0.4, "volume": 0.45}
  ]
}
```

## 11. 错误排查

| 现象 | 原因与处理 |
|---|---|
| `输出文件已存在` | 正常情况下脚本输出到唯一临时文件，不会撞正式文件；若直接手工执行 CLI，改文件名或先备份旧文件 |
| `yovoice` 找不到 | 配置 `cli_path` 绝对路径，或将 CLI 所在目录加入 PATH |
| `transcribe` 没有逐字时间戳 | 确认 YoVoice 默认识别模型是 Qwen3 ASR 0.6B/1.7B，且 CLI / engine 版本支持 JSON `words[]` |
| JSON 缺少 `words` | 脚本会失败而不写入最终对齐文件；检查日志和 YoVoice 模型配置 |
| narration 与识别文本不一致 | align 阶段以 `build/tts_text/shot_00x.txt` 为准逐字修正（`[FIX]`，时间戳不变）；出现"无法逐字对齐"`[WARN]` 时说明 ASR 漏字/多字，需人工检查该镜 |
| ASS 不显示中文 | 检查 macOS 字体名；可改成已安装的中文字体，并确认 FFmpeg 有 libass |
| ASS 字幕尺寸/位置不合适 | 调整 `font_size`、`margin_v`、`outline`、`max_chars_per_line` 后重渲染 |
| YoVoice CLI 超时 | 调大对应 `timeout_sec`；失败日志保存在 `build/logs/` |
| serve 返回 HTTP 400 `paramsOutOfRange` | 检查请求是否把参考文本放在顶层 `referenceText`；不要将其嵌入 `modelOptions.cosyvoice3.reference_text`；同时检查 `modelOptions` 中的模型参数是否符合当前模型要求 |
| serve 返回 `ConnectionRefusedError` | 检查 YoVoice serve 是否正在运行，以及 `base_url`、端口是否与 `127.0.0.1:8080` 一致 |
| serve 返回 401 / 403 | 检查服务启动时的 Token 与 `token_env` 指向的环境变量是否一致 |
| serve 生成成功但音色与 CLI 不同 | 确认 `reference` 音频相同、`reference_text` 与录音原文完全一致，且 HTTP 请求确实包含顶层 `referenceText`；再比较模型和 `speed` 等设置 |

## 12. 测试

```bash
python -m py_compile scripts/*.py tests/*.py
python -m unittest discover -s tests -v
```

测试包括 OpenCV 运镜轨迹、ASS 逐字时间轴，以及模拟 YoVoice CLI / HTTP API 验证单镜生成、单镜转写、已有文件跳过、`--force` 安全替换、参考音色上传与缓存、任务提交 / 轮询 / WAV 下载等。

自动化测试使用模拟 CLI / HTTP 服务，不等同于真实模型推理。真实 TTS / ASR 和音色一致性仍需在安装了 YoVoice 和对应模型的 Mac 上验证。

## 13. YoVoice 常驻 serve 模式

V5 支持两种 TTS 后端，统一由 `generate_tts.py` 调用：

- `tts.backend: "cli"`：沿用逐条 `yovoice generate`。
- `tts.backend: "serve"`：通过 YoVoice 官方 HTTP API 调用常驻推理服务；服务端进程复用已初始化的推理引擎。

### 13.1 serve 模式的关键限制

1. `serve` 独占其 `--data-dir`。同一数据目录不能同时被桌面 App、其他 CLI 命令或第二个 serve 进程使用。
2. HTTP 服务一次只处理一个上传或生成任务，不维护服务端队列；本项目客户端会串行提交每个 shot，并在服务繁忙时重试。
3. HTTP API 提供 TTS 参考音色上传、任务提交 / 查询和音频下载端点；当前公开端点列表没有转写端点。因此逐字对齐仍通过 `yovoice transcribe` CLI 完成。
4. 建议使用同一个 `~/.yovoice` 数据目录：先启动 serve 批量生成所有 WAV，停止 serve 后，再运行本地 `align_narration.py`。这样不用复制 CosyVoice3 和 Qwen3 ASR 模型。
5. 每个任务使用 32 位十六进制 `requestId`。项目将 requestId、参数指纹和任务状态写入 `build/yovoice_serve_state.json`，便于进程中断后恢复查询 / 下载。参数变化或强制重做时使用新的 requestId。
6. 服务默认只监听 `127.0.0.1:8080`。本地单机使用时不要改成 `0.0.0.0`；跨机器访问需妥善配置 Token，非可信网络必须使用 HTTPS。

### 13.2 启动 YoVoice 服务

先完全退出 YoVoice 桌面 App，确认没有其他 `yovoice` CLI 占用默认数据目录。打开终端 A：

```bash
export YOVOICE_API_TOKEN="$(openssl rand -hex 32)"
yovoice serve \
  --data-dir "$HOME/.yovoice" \
  --listen 127.0.0.1:8080 \
  --generation-timeout 30m
```

保持这个终端运行。Token 只保存在当前终端环境中，不要提交到项目 JSON 或 Git。

打开终端 B，设置同一个 Token：

```bash
export YOVOICE_API_TOKEN="在终端 A 中生成的同一个 Token"
```

检查端口是否监听：

```bash
lsof -nP -iTCP:8080 -sTCP:LISTEN
```

检查服务状态：

```bash
curl -sS \
  -H "Authorization: Bearer $YOVOICE_API_TOKEN" \
  http://127.0.0.1:8080/v1/status
```

如果出现 `ConnectionRefusedError`，说明当前没有进程监听该地址 / 端口；先恢复 `yovoice serve`，再检查 API。

### 13.3 检查服务、模型与 Generation Schema

运行项目检查脚本：

```bash
python scripts/check_yovoice_serve.py projects/demo
```

还可以直接查看运行中服务的接口文档：

```text
http://127.0.0.1:8080/docs/
http://127.0.0.1:8080/docs/openapi.json
```

YoVoice v0.9.7 的生成请求在 OpenAPI 中通过 `components.requestBodies.Generation` 定义。`PUT /v1/jobs/{requestId}` 和 `POST /v1/generate` 都引用该请求体。由于路径操作可能只显示：

```json
{
  "requestBody": {
    "$ref": "#/components/requestBodies/Generation"
  }
}
```

检查字段时需要继续解析 `$ref`，再查看 Generation 的 `content.application/json.schema.properties`，不能只读取路径操作中的直接 `properties`。

当前已在本机 v0.9.7 Schema 中确认：

- `referenceText` 是 Generation 顶层字段，描述为 `Transcript of the reference audio`。
- `modelOptions` 是按模型家族分组的高级参数对象。
- Schema 设置 `additionalProperties: false`，未知顶层字段会被拒绝。

因此，本项目 serve 客户端将 `tts.reference_text` 映射为 HTTP 顶层 `referenceText`。不要再配置旧的 `reference_text_field: "auto"`，也不要把参考文本塞入 `modelOptions.cosyvoice3.reference_text`。

### 13.4 切换项目到 serve 后端

在 `projects/demo/render_config.json` 中设置：

```json
"tts": {
  "backend": "serve",
  "model": "cosyvoice3-0.5b-q8",
  "reference": "assets/reference/shy_girl.wav",
  "reference_text": "欢迎来到空间站，系统已启动。",
  "options": {
    "speed": 1.0
  },
  "serve": {
    "base_url": "http://127.0.0.1:8080",
    "token_env": "YOVOICE_API_TOKEN",
    "request_timeout_sec": 30,
    "generation_timeout_sec": 1800,
    "queue_wait_timeout_sec": 1800,
    "poll_interval_sec": 3,
    "busy_retry_interval_sec": 3,
    "reference_voice_name": "story-narrator",
    "voice_id": null,
    "model_options_key": "cosyvoice3"
  }
}
```

说明：

- `reference` 会通过 `POST /v1/voices?name=...` 上传到服务端音色库；上传成功后返回的 voice ID 会缓存到 `build/yovoice_serve_state.json`，后续 shot 复用，不会重复上传参考音频。
- `reference_text` 必须是该参考音频中实际说出的原文。生成请求会将它作为顶层 `referenceText` 发送。
- `options` 是模型高级参数，在 serve 请求中放入 `modelOptions`，并由 `model_options_key` 指定模型家族节点。当前 CosyVoice3 示例使用 `cosyvoice3`。
- 如果已经在服务端准备好音色，可直接设置 `serve.voice_id`；此时客户端不需要重新上传参考音频。请确认该 voice ID 对应的参考音色与 `reference_text` 一致。
- `token_env` 指向环境变量名称，不是 Token 本身。避免把真实 Token 写入 `render_config.json`。
- 旧配置中的 `reference_text_field` 已不再使用，应从 `serve` 子配置中删除。

### 13.5 单个或批量生成

CLI 和 serve 完全使用相同命令：

```bash
# 单个 shot
python scripts/generate_tts.py projects/demo --shot shot_001

# 批量 shot（serve 后端严格串行）
python scripts/generate_tts.py projects/demo --all

# 强制重做单个 shot
python scripts/generate_tts.py projects/demo --shot shot_001 --force
```

客户端策略：

- 已有且有效的 WAV 默认跳过；`--force` 才重做。
- 上传的参考音色按参考音频文件 SHA-256 缓存，同一项目后续分镜复用 voice ID。
- 每个 shot 一个 `requestId`；网络断开或脚本退出后再次执行，会尝试恢复同一 requestId 的任务状态。
- 服务繁忙（HTTP 409 busy）时按 `busy_retry_interval_sec` 等待，直到 `queue_wait_timeout_sec` 超时。
- 任务运行期间按 `poll_interval_sec` 轮询；完成后从 `downloadPath` 下载 WAV，校验 RIFF/WAVE，再原子替换目标文件。
- `--force` 会为新生成任务创建新 requestId；不要用旧 ID 修改参数，因为 API 会把不同参数的同 ID 请求视为冲突。

### 13.6 生成结束后执行对齐

全部 WAV 生成完成后，回到终端 A 按 `Ctrl-C` 停止 serve。确认服务进程退出，再在终端 B 执行：

```bash
python scripts/align_narration.py projects/demo --all
python scripts/subtitle_builder.py projects/demo
python scripts/render.py projects/demo
```

`align_narration.py` 继续使用同一个 `$HOME/.yovoice` 数据目录中的 Qwen3 ASR 模型。不要在 serve 正运行时对同一数据目录启动 `yovoice transcribe`，服务独占数据目录。

如果希望服务和 ASR CLI 并行运行，只能使用不同 `--data-dir`，并在两个目录中分别安装所需模型；这通常会占用额外磁盘空间，不是当前故事 MVP 的首选。

### 13.7 端到端模拟 API 测试

当前自动化测试使用本地模拟 HTTP 服务，覆盖认证、参考音色上传、异步任务提交 / 轮询、下载 WAV、参考文本参数传递、音色缓存及强制重做逻辑：

```bash
python -m unittest discover -s tests -v
```

模拟 API 测试验证的是客户端请求和状态管理逻辑，不代表已经在所有 YoVoice 版本上完成真实模型推理。真实生成仍需要在安装了 YoVoice、CosyVoice3 模型的 Mac 上验证。

### 13.8 在 Mac mini M4 上比较 CLI 与 serve 耗时

选择相同的 3–5 个分镜，确保 WAV 都会被重新生成。两次测试必须使用相同旁白文本、参考音频、参考文本、模型和 `speed` 等参数：

```bash
# A. render_config.json: tts.backend = "cli"
/usr/bin/time -p python scripts/generate_tts.py projects/demo --all --force

# B. render_config.json: tts.backend = "serve"，并先启动 yovoice serve
/usr/bin/time -p python scripts/generate_tts.py projects/demo --all --force
```

记录两次的 `real` 时间。serve 第一个 shot 可能包含模型冷启动和首次参考音色上传；后续 shot 更能体现常驻模型复用收益。两次测试都应确认参考文本确实传递成功，不能拿未带 `referenceText` 的旧测试结果进行速度或音质比较。

如果 YoVoice Engine Runtime 配置了空闲卸载时间，长时间不发送任务后模型可能被卸载。建议在连续批量生成前检查 YoVoice 的 Engine Runtime 设置；不要给 `serve` 命令添加未经当前版本文档确认的参数。
