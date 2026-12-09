# AI 故事阅读短视频平台 V8（混合图片 / Wan 视频 + 多角色 YoVoice TTS）

V8 在 V7 基础上增加多角色旁白/对白：一个视觉分镜可以包含多个有序语音事件，每个事件独立选择说话人和参考音色，分别生成原始 WAV，再按实际音频时长组装为分镜语音轨道。CLI 与 serve 两种 YoVoice 后端共享同一套任务清单和音色配置。

V5 同时修正了 CosyVoice 3 参考文本在 HTTP 请求中的传递方式：YoVoice v0.9.7 的 `Generation` 请求 Schema 明确声明顶层 `referenceText` 字段。serve 模式应将参考音频对应的原文放在 `referenceText`，不能把它放入 `modelOptions.cosyvoice3.reference_text`。

## 1. 当前完整流水线

```text
LLM 输出 story.json
  ├── voice_cast：全片声音角色
  └── shots[].voice_events：旁白/对白事件
            │
            ▼
prepare_tts.py
  └── build/tts_text/<event_id>.txt + tts_manifest
            │
            ▼
generate_tts.py（统一入口）
  ├── CLI：每个事件使用对应 --reference / --reference-text
  └── serve：每个事件使用对应 voiceId / referenceText
            │
            ▼
assets/voice_events/<event_id>.wav（原始事件音频）
            │
            ▼
Voice Timeline + Shot Audio Assembler
  ├── 按真实 WAV 时长计算起止时间
  ├── 按 pause_after_sec 插入停顿
  └── 输出 assets/voice/<shot_id>.wav
      + build/voice_timeline.json
            │
图片生成 ──> assets/images/<shot_id>.png
Wan I2V ───> assets/videos/<shot_id>.mp4（无音频）
            │
            ▼
subtitle_builder.py
  └── 使用事件级时间轴生成字幕
            │
            ▼
render.py + FFmpeg
  ├── 混合静态图 / Wan 视频和转场
  ├── 烧录字幕
  ├── 混合分镜语音、背景音乐和音效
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

确保 YoVoice CLI 在 PATH 中，或者在 `render_config.json` 中配置 `tts.cli_path` 的绝对路径。参考音频建议放在 `projects/<project>/assets/reference/`。

### 模型准备

- TTS：配置中默认示例为 `cosyvoice3-0.5b-q8`。CosyVoice3 需要参考音频；CLI 模式使用 `--reference`，并可使用 `--reference-text` 提供参考音频对应的准确文本。serve 模式会将参考音频上传到服务端音色库，并在生成请求中通过顶层 `referenceText` 传递参考原文。

## 3. 项目目录

```text
story_video_mvp/
├── prompts/story_generation_prompt.md
├── scripts/
│   ├── common.py
│   ├── camera_motion.py        # OpenCV 运镜
│   ├── prepare_tts.py          # story.json -> 逐语音事件 TXT / Manifest
│   ├── yovoice_utils.py        # CLI 调用、日志、重试、临时文件
│   ├── yovoice_serve_client.py # YoVoice serve HTTP 客户端
│   ├── generate_tts.py         # 唯一 TTS 入口：事件级 CLI / serve 双后端
│   ├── wan_video_client.py      # DashScope Wan 异步 HTTP 客户端
│   ├── generate_video.py        # Wan 2.6 I2V Flash 视频生成入口
│   ├── voice_events.py         # 多角色事件解析、校验与旧格式兼容
│   ├── voice_timeline.py       # 分镜语音拼接与事件级时间轴
│   ├── subtitle_builder.py     # voice_events -> 事件级 SRT
│   ├── validate.py              # 图片/视频/音频素材校验
│   ├── check_yovoice_serve.py  # serve 状态、模型和 API 检查
│   └── render.py               # FFmpeg 视频/字幕/音频合成
├── tests/
└── projects/demo/
    ├── story.json
    ├── render_config.json
    ├── assets/
    │   ├── videos/              # Wan 2.6 无声视频分镜
    │   ├── images/              # shot_001.png ...
    │   ├── voice_events/        # 每条旁白/对白事件原始 WAV
    │   ├── voice/               # 每个分镜组装后的 shot_001.wav ...
    │   ├── reference/           # narrator.wav / brother.wav / younger.wav
    │   ├── music/
    │   └── sfx/
    └── build/
        ├── tts_text/            # 每条语音事件 TXT
        ├── tts_manifest.csv     # 事件、说话人和文件映射
        ├── voice_timeline.json  # 事件级真实音频起止时间
        ├── tts_event_state.json # 事件输入指纹和缓存状态
        ├── subtitles.srt        # 无标点语义片段普通字幕
        ├── wan_video_jobs.json   # Wan 任务 ID / 参数指纹 / 状态
        ├── logs/                # 每次 YoVoice 调用 stdout/stderr
        ├── shots/               # OpenCV 运镜中间视频
        ├── yovoice_serve_state.json # serve voice 缓存、requestId 和任务状态
        ├── video_only.mp4
        ├── audio_mix.m4a
        └── final.mp4
```

## 4. 导出每条语音事件的 TTS 文本

```bash
python scripts/prepare_tts.py projects/demo
```

新格式使用 `voice_events[].id` 作为语音文件关联键：

```text
projects/demo/
├── build/tts_text/
│   ├── voice_001_001.txt
│   ├── voice_001_002.txt
│   └── ...
├── build/tts_manifest.csv
└── build/tts_manifest.json
```

Manifest 会记录 shot_id、event_id、speaker_id、语音类型、文本、停顿和预期文件路径。旧版只有 `shots[].narration` 的项目会自动适配为一个旁白事件，ID 自动生成为 `<shot_id>_narration`。

## 5. 多角色 YoVoice TTS（CLI / serve 双后端）

统一入口：

```bash
python scripts/prepare_tts.py projects/demo
python scripts/generate_tts.py projects/demo --all
```

生产单位是 `voice_event`，而不是 shot。每条事件独立生成原始 WAV；一个分镜的所有事件成功后，再按数组顺序拼接并按 `pause_after_sec` 插入静音，生成最终 `assets/voice/<shot_id>.wav`。真实事件起止时间写入 `build/voice_timeline.json`。

### 5.1 配置说话人音色

`story.json` 的 `voice_cast[].id` 与 `render_config.json` 的 `tts.voices` key 对应。示例：

```json
"tts": {
  "backend": "serve",
  "cli_path": "yovoice",
  "model": "cosyvoice3-0.5b-q8",
  "options": {
    "speed": 1.0
  },
  "voices": {
    "voice_narrator": {
      "reference": "assets/reference/narrator.wav",
      "reference_text": "旁白参考音频的准确原文",
      "options": { "speed": 1.0 }
    },
    "voice_brother": {
      "reference": "assets/reference/brother.wav",
      "reference_text": "哥哥参考音频的准确原文",
      "options": { "speed": 0.96 }
    },
    "voice_younger": {
      "reference": "assets/reference/younger.wav",
      "reference_text": "弟弟参考音频的准确原文",
      "options": { "speed": 1.02 }
    }
  },
  "text_dir": "build/tts_text",
  "event_output_dir": "assets/voice_events",
  "output_dir": "assets/voice",
  "timeout_sec": 1800,
  "retries": 0,
  "data_dir": null,
  "by_shot": {},
  "by_event": {},
  "serve": {
    "base_url": "http://127.0.0.1:8080",
    "token_env": "YOVOICE_API_TOKEN",
    "request_timeout_sec": 30,
    "generation_timeout_sec": 1800,
    "queue_wait_timeout_sec": 1800,
    "poll_interval_sec": 3,
    "busy_retry_interval_sec": 3,
    "model_options_key": "cosyvoice3"
  }
}
```

切换到 CLI 后端，只需要将 `"backend": "cli"`。角色参考音频、参考文本、options 和事件输出目录完全相同；只有调用方式不同。

- CLI：每条事件映射到 `yovoice generate --reference ... --reference-text ...`。
- serve：每种参考音频先上传到 `/v1/voices`，缓存返回的 `voiceId`；每条事件生成请求携带对应 `voiceId` 和顶层 `referenceText`。
- serve 服务只允许一个上传/生成任务占用引擎，本项目按事件串行提交，不并行调用。

配置覆盖顺序：全局默认 → `by_shot[shot_id]` → `voices[speaker_id]` → `by_event[event_id]`。options 对象会按 key 合并。一个角色可以在特定事件中覆盖语速或其他模型参数。

CosyVoice3 CLI 需要参考音频；serve 可使用 `voices.<speaker_id>.reference` 上传，也可通过 `voices.<speaker_id>.serve.voice_id` 或 `voices.<speaker_id>.voice_id` 使用已经存在的音色 ID。参考文本必须与对应参考音频实际录音内容一致。

### 5.2 生成命令

```bash
# 导出所有语音事件 TXT 与 manifest
python scripts/prepare_tts.py projects/demo

# 预览所有事件的 TTS 调用，不执行推理
python scripts/generate_tts.py projects/demo --all --dry-run

# 生成全部事件，并组装每镜最终语音轨道
python scripts/generate_tts.py projects/demo --all

# 只重做 shot_003 内的全部语音事件
python scripts/generate_tts.py projects/demo --shot shot_003 --force

# 批量失败时立即停止
python scripts/generate_tts.py projects/demo --all --fail-fast
```

### 5.3 输出文件与重试策略

```text
assets/
├── reference/
│   ├── narrator.wav
│   ├── brother.wav
│   └── younger.wav
├── voice_events/
│   ├── voice_001_001.wav
│   ├── voice_001_002.wav
│   └── ...
└── voice/
    ├── shot_001.wav
    ├── shot_002.wav
    └── ...

build/
├── tts_text/
├── tts_manifest.csv
├── tts_manifest.json
├── voice_timeline.json
└── yovoice_serve_state.json
```

已有且有效的事件 WAV 默认跳过；`--force` 才重新生成。单个事件生成失败时，不会组装覆盖该镜头的最终 WAV。只有所选镜头所有事件都准备好且组装成功，才会替换该镜头 WAV。没有语音事件的静默镜头会依据 `estimated_seconds` 生成静音 WAV，使视频渲染仍有明确时长。

## 6. 事件级字幕时间轴

字幕只使用普通 SRT，不做逐字高亮，也不调用语音识别模型。

生成字幕：

    python scripts/subtitle_builder.py projects/demo

生成文件为 `projects/demo/build/subtitles.srt`。新格式按每条 voice event 的真实 WAV 时长和 `start_sec` 定位字幕，再在事件内部按中文逗号、顿号、分号、冒号和句末标点切分。标点不进入画面，只用于辅助判断语义边界。没有事件时间轴时，旧版 narration 仍沿用按整镜 WAV 时长估算的兼容路径。

过长片段会继续拆分，单条字幕最多显示两行。竖屏渲染强制底部居中（Alignment=2），默认字号为 36，并允许项目在 12–160 范围内自行设置、每行最多 12 个字符，并把底部边距限制在 40–180 像素。最重要的是，烧录 SRT 时会把实际视频分辨率作为 libass 的 PlayResX/PlayResY 脚本信息传入 force_style，避免 SRT 使用默认 384×288 画布而导致字号和边距按 6.67 倍缩放。事件内部的字幕时间仍根据文本长度和标点停顿权重估算，但事件的起点、终点来自实测 WAV；全片时间再叠加分镜起点，并考虑 xfade 转场重叠。较短片段会在可读长度范围内合并，避免字幕一闪而过。

事件级方案不调用 ASR；事件之间的时间边界是实测音频时长，事件内部的词句边界仍是轻量级估算，不是逐字声学对齐。如果某句话朗读时有特别长或不规则的停顿，估算字幕可能与真实语音存在少量偏差。

常用配置：

    "subtitles": {
      "enabled": true,
      "burn_in": true,
      "output_srt": "build/subtitles.srt",
      "max_chars_per_line": 12,
      "font_name": "PingFang SC",
      "font_size": 36,
      "primary_colour": "&H00FFFFFF",
      "outline_colour": "&H99000000",
      "outline": 2,
      "shadow": 0.5,
      "alignment": 2,
      "margin_v": 100,
      "margin_l": 45,
      "margin_r": 45,
      "show_speaker_name": false
    }

alignment=2 表示底部居中。字幕烧录仍由 FFmpeg 的 subtitles（libass）滤镜完成，但项目不再生成带 Karaoke 标签的 ASS 文件。

## 7. 混合图片与 Wan 2.6 视频生成

项目采用混合视觉策略：每个分镜先生成一张图片，关键动作镜头再将该图作为 Wan 图生视频首帧，其余镜头直接使用静态图并由 OpenCV 轻微运镜。所有视频片段均为无声画面，旁白、背景音乐和音效仍由本地音频链路生成和混合。

### 7.1 分镜数据约定（Story schema 3.1）

`story.json` 的每个 shot 使用：

- `visual_mode: "video"`：使用 `assets/videos/<shot_id>.mp4`。
- `visual_mode: "image"`：使用 `assets/images/<shot_id>.png` 并执行 `camera_motion`。
- `image_prompt`：所有镜头都必须有。video 镜头用它生成 Wan 首帧；image 镜头用它生成最终静态画面。
- `video_prompt` / `video_negative_prompt` / `video_duration_sec`：仅 video 镜头需要。
- `continuity.frame_state`：仅 image 镜头需要，描述这张静态图中人物、道具和环境的确定状态。
- `continuity.start_state` / `continuity.end_state`：仅 video 镜头需要，分别描述 Wan 视频第一帧和预期最后一帧。
- `continuity.from_shot_id` / `relation` / `screen_direction` / `camera_axis` / `must_match`：用于描述镜头关系和状态约束。
- `continuity.context_shot_ids`：可选的前序镜头文字上下文索引，只能引用当前镜头之前的 shot ID，不表示加载图像文件。
- `continuity.wan_start_frame_source`：仅 video 镜头需要；只有紧邻前一镜也是 video 且关系为 `continuous_action` 时才可使用 `previous_video_last_frame`。

Scene 表示独立的故事空间，不是镜头。一个 Scene 可以包含多个不同景别/机位的 Shot；真正切换地点或室内外空间时建立新 Scene。每个 Shot 的 `scene_id` 必须对应 `scenes[].id`。

**图片生成 Agent 的连续性工作方式：** Agent 一次读取完整 `story.json`，在自己的文本上下文中解析 `continuity_bible`、角色、Scene、当前镜头状态和前序镜头状态。每次调用 T2I 时，通常只把当前镜头完整、自包含的 `image_prompt` 发送给图片模型；结构化 continuity 用于 Agent 的前置一致性检查和必要的短文本补充，不需要重复发送整份 JSON。项目不要求读取、编码或上传前序镜头图片/角色参考图，避免额外图像参考输入及 token/计费开销。由于没有图像参考，跨镜头细节一致性仍依赖角色身份锁定描述、Scene 空间设定、frame_state/start_state 和模型对文本约束的遵循。

当前仓库没有实现通用 T2I Agent/图片模型调用器；图片由外部 Agent 按上述协议生成。Python `validate.py` 负责校验 story.json 的结构和本地素材是否齐全，不会自动把 continuity 注入第三方图片 API。

Wan 生成器仍只使用当前镜头的 `video_prompt`、首帧图和视频参数；不会把完整状态对象重复拼接进 Wan 提示词，避免重复文本和无效 token。若设置 `previous_video_last_frame`，程序会提取上一段 MP4 最后一帧作为当前 Wan 首帧。

### 7.2 Wan API 配置

默认配置为：

- 模型：`wan2.6-i2v-flash`
- 分辨率：720P
- 单镜时长：5 秒（每个 shot 可单独设置 2-15 秒整数）
- 音频：`false`，必须显式关闭
- Prompt 扩展：默认关闭，避免模型擅自改写精心设计的动作/连续性提示词
- 区域：华北 2（北京）

北京区域官方标价：720P 无声视频 0.15 元/秒，5 秒约 0.75 元；1080P 无声视频 0.25 元/秒。新加坡区域对应约 0.183481 元/秒和 0.275221 元/秒。不同区域价格不同，控制台价格可能调整。项目默认将 `estimated_cost_per_second_rmb` 设为 null，此时按配置的地域和分辨率套用官方标价；如需自定义预估值，可填写数字。费用预估不代表账单报价。当前默认单项目预算上限 20 元；脚本会在提交任务前估算成本并拦截超预算任务。

在终端设置密钥和业务空间 ID（不要写入 JSON 或提交 Git）：

```bash
export DASHSCOPE_API_KEY="你的百炼 API Key"
export DASHSCOPE_WORKSPACE_ID="你的业务空间 ID"
```

如果你使用其他地域，修改 `video_generation.region`，或直接填写该地域的 `video_generation.base_url`。API Key、模型和 Endpoint 必须属于同一地域。

### 7.3 图片首帧与视频生成

先完成所有分镜的图片生成。**视频分镜也必须先生成对应的 `assets/images/<shot_id>.png` 首帧图**，因为 Wan 2.6 I2V Flash 使用图像作为视频第一帧。

先预览成本与任务：

```bash
python scripts/generate_video.py projects/demo --dry-run
```

生成全部视频分镜：

```bash
python scripts/generate_video.py projects/demo --all
```

只生成指定镜头：

```bash
python scripts/generate_video.py projects/demo --shot shot_003
```

强制重新生成：

```bash
python scripts/generate_video.py projects/demo --shot shot_003 --force
```

生成结果保存到 `assets/videos/shot_id.mp4`。任务 ID 和参数指纹保存到 `build/wan_video_jobs.json`，中断后可以再次运行脚本继续轮询，不会无故重复提交。Wan 任务查询 ID 和返回的临时视频 URL 有效期有限，脚本会在成功后立即下载到本地。

图生视频输入图片通过 Base64 data URI 直接传给 API，不需要额外配置公共图床或 OSS。图片应使用 JPG/JPEG/无透明通道 PNG/WEBP/BMP，且不超过 20 MB。API Token 仅从环境变量读取。

### 7.4 混合渲染

`render.py` 根据每个 shot 的 `visual_mode` 自动选择素材：

- `video`：读取 Wan MP4，去除模型可能附带的音轨，统一帧率/画幅，再参与 FFmpeg 转场。
- `image`：读取静态图片，沿用 OpenCV 运镜。
- 两种模式都使用同一套旁白时间轴、无标点语义片段字幕、转场和音频混合。

如果 Wan 视频短于旁白镜头时长，渲染器会定格最后一帧补齐，不会拉伸慢放整段动作。默认 `fallback_to_image=false`，避免视频生成失败时悄悄把关键镜头降级为静态图；如需优先保证整条视频可出片，可显式设置为 true。

`validate.py` 会分别检查静态图片、Wan 视频和旁白文件是否齐全。

官方文档：
- [Wan 2.6 图生视频使用指南](https://help.aliyun.com/zh/model-studio/image-to-video-guide)
- [Wan 图生视频 API 参数与异步任务说明](https://help.aliyun.com/zh/model-studio/legacy-image-to-video-api-reference/)
- [wan2.6-i2v-flash 模型价格](https://help.aliyun.com/zh/model-studio/wan2-6-i2v-flash)

## 8. 完整执行命令

```bash
# 1. 从 story.json 导出每条旁白/对白事件 TXT 与 Manifest
python scripts/prepare_tts.py projects/demo

# 2. 使用 render_config.json 中的 tts.backend 生成事件 WAV 并组装分镜语音轨道
python scripts/generate_tts.py projects/demo --all

# 3. 为已标记为 video 的关键分镜生成 Wan 2.6 无声视频（先准备每镜首帧图片）
python scripts/generate_video.py projects/demo --dry-run
python scripts/generate_video.py projects/demo --all

# 4. 检查图片、Wan 视频、WAV 和 FFmpeg 滤镜
python scripts/validate.py projects/demo

# 5. 按事件级时间轴生成无标点 SRT（render.py 也会自动生成）
python scripts/subtitle_builder.py projects/demo

# 6. 混合静态图运镜、Wan 视频、转场/字幕/音频
python scripts/render.py projects/demo
```

单镜返工时只需重做对应阶段：

```bash
# 修改 shot_002 中的某句对白/旁白后重新导出并生成该镜全部事件
python scripts/prepare_tts.py projects/demo
python scripts/generate_tts.py projects/demo --shot shot_002 --force

# 再合成整条视频
python scripts/render.py projects/demo
```

## 9. TTS 耗时与批量处理策略

YoVoice CLI 模式下，每条语音事件通过 CLI 单独提交，重复执行 `generate` 可能反复加载模型。因此 CLI 后端的 `--all` 是顺序批处理器，逐事件生成原始 WAV，再按分镜组装，不是单次加载模型后生成全部事件。

serve 后端通过一个常驻 HTTP 服务复用已初始化的推理引擎；同一个服务可以按 voiceId 切换不同说话人的参考音色。上传音色与语音事件生成按序执行，服务繁忙时客户端等待重试。总耗时还包括 HTTP 提交、轮询、下载和首次参考音色上传开销。短分镜不保证 serve 一定比 CLI 快，必须使用相同文本、参考音频、参考文本、模型和参数实测。

推荐使用方式：

- 初次全量生成：`python scripts/generate_tts.py projects/demo --all`。
- 日常局部修改：`python scripts/generate_tts.py projects/demo --shot shot_00x`；文本、参考音色或 TTS 参数变化时，事件指纹会触发重新生成。
- 批量补齐缺失素材：再次执行 `--all`，仅当事件 WAV 有效且生成指纹未变化时才跳过。
- 确认要重做时才加 `--force`。
- 需要连续生成较多分镜、希望复用常驻模型时，选择 `tts.backend: "serve"`；只生成少量音频或希望沿用 CLI 时，选择 `tts.backend: "cli"`。

此前在参考文本尚未正确传入 serve 的阶段得到的 CLI/serve 耗时数据，不应作为同等输入条件下的性能对比。应在 referenceText 修复后重新测试。

## 10. 其他视频功能

V3 已有功能保持不变：

- OpenCV：`zoom_in`、`zoom_out`、`pan_left/right/up/down`、`zoom_pan`；采用绝对时间采样、亚像素仿射变换、smootherstep 和超采样。
- FFmpeg：`dissolve`、`wipeleft`、`slideleft`、`circleopen`、`pixelize`、`radial` 等 `xfade` 转场。
- 音频：每镜合成的多角色语音轨道、循环背景音乐、按 shot_id 和 offset_sec 定位的音效。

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
| 普通字幕显示不完整 | 调整 max_chars_per_line、font_size 和左右边距后重渲染 |
| 字幕与语音略有偏差 | 当前按文本长度和标点停顿估算；可优化分句，避免过长且不规则的停顿 |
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

测试包括 OpenCV 运镜轨迹、无标点语义字幕时间轴、Wan 静音参数与预算保护、透明首帧图片转换、上一镜尾帧接续约束、混合渲染的尾帧定格补齐、多说话人 schema 校验、CLI 角色音色映射、CLI 事件到分镜音频端到端模拟，以及 serve 多音色切换、任务恢复和分镜组装。

自动化测试使用模拟 CLI / HTTP 服务，不等同于真实模型推理。真实 TTS 和音色一致性仍需在安装了 YoVoice / CosyVoice3 的 Mac 上验证。

## 13. YoVoice 常驻 serve 模式

V6 支持两种 TTS 后端，统一由 `generate_tts.py` 调用：

- `tts.backend: "cli"`：沿用逐条 `yovoice generate`。
- `tts.backend: "serve"`：通过 YoVoice 官方 HTTP API 调用常驻推理服务；服务端进程复用已初始化的推理引擎。

YoVoice 在本项目中只负责 TTS；事件之间的字幕时间使用实测 WAV 时长和事件起点；事件内部的字幕切分时间按文本长度与标点停顿估算，不需要 ASR。

### 13.1 serve 模式的关键限制

1. `serve` 独占其 `--data-dir`。同一数据目录不能同时被桌面 App、其他 CLI 命令或第二个 serve 进程使用。
2. HTTP 服务一次只处理一个上传或生成任务，不维护服务端队列；本项目客户端会串行提交每个 voice event，并在服务繁忙时重试。
3. 本项目只使用 HTTP API 的 TTS 参考音色上传、任务提交 / 查询和音频下载端点，不调用任何转写端点。
4. 不需要下载、配置或加载 Qwen3-ASR 模型；YoVoice 同时承担旁白和角色对白 TTS。
5. 每条语音事件使用 32 位十六进制 `requestId`。项目将 requestId、完整请求指纹和任务状态写入 `build/yovoice_serve_state.json`，便于中断后恢复查询/下载；事件参数变化或强制重做时使用新的 requestId。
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
# 单个 shot（生成该镜内全部 voice_events）
python scripts/generate_tts.py projects/demo --shot shot_001

# 批量 voice events（serve 后端严格串行）
python scripts/generate_tts.py projects/demo --all

# 强制重做单个 shot 内全部语音事件
python scripts/generate_tts.py projects/demo --shot shot_001 --force
```

客户端策略：

- 已有且有效、且事件指纹未变化的 WAV 默认跳过；文本、参考音色文件、模型或参数变更会触发重新生成，`--force` 则无条件重做。
- 上传的参考音色按服务地址、参考音频路径和 SHA-256 缓存；所有事件均按 speaker_id 选择 voiceId。
- 每个 voice event 一个 `requestId`；网络断开或脚本退出后再次执行，会尝试恢复同一事件的任务状态。
- 服务繁忙（HTTP 409 busy）时按 `busy_retry_interval_sec` 等待，直到 `queue_wait_timeout_sec` 超时。
- 任务运行期间按 `poll_interval_sec` 轮询；完成后从 `downloadPath` 下载 WAV，校验 RIFF/WAVE，再原子替换目标文件。
- `--force` 会为新生成任务创建新 requestId；不要用旧 ID 修改参数，因为 API 会把不同参数的同 ID 请求视为冲突。

### 13.6 TTS 事件生成和分镜组装后直接渲染

全部 WAV 生成完成后，无需停止 serve，也无需运行 ASR。直接执行：

    python scripts/subtitle_builder.py projects/demo
    python scripts/render.py projects/demo

字幕优先读取 `build/voice_timeline.json`，按每条语音事件的真实 WAV 起止时间定位字幕；`subtitles.show_speaker_name=true` 时可给对白增加说话人名称。事件内部仍按语义和文本长度估算，无需 Qwen3-ASR。

### 13.7 端到端模拟 API 测试

当前自动化测试使用本地模拟 HTTP 服务，覆盖 CLI/serve 的角色配置、多个 voiceId 切换、参考音频缓存、异步任务提交/轮询/下载、事件音频拼接、静默镜头和事件级字幕定位：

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
