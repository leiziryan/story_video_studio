---
name: animation-renderer
description: 处理 story_video_studio 的 Three.js WebGL2 工程、rig-three 模型装配、静态样图与离线 PNG 或 MP4 渲染接口。用于具体渲染技术任务，批量生产或返工先走 animation-director。
---

# Three.js 渲染接口

先查[接入状态与任务约定](../../../animation_engine/references/p1.md#render)。见[独立引擎与作业指南](../../../animation_engine/engine/README.md)，正式分镜走 scripts/visuals.py，独立 PNG 走引擎 CLI。按[视觉规范](../../../prompts/visual_generation_prompt.md)编写镜内配置，勿覆写 Python 任务时间。不得复跑 P0 覆盖实验结果，不以实验产物交付正式分镜。按[专业索引](../../../animation_engine/references/professional-skills.md)读 rig-three，再按需查 rig-play 的轨道、时钟和物理文档。

- 加载模型前检查场景引用和角色能力。按实际图集解析区域、尺寸及预乘透明度。ThreeRig 作为 Group 放入场景，明确不同角色的 renderOrder，保留内部插槽顺序。角色着色器不自动响应场景灯光。
- 角色样图从模型独立摆姿。按[全动画约定](../../../animation_engine/references/full-animation.md)共用装配与预热。正式镜头均按任务帧数输出无声 MP4，即使画面完全静止。场景相机控制运镜，不叠加后期运镜。PNG 仅作资产、独立样图。
- 以任务帧号驱动，模拟步更新目标后推进姿态，再绘制。传帧按写入确认施加背压。结束或失败都先释放角色实例，再释放模型资源、渲染器及本镜使用的进程和连接。见[P0 运行经验](../../../animation_engine/references/p0-lessons.md#render)。
- 仅写指定临时输出，技术检查遵循 Python 媒体验收。禁止自动抽帧、试听、视觉分析和正式合成。技术问题给出镜号、输入版本、失败环节和可恢复范围。

## 动作与检查

1. 先确认画幅、帧率、帧数、事件和镜头版本。按实际角色的 clips 与 controls 配置。L0 全静止用 freeze，仅环境动用 hold 固定角色。L1 优先局部控制。L2–L3 先设基础动作，再叠加不冲突的表情或手势，用 mix 淡出。L4 才考虑可信局部 TS。
2. 区分目标触发和动作峰值。按动作预备时间提前给目标，避免控制弹簧和原生物理同时驱动同一自由度。跟拍时先确定角色路径，再给相机相对偏移。静止镜和动作镜共用预热参数。
3. 用独立 PNG 做角色样图，交付门槛按总控。核对 count、steps、模型复用数和关键姿态数值。遇到抖动先查重复推进、控制增益和切轨，再调整预热与阻尼。技术校验不包含画面审查。

Three.js 角色表演按[动作导演](../motion-director/SKILL.md)编排，镜内 motion.json 支持 actions。

Three.js 场景分层、落点和无角色样图按[场景设计](../scene-designer/SKILL.md)复用或构建。

构图、跟拍与镜间轴线按[镜头导演](../camera-director/SKILL.md)设计。

无运动用 freeze，只有环境动用 hold。性能排查先看绘制次数和纹理尺寸。 参照[上游索引](../../../animation_engine/references/professional-skills.md)的 rig-three、rig-play、threejs-performance。
