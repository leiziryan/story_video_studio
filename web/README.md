# 故事工坊 · 本地工作台

在 Mac 或 Linux 的仓库根目录运行。建议 Python 3.12、Node.js 22.12+、npm、FFmpeg 与 ffprobe。字幕烧录需要 FFmpeg 的 subtitles 滤镜。依赖安装使用仓库 .venv，已有环境将沿用。可用 PYTHON=python3.12 指定首次创建环境的解释器。

```bash
bash web/start.sh --setup
```

浏览器打开 [本地工作台](http://127.0.0.1:8000)。日常启动用 `bash web/start.sh`。前端代码或依赖更新后再执行一次带 --setup 的命令。更改 Schema、默认值或 Python 后重启服务并刷新页面。原命令行入口仍可使用，单独复制脚本时需带上仓库的 schemas 与 configs 目录。

## 建议流程

1. 工作台优先打开 demo。它有 17 个分镜，开场为 Python 动画，包含两个台词关联动作，其他为静态绘本。示例保留多角色台词以演示配音。新建项目可以从单镜模板开始，也可复用已有的两个 JSON，媒体与源码需要单独准备。
2. 在「故事策划」填写指定动画数，复制策划提示词给对话模型。将返回的故事应用到「JSON 与版本」。检查后保存。切换分镜类型会同步动画数。动画填写主要动作、情绪、环境、运镜，按需要关联语音事件。音效建议每行一条。
3. 在「渲染配置」设置本地 YoVoice 音色。参考 WAV 放在 assets/reference/，serve 也可配置已登记的 voice_id。按需在「生产任务」生成配音清单、预检和配音。每步独立启动。试听后改词并保存，在「配音与字幕」重做本镜配音。无需审批。
4. 在「生产任务」准备分镜任务。交给本地 Codex 创作，例如“制作 demo 的全部分镜和音效，生成带声字幕预览”。具体要求见[视觉制作规范](../prompts/visual_generation_prompt.md)。工作台不会调用语言模型，渲染按钮仅运行已经存在的项目 Python 源码。仅对可信项目使用此功能。批量渲染跳过有效已有素材。
5. Codex 完成后重新扫描。无草稿时会同步配置与音效，有未保存内容时保留草稿并提示冲突。到「分镜编辑」检查最近一次预览，预览含本镜语音、音效与字幕，不含全片配乐及跨镜转场。改动不会自动重做预览。返工可直接对 Codex 描述项目、分镜 ID 和要求。手动改源码前点「备份本镜」，改后依次点「渲染本镜」「更新预览」。展开备份列表可查看已存的旧预览。只改字幕或混音时直接更新预览。
6. 人工检查后在「生产任务」按需检查素材、生成字幕、合成成片。合成会按当前配置生成字幕，全部静默时跳过空字幕烧录。成片自行观看。
7. 每次保存前在 .workbench/项目名 备份旧配置。恢复只加载草稿。任务串行执行，日志通过 SSE 展示，内存保留最近 10 个任务。不要在外部同时写入运行中的项目。媒体文件不随配置版本恢复，扫描结果仅表示非空文件存在。

## 视频编码

分镜 Python 编码助手使用 libx264。新项目的预览和正式合成默认使用 h264_videotoolbox，中间片 16 Mbps、成片 8 Mbps。硬件预检失败默认本次改用 libx264，运行中错误直接报告。旧配置未指定 encoder 时仍用 libx264，可在「渲染配置 → 视频画布」设置。运镜、转场和字幕仍使用原软件处理。

## 配置维护

- schemas/story.schema.json 提供故事、语音事件字段约束。scripts/voice_events.py 从中读取语速与权重范围，CLI 缺省值来自 configs/render_config.default.json。
- schemas/render_config.schema.json 定义渲染参数。后端将语音事件的数值范围合并到 tts.defaults，同一份合并结果供 Ajv 与 jsonschema 校验。schemas/ui.schema.json 定义标签、滑块和步长。新增普通字段时同时更新 Schema 和默认配置。旧项目不会自动填充新增字段，可在表单中点击设置。
- configs/story.template.json 是可编辑的单镜绘本样例。复杂交互、跨镜头关系和模型调用仍由专用组件与 Python 代码处理。新增模型需要实现相应调用逻辑。
- 仅在可信的本地项目上运行。服务绑定 127.0.0.1，单用户，无外网登录与权限系统。工作台限制脚本清单、标准输出目录、本机 YoVoice 地址，拒绝符号链接项目。特殊路径或自定义服务仍用原 CLI。

## 验证

```bash
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m unittest web.test_workbench -v
(cd web/frontend && npm ci && npm run build)
```

集成测试使用临时目录、测试图和静音 WAV。未安装 FFmpeg/ffprobe 时会跳过合成用例。测试不会调用真实的生成服务。
