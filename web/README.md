# 故事工坊 · 本地工作台

在 Mac 或 Linux 的仓库根目录运行。建议 Python 3.12、Node.js 22.12+、npm、FFmpeg 与 ffprobe。字幕烧录需要 FFmpeg 的 subtitles 滤镜。依赖安装使用仓库 .venv，已有环境将沿用。可用 PYTHON=python3.12 指定首次创建环境的解释器。

```bash
bash web/start.sh --setup
```

浏览器打开 [本地工作台](http://127.0.0.1:8000)。日常启动用 `bash web/start.sh`。前端代码或依赖更新后再执行一次带 --setup 的命令。更改 Schema、默认值或 Python 后重启服务并刷新页面。原命令行入口仍可使用，单独复制脚本时需带上仓库的 schemas 与 configs 目录。

## 建议流程

1. 新建项目，选择从绘本样例开始，或复用已有项目的两个 JSON。样例使用 16:21 竖版、1024×1344、24 fps。复用时不会复制媒体。demo 的分镜均使用 voice_events。建议先建副本，避免改动受 Git 跟踪的 demo。
2. 在故事策划页选择视频来源。新建样例默认 SpriteKit，填写指定动画镜头数（可为 0），由模型选镜。旧项目无 video_backend 时沿用 Wan，可手动切换。复制仓库提示词和创作要求，交给你选择的对话模型。将返回的完整 Schema 3.1 故事粘贴到 JSON 与版本页，点击应用 JSON。此时仍是草稿。实际导入时会为缺少的音色增加默认路径，并依据 image_resolution 更新画布。导入 Sites 项目时先导出两个 JSON，分别应用 story 和 config。页面不会读取旧站点的浏览器存储。
3. 核对人物、场景、分镜、连续性和配音。切换为视频后填写视频提示词和结束状态。仅 Wan 数量上限按总分镜数乘比例向下取整，默认 30%。调整角色后复核已写好的图片提示词。字幕简写不影响朗读文本。修改 JSON 后必须先应用，再保存版本。
4. 在渲染配置中设置字幕、配音、动画等。tts.voices 每个 speaker_id 配置 assets/reference/ 下的音频，serve 也可填已登记的 voice_id。cli 通过 PATH 寻找 yovoice。serve 默认使用本机 8080 端口，从启动工作台的终端继承 YOVOICE_API_TOKEN，Wan 使用 DASHSCOPE_API_KEY 和 DASHSCOPE_WORKSPACE_ID。不要把密钥写入项目 JSON。
5. 用外部工具生成图片，放到 projects/项目名/assets/images/shot_001.png 等路径，支持 jpg、jpeg、webp。Wan 视频镜头还需首帧。重新扫描，仅在 Wan 模式下按需运行视频预检与生成。预检不提交付费请求，实际生成会弹出确认。纯图片项目跳过 Wan。
6. 生成配音清单，配音预检，生成配音。在配音页试听事件和逐镜音轨。保存后在「分镜编辑」选择视频镜头，点击「复制 SpriteKit 动画任务」，交给本机 Codex。默认关闭嘴型。未生成分镜配音时按预计时长制作。用户验收后点击「导入分镜 MP4」，选择无声正式版，确认后按镜头 ID 存入 assets/videos 并预览。工作台用 ffprobe 检查视频轨元数据，建议 H.264 MP4，单文件上限 512 MiB。替换前旧文件备份至 .workbench/项目名/videos/。内置音轨不会混入成片。手动检查素材通过后点击合成，字幕由 render.py 按配置生成，成片默认 build/final.mp4。生产任务调用已有脚本，沿用其缓存逻辑，不强制覆盖。修改后要强制重做指定镜头可按主 README 使用 CLI。
7. 每次保存前在 .workbench/项目名 备份旧配置。恢复只加载草稿。任务串行执行，日志通过 SSE 展示，内存保留最近 10 个任务。不要在外部同时写入运行中的项目。媒体文件不随配置版本恢复，扫描结果仅表示非空文件存在。

## 视频编码

新样例默认在三个编码阶段使用 h264_videotoolbox，中间片 16 Mbps、成片 8 Mbps。硬件预检失败默认本次改用 libx264，运行中错误直接报告。旧配置未指定 encoder 时仍用 libx264，可在「渲染配置 → 视频画布」设置。运镜、转场和字幕仍使用原软件处理。

## 配置维护

- schemas/story.schema.json 提供故事、语音事件字段约束。scripts/voice_events.py 从中读取语速与权重范围，CLI 缺省值来自 configs/render_config.default.json。
- schemas/render_config.schema.json 定义渲染参数。后端将语音事件的数值范围合并到 tts.defaults，同一份合并结果供 Ajv 与 jsonschema 校验。schemas/ui.schema.json 定义标签、滑块和步长。新增普通字段时同时更新 Schema 和默认配置。旧项目不会自动填充新增字段，可在表单中点击设置。
- configs/story.template.json 是可编辑的单镜绘本样例。复杂交互、跨镜头关系和模型调用仍由专用组件与 Python 代码处理。新增模型需要实现相应调用逻辑。
- 仅在可信的本地项目上运行。服务绑定 127.0.0.1，单用户，无外网登录与权限系统。工作台限制脚本清单、标准输出目录、本机 YoVoice 与默认 Wan 地址，拒绝符号链接项目。特殊路径或自定义服务仍用原 CLI。

## 验证

```bash
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m unittest web.test_workbench -v
(cd web/frontend && npm ci && npm run build)
```

集成测试使用临时目录、测试图和静音 WAV。未安装 FFmpeg/ffprobe 时会跳过合成用例。测试不会调用真实的生成服务。
