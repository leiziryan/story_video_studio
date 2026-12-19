# 水彩绘本故事视频 · Python 手动生产

可以使用[本地工作台](web/README.md)或下列 CLI 分阶段制作。两者共用 Python 脚本。首次启动运行 `bash web/start.sh --setup`，日常运行 `bash web/start.sh`。默认展示 projects/demo 的 17 镜故事，包含 1 个动画镜头和 16 个静态镜头。示例提供故事、配置和参考声音，未预制分镜源码或成片。

## 如何与 Codex 交互

在仓库根目录打开 Codex 对话，按当前阶段发送一条自然语言请求。工作台顶部的「如何与 Codex 交互」会自动填入当前项目名和选中分镜的 ID。展开后可编辑示例并一键复制，粘贴到 Codex 对话中发送。复制本身不会启动任务。直接使用下文示例时，请替换项目名和镜头 ID。

### 1. 创作故事

> 创作一个适合 5～8 岁儿童的水彩绘本故事，约 90 秒，安排 4 个动画分镜。

这里的 4 个指动画镜头，故事还可以包含静态镜头。创作阶段只交付 `story.json`，配音和分镜制作由你另行启动。

### 2. 批量制作全部分镜

在本地生成配音并试听满意后，再发出制作请求。制作时优先复用已有背景，新背景优先用 AI 生成无角色水彩绘本图片，保存在 `assets/backgrounds/`。同场景的静态镜和动画共用背景，Python 负责角色、动作和动态效果。

> 按照 `moon_story` 的故事和实际配音时间线，制作全部静态图和动画分镜，生成并配置音效，为每个镜头输出带配音、音效和字幕的预览。保留可重跑的源码，先不要合成全片。

批量制作或重做全部分镜时，Codex 会先在对话中展示各场景背景图和所有出镜角色的 Python 实绘样图，然后暂停。你可以提出修改，或回复“背景和角色都确认，继续制作”。确认后才会制作正式分镜、音效和单镜预览。单镜和局部返工沿用原流程。

### 3. 检查动画分镜（可选）

看过单镜预览后，如果需要 Codex 帮你分析动作，可以指定镜头内的时间范围。时间从该镜头开头算起。

> 检查 `moon_story` 项目中 `shot_003` 的动作自然度，只分析第 2.5～4.5 秒小兔子拾取种子的动作。指出不自然的地方和对应时间，先不要修改。

只有你明确要求时，Codex 才会抽样分析指定范围的画面。工作台生成本地拼图不会触发 AI 审看。

### 4. 单分镜返工（按需）

如果已经知道要怎么改，可以跳过检查，直接说明修改目标和需要保留的内容。

> 只返工 `moon_story` 的 `shot_003`。让小兔子落地站稳，停一下再弯腰捧起种子。同步调整动作音效，保持角色造型、背景、配音和镜头总时长不变。先备份旧版，改完更新本镜预览。

分镜满意后，由你手动合成并审看最终成片。

## 1. 从故事到分镜预览

按 [故事提示词](prompts/story_generation_prompt.md) 生成 story.json。新目录可参考 configs/story.template.json，复制 configs/render_config.default.json 为项目的 render_config.json。根据 voice_cast 填写本地音色和服务配置。默认 1024×1344，24 fps。

```bash
source .venv/bin/activate
P=projects/moon_story
python scripts/prepare_tts.py "$P"
python scripts/generate_tts.py "$P" --all
```

试听 assets/voice。修改台词后重新 prepare_tts，再用 generate_tts.py "$P" --shot shot_003。首次使用新时间线格式时，重跑 generate_tts.py 以补齐签名，可复用有效的事件缓存。无需配音确认命令。

试听满意后，可按开头的[交互示例](#如何与-codex-交互)发起分镜制作。[视觉制作规范](prompts/visual_generation_prompt.md) 说明源码接口与保留旧版的方法。CLI 只执行已有的本地源码，无法独立创作角色。

```bash
python scripts/visuals.py "$P" prepare --all
# Codex 展示背景和角色样图，等用户确认两类效果后再编写每镜 render.py
python scripts/visuals.py "$P" render --all
python scripts/visuals.py "$P" preview --all
```

查看 build/previews/。批量 render 跳过已有素材，支持断点续跑。单镜修改前运行 backup --shot shot_003，改完用 render --shot shot_003 和 preview --shot shot_003。仅改字幕或混音可只运行 preview。单镜不含全片背景音乐与跨镜转场。以下步骤由用户另行启动。

```bash
python scripts/validate.py "$P"
python scripts/subtitle_builder.py "$P"
python scripts/render.py "$P"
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

## 3. 生产目录

每个故事独立放在 `projects/<项目名>/`。下例使用默认路径，文件和子目录随制作进度生成。

```text
projects/moon_story/
├── story.json                      故事、角色、场景、分镜和语音事件
├── render_config.json              画幅、配音、音效、字幕和合成配置
├── animation/
│   ├── shared/                     跨镜头复用的角色、动作和场景代码
│   ├── shots/shot_003/
│   │   ├── render.py               本镜 Python 渲染入口
│   │   ├── rendered_timing.json    上次渲染使用的配音节奏和时长
│   │   └── keyframes.json          动作关键点，供抽样检查使用
│   ├── sfx/                        音效生成源码
│   └── requirements.txt            项目专用依赖版本
├── assets/
│   ├── reference/                  参考音色
│   ├── voice_events/               每条语音事件的原始 WAV
│   ├── voice/                      每个分镜组装后的 WAV
│   ├── backgrounds/                可复用背景
│   ├── images/                     正式静态图，如 shot_002.png
│   ├── videos/                     正式无声动画，如 shot_003.mp4
│   └── sfx/                        混音使用的音效 WAV
├── history/shot_003/<时间戳>/       单镜返工前的源码和素材快照
└── build/
    ├── tts_manifest.json           配音任务清单
    ├── tts_event_state.json        配音缓存记录
    ├── voice_timeline.json         实测语音起止时间和分镜时长
    ├── visual_tasks/               每镜 JSON 任务
    ├── previews/shot_003.mp4       带配音、音效和字幕的单镜预览
    ├── review/shot_003/            按需生成的抽样拼图和清单
    ├── shots/                      合成阶段的中间视频
    ├── subtitles.srt               全片字幕
    └── final.mp4                   最终成片
```

**日常看预览**打开 `build/previews/`，正式合成使用 `assets/` 中的独立素材。需要返工时先备份，再修改 `animation/shots/<分镜 ID>/` 下的源码。

**保留与清理**请保留两个项目 JSON、`animation/`、`assets/` 和 `history/`。仓库根目录的 `.workbench/<项目名>/` 保存工作台的配置版本，恢复配置不会回滚媒体。预览、抽样拼图和合成中间片可以重新生成。不要整目录删除 `build/`，其中还存有配音时间线、缓存和成片。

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
  --emotion-strength=0.78 \
  --speed=1.12 \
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

在仓库根目录激活 `.venv` 后，两种后端都用 `--all --dry-run` 预览。预览会按需更新 `build/tts_text/` 下的台词文件，不提交合成请求，也不生成音频。

- **CLI** 先复制并执行输出开头的 `PROJECT_DIR=projects/demo`（以实际项目为准），再在同一终端执行选中的 `yovoice generate ...`。请确保 `yovoice` 在 `PATH` 中。
- **serve** 默认显示完整请求参数。每条待生成事件都有一行独立的 `python ... --serve-event ...` 命令，可直接复制执行，无需定义函数或变量。详见第 13.4 节。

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

先完全退出 YoVoice 桌面 App，确认没有其他进程占用同一数据目录。

在终端 A 生成并显示 Token，复制输出的值，稍后在终端 B 使用。

```bash
export YOVOICE_API_TOKEN="$(openssl rand -hex 32)"
echo $YOVOICE_API_TOKEN
```

复制后，在同一个终端 A 启动服务。

```bash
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
  "emotionText": "紧张、害怕，意识到危险就在眼前，心里十分慌张。",
  "emotionStrength": 0.6,
  "speed": 1.0
}
```

`mode` 和 `emotionText` 位于 Generation 顶层。不要把它们放入 `modelOptions.index_tts2`。本项目不发送其他模型专属指令、采样参数或高级选项；IndexTTS 其余控制沿用 YoVoice 默认值。

### 13.4 运行与恢复

#### 预览请求与生成单条语音

以下示例使用 `projects/demo`，项目的 `tts.backend` 设为 `serve`。在仓库根目录激活 `.venv` 后执行预览。

```bash
# 查看全部事件
python scripts/generate_tts.py projects/demo --all --dry-run

# 只查看一条语音事件
python scripts/generate_tts.py projects/demo --serve-event voice_007_001 --dry-run
```

预览默认向标准错误输出请求 URL、参考音频路径、输出路径和第 13.3 节所示的完整 JSON，无需加 `--verbose`。URL 中的 `{request_id}` 是占位符。若本地没有配置或缓存的 `voiceId`，预览也会用占位符，实际生成时才上传参考音频。

要生成某一条，只复制预览中对应的 `python` 命令。例如：

```bash
python scripts/generate_tts.py projects/demo --serve-event voice_007_001
```

这条命令按当前项目配置生成 `assets/voice_events/voice_007_001.wav`。已有有效缓存时默认跳过，追加 `--force` 可强制重做。实际提交时如需查看请求参数，可追加 `--verbose`。

**单条生成不会更新分镜音轨和时间轴。** 确认单条音频后，运行以下命令复用事件缓存并重新组装该分镜。

```bash
python scripts/generate_tts.py projects/demo --shot shot_007
```

#### 分镜与批量生成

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


## 可选的分镜抽样

在虚拟环境中用 `python -m pip install -r requirements.txt` 安装含 Pillow 的依赖。以下命令各自独立，仅读取正式动画分镜，生成本地拼图，不调用 AI。

```bash
python scripts/review_shots.py "$P" --all
python scripts/review_shots.py "$P" --shot shot_003 --detail
python scripts/review_shots.py "$P" --shot shot_003 --start 2.5 --end 4.5 --fps 10
```

常规模式按时长 ≤3、≤5、≤8、≤12、≤18、≤24 秒分别取 6、9、12、18、27、36 帧，更长时每秒约 1.5 帧。详查每秒 4 帧。局部加密使用镜内秒数 [start, end)，默认 10 fps，可选 8–12 fps。统一叠加范围内的动作节点与配音起止点，按实际帧号去重。缺少动作标记时仍可抽样，详见[动作关键点](prompts/visual_generation_prompt.md)。

每镜最近一次清单位于 build/review/<id>/review_manifest.json，pages 列出时间正序拼图，samples 保留从零开始的帧号、时间和完整标签。每页最多九格。视频指纹、采样参数与节点相同则复用缓存。用户自行审看最终成片。
