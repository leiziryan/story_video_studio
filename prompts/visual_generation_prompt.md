# 水彩绘本分镜制作

## Three.js 全动画生产

按[场景工具](../animation_engine/tools/scenes/README.md)复用或构建场景版本，独立输出无角色样图。

Three.js 每镜在 animation/shots/{id}/ 放置 shot.json（contract=1，按 [shot 定义](../animation_engine/references/asset-contract.schema.json)）和可选 motion.json（仅含[引擎作业](../animation_engine/engine/README.md)的 [framing](../animation_engine/engine/camera.md)、[actions](../animation_engine/engine/actions.md)、moves、bindings、tracks、hold、freeze、warmup）。真实尺寸、时序和事件由 Python 注入。特殊镜头可放可信 hook.ts，渲染时自动执行。局部音效可放同目录 effects.json，沿用原 sound_effects 清单及项目相对 WAV。角色和场景按版本引用，先备份再改动。

## 开始与返工

1. 返工先运行 `python scripts/visuals.py "$P" backup --shot shot_003`，再编辑。保留之前版本。音效、背景和纹理采用有版本的独立文件名，已有文件不得就地改写。仅在全局修改获授权时改共享代码，并备份每个受影响的镜头。
2. 运行 `python scripts/visuals.py "$P" prepare --all` 或相应单镜命令。读取 build/visual_tasks 下的任务。无配音或时间线过期时报告镜头 ID，等待用户处理，不代跑 TTS。按用户的自然语言直接修改；不要求提供返工表单、模式或额外提示词。
3. 批量制作或重做全部分镜时，先完成下文的效果确认。单镜制作和局部返工跳过此步骤。
4. 批量按故事顺序制作缺失素材，复用已有角色、背景和成功产物。单镜失败保留已有输出，记录原因，独立镜头可以继续。每次只运行一个编码器。

## 批量制作前的效果确认

1. 时间线就绪后，先准备背景和共享角色。按场景名称逐一展示所有拟用的无角色背景图，按角色名称逐一展示所有出镜角色的全身效果图，包括复用的背景和角色。用正式模型独立渲染 PNG，体现实际配色、服装、比例和代表性表情。样图可保存在 `build/visual_samples/`，不从已有分镜或成片抽帧。
2. 在对话中直接展示图片，可分组排版。不能只列路径或用文字描述代替。展示完毕后询问用户是否确认背景和角色效果，随即暂停。首次批量请求、仅确认其中一类或未回复都不算全部确认。等待期间不得提前制作正式动画、音效或单镜预览，也不得后台启动这些任务。
3. 用户提出修改时，仅调整相关样图并重新展示，等待确认。两类效果均获明确确认后，沿用确认的背景文件和角色代码继续批量制作。断点续跑时，已确认且未变化的效果无需重复确认。

## 表演与音效

先用 L0 稳定姿态或 L1 单次微动作试讲该镜。剧情必须看清起因、接触和结果时才增加动作。对齐真实配音事件，保持起止状态和地标连续。按[动作](../animation_engine/engine/actions.md)与[构图](../animation_engine/engine/camera.md)制作。

局部音效使用授权 PCM WAV。effects.json 例 `{"sound_effects":[{"file":"assets/sfx/step.wav","offset_sec":0.3,"volume":0.2}]}`。空数组清除本镜自动音效，省略文件保留配置。不得覆盖手动条目。

## 交付

运行 `python scripts/visuals.py "$P" render --all` 和 `python scripts/visuals.py "$P" preview --all`。局部工作两个命令均改用 --shot ID。批量 render 跳过已有输出，单镜 render 才替换。生成失败的镜头不要冒充成功。确认预览音视频流、时长、画幅和帧率，列出路径、备份和缺项。完成后停止，不启动全片生产，不自动审片。
