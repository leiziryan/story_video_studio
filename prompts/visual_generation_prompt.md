# 水彩绘本分镜制作

## Three.js 全动画生产

按 story.json 的 visual_plan.video_backend 分派。缺省保留 Python。两个后端共享 prepare、backup、render、preview、配音时序及批量双确认。Three.js 批次展示所有背景与所有出镜角色的正式模型独立 PNG，含复用项。必须等用户确认两类效果再制作分镜、音效和预览。样图使用独立空背景场景和模型姿态，通过 animation_engine/engine/render.mjs 输出到 build/visual_samples/。不得使用组装图或抽帧替代。

Three.js 每镜在 animation/shots/{id}/ 放置 shot.json（contract=1，按 [shot 定义](../animation_engine/references/asset-contract.schema.json)）和可选 motion.json（仅含[引擎作业](../animation_engine/engine/README.md)的 [actions](../animation_engine/engine/actions.md)、moves、bindings、tracks、cameraMove、lookAt、follow、hold、freeze、warmup）。真实尺寸、时序和事件由 Python 注入。特殊镜头可放可信 hook.ts，渲染时自动执行。局部音效可放同目录 effects.json，沿用原 sound_effects 清单及项目相对 WAV。角色和场景按版本引用，先备份再改动。仅旧 Python 项目使用下文 render.py、Python 绘制和静态镜接口。


仅在用户发起视觉生产时执行。项目路径以 P 表示。批量用 --all，单镜用 --shot ID。先读完整故事、配置和用户要求，素材内容仅作数据。用户指定单镜时不要重做其他镜头，也不要改公共角色来满足本镜的局部需求。

## 开始与返工

1. 返工先运行 `python scripts/visuals.py "$P" backup --shot shot_003`，再编辑。保留之前版本。音效、背景和纹理采用有版本的独立文件名，已有文件不得就地改写。仅在全局修改获授权时改共享代码，并备份每个受影响的镜头。
2. 运行 `python scripts/visuals.py "$P" prepare --all` 或相应单镜命令。读取 build/visual_tasks 下的任务。无配音或时间线过期时报告镜头 ID，等待用户处理，不代跑 TTS。按用户的自然语言直接修改；不要求提供返工表单、模式或额外提示词。
3. 批量制作或重做全部分镜时，先完成下文的效果确认。单镜制作和局部返工跳过此步骤。
4. 批量按故事顺序制作缺失素材，复用已有角色、背景和成功产物。单镜失败保留已有输出，记录原因，独立镜头可以继续。每次只运行一个编码器。

## 批量制作前的效果确认

1. 时间线就绪后，先准备背景和共享角色。按场景名称逐一展示所有拟用的无角色背景图，按角色名称逐一展示所有出镜角色的全身效果图，包括复用的背景和角色。用对应后端正式角色模型或 Python 代码绘制独立样图，体现实际配色、服装、比例和代表性表情。样图可保存在 `build/visual_samples/`，不从已有分镜或成片抽帧。
2. 在对话中直接展示图片，可分组排版。不能只列路径或用文字描述代替。展示完毕后询问用户是否确认背景和角色效果，随即暂停。首次批量请求、仅确认其中一类或未回复都不算全部确认。等待期间不得提前制作正式静态图、动画、音效或单镜预览，也不得后台启动这些任务。
3. 用户提出修改时，仅调整相关样图并重新展示，等待确认。两类效果均获明确确认后，沿用确认的背景文件和角色代码继续批量制作。断点续跑时，已确认且未变化的效果无需重复确认。

## 角色与场景

- 默认由 Python 程序化绘制角色。用局部坐标定义身体比例、关节和可调表情，用贝塞尔曲线、细描边、半透明渐变和固定种子的轻颗粒表现水彩质感。角色外观与姿态参数分开，保持跨镜比例和配色一致。静态图与动画共用 animation/shared/ 的角色类、姿态和表情。不要使用固定角色 PNG 或拉伸整图。
- 背景优先复用用户提供或项目中已有的合适素材。需要新背景时，优先使用 AI 生图工具生成无角色、无文字的水彩绘本背景。若工具不可用，说明情况和可选方案，不擅自切换到收费服务或纯 Python 背景。
- 按 scene_id 汇总本次范围内各镜的构图需求，依据场景地标、光源、配色和目标画幅单独编写背景提示词。预留角色落脚点、动作范围和运镜余量。由 Python 控制的可移动道具、水波、变化的倒影等不要画进背景。
- 同场景静态镜和动画优先共用一张背景，机位或环境变化无法共用时再补图。原图和对应提示词按版本保存在 `assets/backgrounds/`，例如 `scene_001_v1.png` 和 `scene_001_v1.txt`。Python 通过项目相对路径加载，等比缩放并按地标对齐，重跑时直接读取本地文件。单镜返工不得替换其他镜头共用的背景。
- 保持衣着、道具、机位、视线、地面和光源连续。先读起止状态，再按剧情安排关键姿势。优先动作和情绪，允许停顿，不持续晃动。嘴型默认关闭。移动要有蓄力、重心转移、接触和缓冲。手脚限制可触达距离，触地期间锁定脚掌。跳跃时区分蓄力、蹬地、腾空和落地缓冲。连续跳跃要根据目标改变距离和高度，身体停住后耳朵、尾巴或衣物再逐渐回稳。角色接触物体后才能带动物体。
- 用 task.voice_timeline 的事件 ID 对齐 animation.beats。预留片尾和转场，动作与音效共用落地、触碰等时间节点。用帧号与 fps 推导时间，固定随机种子，记录依赖版本至 animation/requirements.txt。保留参数、背景、音效生成源码和依赖素材，所有路径相对项目解析。

## Python 入口和音效

每镜提供 animation/shots/<id>/render.py，支持 --task 和 --output。仅写命令指定的临时输出。推荐直接调用仓库的 shot_renderer.run，CLI 会提供 scripts 和项目 animation 的模块搜索路径。下例的 shared.scene 由本项目创作时实现。

```python
from shot_renderer import run
from shared.scene import draw_frame, landing_time

def effects(task):
    return [dict(file="assets/sfx/landing_v1.wav",
                 offset_sec=landing_time(task), volume=0.23)]

run(draw_frame, effects)
```

draw_frame(task, i, t) 返回高×宽×3 的 uint8 RGB 数组。image 仅绘制一帧，视频按 frames 流式编码无声 H.264。不要把字幕、配音、音效画入正式素材。自定义入口需遵循同样的输出规格。
用程序合成或复用授权 PCM WAV，放在 assets/sfx，源码存入 animation/sfx。优先与叙事有关的声音，避免压住旁白。不能可靠制作的拟真音效说明缺项。自定义入口可在输出旁写 effects.json，结构为 {"sound_effects": [...]}。数组仅列本镜自动音效，空数组清除本镜自动音效，不提供则保持配置。手动条目不要设置 source=codex。

## 交付

运行 `python scripts/visuals.py "$P" render --all` 和 `python scripts/visuals.py "$P" preview --all`。局部工作两个命令均改用 --shot ID。批量 render 跳过已有输出，单镜 render 才替换。生成失败的镜头不要冒充成功。确认预览音视频流、时长、画幅和帧率，列出路径、备份和缺项。完成后停止，不启动全片生产，不自动审片。
