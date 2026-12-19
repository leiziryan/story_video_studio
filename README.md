# 水彩绘本故事视频 · Python 手动生产

可以使用[本地工作台](web/README.md)或下列 CLI 分阶段制作。两者共用 Python 脚本。首次启动运行 `bash web/start.sh --setup`，日常运行 `bash web/start.sh`，使用常驻配音时另开终端运行 `bash yovoice/start.sh`。默认展示 projects/demo 的 17 镜故事，包含 1 个动画镜头和 16 个静态镜头。示例提供故事、配置和参考声音，未预制分镜源码或成片。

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

Manifest 会记录 shot_id、event_id、speaker_id、语音类型、文本、`emotion_text`、最终生效的 `mode`、`emotion_weight`、`speed` 和 `seed`、停顿和预期文件路径。每个分镜必须提供 `voice_events`，静默镜头使用空数组。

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
  "backend": "serve",
  "cli_path": "yovoice",
  "model": "index-2.5-q8",
  "defaults": {
    "emotion_weight": 0.6,
    "speed": 1.0
  },
  "voices": {
    "voice_narrator": {
      "reference": "assets/reference/voice_narrator.wav",
      "mode": "text",
      "emotion_weight": 0.3,
      "speed": 0.95,
      "seed": 2026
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

#### 先选参考音频，再调参数

在工作台打开 [TTS 调试](web/README.md#tts-调试)，勾选多段参考，用相同文本和固定种子生成试听。也可以选择[参数批量对比](web/README.md#参数批量对比)，固定一段参考和正文，分别设置各组的模式、情绪描述、强度、语速和种子，一次生成多版试听。可以回填参数继续比较，或复制满意的角色配置。调试结果单独保存在项目的 `build/tts_lab/`，不会覆盖正式配音。

**同一角色的每句台词都受参考音频影响，即使使用 `mode: "text"` 也一样。** 如果多句旁白听起来都偏尖、平淡或急促，优先对比参考录音。只有个别句子不自然时，再按 [第 5.3 节](#53-如何调出自然的旁白与对白) 调整事件参数。

| 听什么 | 参考音频可能带来的影响 | 选型时怎么判断 |
|---|---|---|
| 音色和音区 | 说话人的音色、整体音高往往会保留 | 先听平静叙述，确认声音符合角色年龄感和故事氛围 |
| 音域和轻重 | 音调起伏、重音与轻读的反差可能延续 | 听关键词能否自然突出，句尾能否轻柔收住。音域更宽不一定更自然 |
| 语速和停顿 | 即使 `speed` 相同，换参考也可能改变整句时长和节奏 | 听长句能否自然分组，转折前是否留有余地。新文本的停顿位置和逐字语调仍会变化 |
| 情绪倾向 | 原声的兴奋、紧张或低落可能影响其他台词 | 用平静句和转折句各试一次，确认两种情境都合适 |

`text` 模式用 `emotion_text` 引导情绪，`speaker` 模式跟随参考音频的演绎并忽略文字情绪。`emotion_weight: 0.3` 不能解读成“参考情绪占 70%”。提高强度可能把整句音调抬高，未必能补出原声缺少的轻重变化。

**本项目的实测例子。** 对“米粒来到屋旁的池塘边。话还没出口，月亮就碎了！”固定同一惊讶描述、`text` 模式、强度 0.3、语速 1.0、种子 2026，仅更换录音。使用 `videocomp_narrator.aac` 时生成结果为 5.86 秒、音高中位数 309 Hz，使用 `voice_narrator.wav` 时为 4.47 秒、210 Hz。这说明参考选择会影响节奏和音区。两段录音来自不同样本，不能据此判断文件格式优劣，也不能凭音高判定真人感。

**如何试听选型**

1. 先挑两三段符合人设的自然讲述。优先单人、清晰、无配乐和明显混响的录音。儿童绘本旁白可选整体温和、句中有轻重变化和自然转折的片段。
2. 固定模型、正文、情绪描述、模式、强度、语速和种子，每轮只换参考。使用 serve 且配置了 `voice_id` 时，确认它指向候选音色，或移除该角色的已登记 ID 后再用本地 `reference`。仅换路径可能仍使用原音色。
3. 在相近播放响度下，先听音色是否合适，再听重音、停连和收尾。用同一组候选分别试平静句和转折句，优先选择两句都自然的录音。测试时另存样本，避免覆盖满意的配音。
4. 选定后再调 `emotion_text` 和 `emotion_weight`，换 `seed` 比较重音及收尾，最后用 `speed` 微调整体节奏。保持同一角色的参考稳定，避免前后镜头听起来像换了说话人。

### 5.2 单一事件情绪字段

新故事的每条 `voice_events[]` 必须包含 `emotion_text`，可单独覆盖 `mode`、`emotion_weight`、`speed`、`seed` 中的任意字段：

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

`emotion_text` 最多 500 字。用一句话写主导情绪和原因，例如“原本满心好奇，忽然发现月亮碎了，惊讶又有点不敢相信。”旧故事中的 `emotion` 和 `delivery` 会自动合并。新故事通常只填情绪描述，让控制参数继承角色设置。

### 5.3 如何调出自然的旁白与对白

**先选影响范围。** 同一角色多数台词都太快，就改 `render_config.json` 的 `tts.voices.<speaker_id>.speed`。只有一句太快，就在 `story.json` 对应的 `shots[].voice_events[]` 中写 `speed`。修改 `tts.defaults` 会影响所有没有单独设置该字段的角色和事件。

每个字段独立取值，优先级为 **单条事件 > 角色 > 项目默认 > 内置值**。删除单条字段即可恢复继承。旧项目未设置时沿用 `text`、`0.6`、`1.0`、自动种子。模板与 demo 的旁白采用 `text / 0.30 / 0.95 / 2026`，角色对白仍可按原配置演绎。

例如，下面这句只改语速和种子，仍继承旁白的 `text` 和 `0.30`。请保留原事件的 ID、正文、字幕和停顿等其他字段。

```json
{
  "id": "voice_001_001",
  "type": "narration",
  "speaker_id": "voice_narrator",
  "text": "每晚，小兔米粒都要跟月亮说两次晚安。",
  "emotion_text": "温柔而安心，这是米粒熟悉的睡前约定。",
  "speed": 0.9,
  "seed": 73,
  "pause_after_sec": 0.5
}
```

**试听时一次只改一个变量。** 先固定文本、参考音频和种子。选择有停顿和转折的一句，听句中是否过急、关键词是否突出、句尾是否自然收住。下面的数值是试听起点。

| 听到的问题 | 先试什么 | 如何判断 |
|---|---|---|
| 情绪方向不对 | 选 `mode: "text"`，把 `emotion_text` 改成“惊讶，水里的月亮突然碎了” | 先听情绪方向，再调强度。语速、音量指令不要写进描述 |
| 整句拔高、过于激动 | `emotion_weight` 从 0.6 降至 0.3，再按 0.05 微调，范围 0–1 | 听开头是否恢复平静，转折处是否还有变化 |
| 表达太平 | 保持 `text`，明确情境后试 0.35、0.40 | 如果整句都变尖，退回上一档。强度不等于音量 |
| 每句都说得太快或慢 | `speed` 范围 0.5–2，1 为原速。太快试 0.95、0.90，太慢往上加 0.05 | 句间留白不足只改 `pause_after_sec`，不要整体降速 |
| 同一句重音或收尾别扭 | 保持其余参数，分别试 `seed` 为 2026、73、42 | 选满意的那次，把整数留在事件里。数字大小与情绪强弱无关 |
| 希望跟随参考音频的演绎 | 临时把一句改成 `mode: "speaker"` | 保留 `emotion_text`，两端都会忽略它。切回 `text` 后描述重新生效 |

`seed` 可填非负整数（含 0）。显式写 `-1` 会覆盖角色固定种子，让 YoVoice 自动选择。删除字段则恢复继承。相同有效参数会复用缓存，想再抽一次自动种子需强制重做。想稳定复现时应记录固定种子，并保持模型、版本、参考音频和文本一致。

**先预检，再决定是否生成。** 在仓库根目录运行以下命令，只更新文本和清单、预览请求，不生成配音。

```bash
.venv/bin/python scripts/prepare_tts.py projects/demo
.venv/bin/python scripts/generate_tts.py projects/demo --shot shot_001 --dry-run
```

检查 `build/tts_manifest.json` 或 CSV 中目标事件的四个最终值。如果改角色没有生效，先检查该条是否已有覆盖。需要试听时再手动生成，普通调参无需 `--force`。`serve` 可用 `--serve-event` 仅生成一条事件，之后需要运行对应分镜配音命令更新分镜音轨和时间线。CLI 使用 `--shot`，缓存有效的其他事件会跳过。

CLI 用 `--emotion-mode` 指定模式，在 `text` 模式传 `--emotion-text`，在 `speaker` 模式传 `--emotion-mode speaker`。强度和语速分别对应 `--emotion-strength`、`--speed`，固定种子传 `--seed`。下例为角色对白的 CLI 请求。

```bash
yovoice generate \
  --model index-2.5-q8 \
  --text-file build/tts_text/voice_002_001.txt \
  --reference assets/reference/brother.wav \
  --emotion-mode text \
  --emotion-text "紧张、害怕，意识到危险就在眼前，心里十分慌张。" \
  --emotion-strength=0.78 \
  --speed=1.12 \
  --output assets/voice_events/voice_002_001.wav
```

### 5.4 CLI / serve 后端差异

- CLI：每条事件调用 `yovoice generate`，用 `--reference` 指定角色音色。
- serve：每个 speaker 的参考音频先上传到 `POST /v1/voices` 并缓存返回的 voiceId；每条事件提交 `text`、`modelId`、`voiceId`、`mode`、`emotionStrength` 和 `speed`。仅 `text` 模式发送 `emotionText`，固定种子时发送 `seed`。
- serve 的 `mode`、情绪描述和数值控制均为 Generation 请求顶层字段，不属于 `modelOptions`。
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

每条事件的缓存指纹包含文本、text 模式下的 emotion_text、最终生效的 mode / emotion_weight / speed / seed、speaker、参考音频 SHA-256、模型与后端。下次运行时，有效参数或后端变化会触发重新生成。仅修改 speaker 模式下的情绪描述不会使缓存失效。参数未变化且 WAV 有效时默认跳过。只有某分镜内所有事件都可用时才会组装覆盖对应的分镜 WAV。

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

CLI / serve 性能比较必须使用相同台词、角色参考音频、mode、emotion_text、emotion_weight、speed 和 seed；serve 首次上传音色的耗时应单独记录。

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
| serve 返回 HTTP 400 | 检查顶层 `mode`，仅 text 模式需要 `emotionText`，以及 `voiceId` 是否属于已上传的参考音色 |
| serve 返回 `ConnectionRefusedError` | 检查 YoVoice serve 是否正在运行，以及 `base_url`、端口是否与 `127.0.0.1:8080` 一致 |
| serve 返回 401 / 403 | 停止旧进程，按第 13.1 节用两个启动脚本重启，再点「测试连接」 |
| serve 生成成功但音色与 CLI 不同 | 确认 CLI 与 serve 使用同一 speaker 对应的参考音频、IndexTTS 2.5 模型和相同 emotion_text；检查 serve 请求中的 voiceId |

## 12. 测试

```bash
python -m py_compile scripts/*.py tests/*.py
python -m unittest discover -s tests -v
```

测试包括 OpenCV 运镜轨迹、无标点语义字幕时间轴、Wan 静音参数与预算保护、透明首帧图片转换、上一镜尾帧接续约束、混合渲染的尾帧定格补齐、多说话人 schema 校验、CLI 角色音色映射、CLI 事件到分镜音频端到端模拟，以及 serve 多音色切换、任务恢复和分镜组装。

自动化测试使用模拟 CLI / HTTP 服务，不等同于真实模型推理。真实 TTS 和音色一致性仍需在安装了 YoVoice / IndexTTS 2.5 Q8 的 Mac 上验证。

## 13. YoVoice 常驻 serve 模式（IndexTTS 2.5）

CLI 和 serve 共用 `scripts/generate_tts.py`。只需将 `render_config.json` 中的 `tts.backend` 设置为 `cli` 或 `serve`；模型、speaker 参考音频、台词、`emotion_text` 和最终生效的 `mode`、`emotion_weight`、`speed` 和 `seed` 均保持一致。

### 13.1 启动 YoVoice 服务

先完全退出 YoVoice 桌面 App，确认没有其他进程占用同一数据目录。

在仓库根目录打开两个终端。首次使用先执行 `bash web/start.sh --setup` 安装依赖并启动工作台。以后使用下面两条命令，顺序不限。

**终端 A · YoVoice Serve**

```bash
bash yovoice/start.sh
```

**终端 B · Web 工作台**

```bash
bash web/start.sh
```

打开 [本地工作台](http://127.0.0.1:8000)，查看顶部 YoVoice 状态。工作台在载入项目和进入「TTS 调试」时自动检测，也可点击「测试连接」。测试读取已保存项目的 `tts.serve.base_url`，只请求 `GET /v1/status`，不上传素材或生成音频。「已认证」表示请求通过，模型是否可用可按第 13.2 节另行检查。

| 状态 | 处理方法 |
|---|---|
| 已认证 | 可开始试听，旁边显示地址和上次检测时间 |
| 未连接 | 确认 Serve 正在运行，检查端口，启动后再点「测试连接」 |
| 认证失败 | 旧服务可能仍使用手工设置的令牌。用 Ctrl+C 停止旧进程，改用两个脚本重启 |
| 令牌不可用 | 检查仓库根目录中的令牌文件，权限异常时执行 `chmod 600 ./yovoice.token` |
| 地址配置异常或接口异常 | 检查保存的项目地址是否指向本机 YoVoice。默认使用 `http://127.0.0.1:8080` |

**首次迁移和日常使用**

- 两个脚本首次启动时共同创建 `./yovoice.token`，文件权限 600，已通过 .gitignore 排除。之后自动复用，两个终端无需手动设置或复制令牌。迁移后旧终端中的 `YOVOICE_API_TOKEN` 不会覆盖共享文件。
- 启动脚本将令牌提供给 YoVoice Serve。工作台、项目的本机 Serve 配音和检查脚本直接读取文件。保留 `token_env` 的默认名称 `YOVOICE_API_TOKEN`。不要把令牌值写进项目 JSON、浏览器或日志。
- Serve 默认使用 `~/.yovoice`，只监听本机 8080，单次生成超时 30 分钟。自定义端口可用 `bash yovoice/start.sh --port 8081`，并将项目 `tts.serve.base_url` 改为 `http://127.0.0.1:8081` 后保存。
- 两个服务可分别用 Ctrl+C 停止。只用 CLI 配音时无需启动 Serve。要更换令牌，先停止两个服务，移除旧的共享令牌文件，再用上述脚本启动。旧令牌随旧服务停止而失效，其他使用该服务的客户端也需同步更新。

### 13.2 检查模型与接口字段

```bash
python scripts/check_yovoice_serve.py projects/demo
```

检查脚本会验证配置模型为 `index-2.5-q8`、服务是否能匹配该模型，以及 Generation Schema 是否支持项目事件所需的字段，包括 text 模式的 `emotionText` 和固定种子的 `seed`。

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

`mode` 和各控制参数位于 Generation 顶层。`speaker` 模式省略 `emotionText`，自动种子省略 `seed`。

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
