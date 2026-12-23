---
name: animation-renderer
description: 处理 story_video_studio 的 Three.js WebGL2 工程、rig-three 模型装配、静态样图与离线 PNG 或 MP4 渲染接口。用于具体渲染技术任务，批量生产或返工先走 animation-director。
---

# Three.js 渲染接口

先查[接入状态与任务约定](../../../animation_engine/references/p1.md#render)。P1.1 没有正式 Three.js CLI。不得复跑 P0 覆盖实验结果，不以实验产物交付正式分镜。按[专业索引](../../../animation_engine/references/professional-skills.md)读 rig-three，再按需查 rig-play 的轨道、时钟和物理文档。

- 加载模型前检查场景引用和角色能力。按实际图集解析区域、尺寸及预乘透明度。ThreeRig 作为 Group 放入场景，明确不同角色的 renderOrder，保留内部插槽顺序。角色着色器不自动响应场景灯光。
- 角色样图从模型独立摆姿。静态镜与动画镜共用装配、坐标转换和预热逻辑。静态镜只输出一帧，保留原有后期运镜。动画镜由场景相机控制，避免二次运镜。
- 以任务帧号驱动，模拟步更新目标后推进姿态，再绘制。传帧按写入确认施加背压。结束或失败都先释放角色实例，再释放模型资源、渲染器及本镜使用的进程和连接。见[P0 运行经验](../../../animation_engine/references/p0-lessons.md#render)。
- 仅写指定临时输出，技术检查遵循 Python 媒体验收。禁止自动抽帧、试听、视觉分析和正式合成。技术问题给出镜号、输入版本、失败环节和可恢复范围。
