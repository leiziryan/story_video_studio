# AI 故事阅读短视频平台 V8（混合图片 / Wan 视频 + 多角色 YoVoice TTS）

> [工作台手动生产流程](web/README.md) · 默认画布 1024×1344（16:21 竖版），帧率 24 fps。新建样例默认 SpriteKit。Agent 仅生成故事 JSON 和用户指定的动画镜头。手动导入 MP4 后再合成。下文 Wan 流程仅用于选择 Wan 的项目。

> 本地可视化工作台：运行 `bash web/start.sh --setup`，然后打开 [127.0.0.1:8000](http://127.0.0.1:8000)。详见[工作台使用与维护](web/README.md)。

V8 在 V7 基础上增加多角色旁白/对白：一个视觉分镜可以包含多个有序语音事件，每个事件独立选择说话人和参考音色，分别生成原始 WAV，再按实际音频时长组装为分镜语音轨道。CLI 与 serve 两种 YoVoice 后端共享同一套任务清单和音色配置。

本项目的 TTS 仅采用 IndexTTS 2.5 Q8。每个声音角色固定映射一份参考音频；每条语音事件可独立设置 `emotion_text`、`emotion_weight` 和 `speed`，未指定的数值使用 `render_config.json` 中的项目默认值。CLI 与 serve 共用同一套事件清单和音色配置，不再适配其他 TTS 模型。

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
  ├── CLI：每个事件使用对应 --reference / --emotion-text
  └── serve：每个事件使用对应 voiceId / mode=text / emotionText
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

- TTS：仅使用 `index-2.5-q8`。每个 speaker 在 `tts.voices` 中配置固定参考音频；LLM 在每条 `voice_events[]` 中输出 `emotion_text`。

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
│   ├── voice_events.py         # 多角色事件解析与校验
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

Manifest 会记录 shot_id、event_id、speaker_id、语音类型、文本、`emotion_text`、最终生效的 `emotion_weight` / `speed`、停顿和预期文件路径。每个分镜必须提供 `voice_events`，静默镜头使用空数组。

## 5. 多角色 IndexTTS 2.5（CLI / serve 双后端）

统一入口：

```bash
python scripts/prepare_tts.py projects/demo
python scripts/generate_tts.py projects/demo --all
```

生产单位仍然是 `voice_event`，而不是 shot。每条事件独立生成原始 WAV；一个分镜的所有事件成功后，再按数组顺序拼接并按 `pause_after_sec` 插入静音，生成 `assets/voice/<shot_id>.wav`。真实事件起止时间写入 `build/voice_timeline.json`。

### 5.1 固定角色音色

`story.json` 的 `voice_cast[].id` 与 `render_config.json` 的 `tts.voices` key 对应。每个声音角色固定使用一份参考音频，同一角色的所有台词都复用这份音色。角色的 `voice_description` 只用于故事角色声音设定，不作为每条 TTS 请求的参数。

```json
"tts": {
  "backend": "cli",
  "cli_path": "yovoice",
  "model": "index-2.5-q8",
  "defaults": {
    "emotion_weight": 0.6,
    "speed": 1.0
  },
  "voices": {
    "voice_narrator": {
      "reference": "assets/reference/narrator.wav"
    },
    "voice_brother": {
      "reference": "assets/reference/brother.wav"
    },
    "voice_younger": {
      "reference": "assets/reference/younger.wav"
    }
  },
  "text_dir": "build/tts_text",
  "event_output_dir": "assets/voice_events",
  "output_dir": "assets/voice",
  "timeout_sec": 1800,
  "retries": 0,
  "data_dir": null,
  "serve": {
    "base_url": "http://127.0.0.1:8080",
    "token_env": "YOVOICE_API_TOKEN",
    "request_timeout_sec": 30,
    "generation_timeout_sec": 1800,
    "queue_wait_timeout_sec": 1800,
    "poll_interval_sec": 3,
    "busy_retry_interval_sec": 3
  }
}
```

CLI 与 serve 可以共用同一套 `voices`。CLI 必须为每个 speaker 提供本地 `reference` 文件；serve 可以上传该文件并缓存返回的 voiceId，也允许在对应 speaker 配置中提供已登记的 `voice_id`（或 `serve.voice_id`）。

### 5.2 单一事件情绪字段

新故事的每条 `voice_events[]` 必须包含 `emotion_text`，并可按需增加 `emotion_weight` / `speed`：

```json
{
  "id": "voice_002_001",
  "type": "dialogue",
  "speaker_id": "voice_brother",
  "text": "不好！前面好像有什么东西！",
  "emotion_text": "紧张、害怕，意识到危险就在眼前，心里十分慌张。",
  "emotion_weight": 0.78,
  "speed": 1.12,
  "pause_after_sec": 0.3
}
```

`emotion_text` 是供 IndexTTS 2.5 文本情绪分析模块使用的自然语言情绪描述，最多 500 字符，应表达主导情绪及情境原因，而不是罗列语速、音量等操作指令。平静台词也要给出简短明确的描述。`emotion_weight`（0.0-1.0）和 `speed`（0.5-2.0）是可选的事件级数值控制字段；省略时分别使用 `tts.defaults` 中的 0.6 和 1.0。LLM 不需要输出情绪向量、情绪参考音频、emotion mode 或独立 delivery 字段。

旧故事中的 `emotion` + `delivery` 会在 `voice_events.py` 归一化为 `emotion_text`。新提示词要求生成 `emotion_text`，并仅在需要偏离默认值时输出 `emotion_weight` / `speed`。

### 5.3 模型参数策略

项目固定使用 `index-2.5-q8`。生成时传递模型 ID、当前事件文本文件、当前 speaker 的固定参考音频、当前事件的 `emotion_text`、最终生效的 `emotion_weight` / `speed` 和输出 WAV 路径。

`emotion_weight` 通过 YoVoice CLI 的 `--emotion-strength` 或 Serve 的 `emotionStrength` 传递；`speed` 通过 `--speed` 或 Serve 的 `speed` 传递。其余 temperature、top-p、top-k、repetition penalty、max tokens、beam search、seed 和 IndexTTS 分段高级选项仍沿用 YoVoice / IndexTTS 默认值。CLI 通过 `--emotion-text` 自动进入 text 情绪模式，不需要额外传 `--emotion-mode text`。

CLI 实际调用形式：

```bash
yovoice generate \
  --model index-2.5-q8 \
  --text-file build/tts_text/voice_002_001.txt \
  --reference assets/reference/brother.wav \
  --emotion-text "紧张、害怕，意识到危险就在眼前，心里十分慌张。" \
  --emotion-strength 0.78 \
  --speed 1.12 \
  --output assets/voice_events/voice_002_001.wav
```

### 5.4 CLI / serve 后端差异

- CLI：每条事件调用 `yovoice generate`，用 `--reference` 指定角色音色。
- serve：每个 speaker 的参考音频先上传到 `POST /v1/voices` 并缓存返回的 voiceId；每条事件提交 `text`、`modelId`、`voiceId`、`mode: "text"`、`emotionText`、`emotionStrength` 和 `speed`。
- serve 的 `mode`、情绪描述和两个数值控制均为 Generation 请求顶层字段，不属于 `modelOptions`。
- 两种方式都省略其他合成参数，沿用 YoVoice 默认值；服务端与 CLI 使用相同的 IndexTTS 2.5 模型和情绪文本。
- serve 仍然串行提交任务；音色上传缓存、requestId 恢复、轮询、下载与 WAV 校验继续保留。

### 5.5 生成命令与缓存

```bash
python scripts/prepare_tts.py projects/demo

# 预览所有事件将执行的 CLI / serve 请求
python scripts/generate_tts.py projects/demo --all --dry-run

# 生成全部事件并组装各分镜语音轨道
python scripts/generate_tts.py projects/demo --all

# 只重做指定分镜内的全部语音事件
python scripts/generate_tts.py projects/demo --shot shot_003 --force
```

每条事件的缓存指纹包含文本、emotion_text、最终生效的 emotion_weight / speed、speaker、参考音频 SHA-256、模型与后端。改变台词、情绪描述、情绪强度、语速或参考音频会触发重新生成；参数未变化且 WAV 有效时默认跳过。只有某分镜内所有事件都可用时才会组装覆盖对应的分镜 WAV。

## 6. 事件级字幕时间轴

字幕只使用普通 SRT，不做逐字高亮，也不调用语音识别模型。

生成字幕：

    python scripts/subtitle_builder.py projects/demo

生成文件为 `projects/demo/build/subtitles.srt`。按每条语音事件 的真实 WAV 时长和 `start_sec` 定位字幕，再在事件内部按中文逗号、顿号、分号、冒号和句末标点切分。标点不进入画面，只用于辅助判断语义边界。有配音的镜头需要匹配的 `build/voice_timeline.json`，请先运行配音生成脚本。

过长片段会继续拆分，单条字幕最多显示两行。竖屏渲染强制底部居中（Alignment=2），默认字号为 36，并允许项目在 12–160 范围内自行设置、每行最多 12 个字符；底部边距 `margin_v` 可设置为 0–600 的整数，值越大，字幕距离画面底边越远、位置越向上。烧录 SRT 时会把实际视频分辨率作为 libass 的 PlayResX/PlayResY 脚本信息传入 force_style，避免 SRT 使用默认 384×288 画布而导致字号和边距按 6.67 倍缩放。事件内部的字幕时间仍根据文本长度和标点停顿权重估算，但事件的起点、终点来自实测 WAV；全片时间再叠加分镜起点，并考虑 xfade 转场重叠。较短片段会在可读长度范围内合并，避免字幕一闪而过。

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

alignment=2 表示底部居中。`margin_v` 的有效范围是 0–600，必须为整数；程序会拒绝越界或小数值，不再把配置静默压缩到 40–180。修改配置后，需重新运行 `python scripts/render.py projects/demo` 重新烧录最终视频；单独运行 `python scripts/subtitle_builder.py projects/demo` 只会重建 SRT，不会改变字幕画面位置。字幕烧录仍由 FFmpeg 的 subtitles（libass）滤镜完成，但项目不再生成带 Karaoke 标签的 ASS 文件。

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

`validate.py` 会分别检查静态图片、Wan 视频、语音事件 WAV 和分镜音轨是否齐全。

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

CLI / serve 性能比较必须使用相同台词、角色参考音频、emotion_text、emotion_weight 和 speed；serve 首次上传音色的耗时应单独记录。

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
| serve 返回 HTTP 400 | 检查请求是否包含顶层 `mode: "text"` 和 `emotionText`，以及 `voiceId` 是否属于已上传的参考音色 |
| serve 返回 `ConnectionRefusedError` | 检查 YoVoice serve 是否正在运行，以及 `base_url`、端口是否与 `127.0.0.1:8080` 一致 |
| serve 返回 401 / 403 | 检查服务启动时的 Token 与 `token_env` 指向的环境变量是否一致 |
| serve 生成成功但音色与 CLI 不同 | 确认 CLI 与 serve 使用同一 speaker 对应的参考音频、IndexTTS 2.5 模型和相同 emotion_text；检查 serve 请求中的 voiceId |

## 12. 测试

```bash
python -m py_compile scripts/*.py tests/*.py
python -m unittest discover -s tests -v
```

测试包括 OpenCV 运镜轨迹、无标点语义字幕时间轴、Wan 静音参数与预算保护、透明首帧图片转换、上一镜尾帧接续约束、混合渲染的尾帧定格补齐、多说话人 schema 校验、CLI 角色音色映射、CLI 事件到分镜音频端到端模拟，以及 serve 多音色切换、任务恢复和分镜组装。

自动化测试使用模拟 CLI / HTTP 服务，不等同于真实模型推理。真实 TTS 和音色一致性仍需在安装了 YoVoice / IndexTTS 2.5 Q8 的 Mac 上验证。

## 13. YoVoice 常驻 serve 模式（IndexTTS 2.5）

CLI 和 serve 共用 `scripts/generate_tts.py`。只需将 `render_config.json` 中的 `tts.backend` 设置为 `cli` 或 `serve`；模型、speaker 参考音频、台词、`emotion_text` 和最终生效的 `emotion_weight` / `speed` 均保持一致。

### 13.1 启动 YoVoice 服务

先完全退出 YoVoice 桌面 App，确认没有其他进程占用同一数据目录。终端 A：

```bash
export YOVOICE_API_TOKEN="$(openssl rand -hex 32)"
yovoice serve \
  --data-dir "$HOME/.yovoice" \
  --listen 127.0.0.1:8080 \
  --generation-timeout 30m
```

保持服务运行。终端 B 设置相同 Token：

```bash
export YOVOICE_API_TOKEN="终端 A 中生成的同一个 Token"
```

检查服务：

```bash
curl -sS -H "Authorization: Bearer $YOVOICE_API_TOKEN" \
  http://127.0.0.1:8080/v1/status
```

### 13.2 检查模型与接口字段

```bash
python scripts/check_yovoice_serve.py projects/demo
```

检查脚本会验证配置模型为 `index-2.5-q8`、服务是否能匹配该模型，以及 Generation Schema 是否包含 `text`、`modelId`、`voiceId`、`mode` 和 `emotionText`。

也可以查看：

- `http://127.0.0.1:8080/v1/models`
- `http://127.0.0.1:8080/docs/openapi.json`

### 13.3 serve 请求协议

每个 speaker 的固定参考音频通过 `POST /v1/voices` 上传一次，返回的 voiceId 按服务地址、参考音频路径和 SHA-256 缓存。后续事件按 speaker_id 复用对应 voiceId。

每条事件使用的 Generation 请求核心结构：

```json
{
  "text": "不好！前面好像有什么东西！",
  "modelId": "index-2.5-q8",
  "voiceId": "该角色对应的 voiceId",
  "mode": "text",
  "emotionText": "紧张、害怕，意识到危险就在眼前，心里十分慌张。"
}
```

`mode` 和 `emotionText` 位于 Generation 顶层。不要把它们放入 `modelOptions.index_tts2`。本项目不发送其他模型专属指令、采样参数或高级选项；IndexTTS 其余控制沿用 YoVoice 默认值。

### 13.4 运行与恢复

```bash
# 单个分镜（生成该镜内全部 voice_events）
python scripts/generate_tts.py projects/demo --shot shot_001

# 批量生成（serve 严格串行）
python scripts/generate_tts.py projects/demo --all

# 强制重做
python scripts/generate_tts.py projects/demo --shot shot_001 --force
```

客户端会缓存角色音色上传、为每条语音事件建立 requestId 和请求指纹、在网络中断后恢复原任务、在服务繁忙时重试、下载并校验 WAV，然后继续使用原有事件时间轴和分镜组装流程。

serve 独占其 `--data-dir`。同一数据目录不要同时被桌面 App、另一条 CLI 生成进程或第二个 serve 进程使用。默认只监听 `127.0.0.1`；不要在不可信网络中暴露无 TLS 的服务。

### 13.5 测试与真实推理

自动化测试使用模拟 CLI / HTTP 服务，验证请求字段、角色音色切换、上传缓存、任务恢复、事件 WAV 和分镜组装：

```bash
python -m py_compile scripts/*.py tests/*.py
python -m unittest discover -s tests -v
```

模拟测试不等同于真实模型推理。真实音色稳定性、情绪表现和 CLI / serve 音质一致性，仍需在安装 IndexTTS 2.5 Q8 的 YoVoice 环境中试听验证。

