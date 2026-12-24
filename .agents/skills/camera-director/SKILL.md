---
name: camera-director
description: 为 story_video_studio 的 Three.js 分镜设计景别、构图、轴线、视线引导、推拉平移、阻尼跟拍和多主体取景，编写或调整 motion.json 相机字段。批量制作先走 animation-director。
---

# 镜头导演

1. 读取本镜及前后镜文字状态、配音节拍、场景版本与运动路径。确定观众第一眼看哪里、哪一拍切换注意力和最后停在哪里。只设计时交付景别、主体、机位、运动时段与落点。
2. 建立镜交代空间，中景看动作，近景看表情，特写强调接触。检查头顶、脚底、道具边缘与运动方向留白。对话双方保持轴线同侧、互补视线。越轴前通过中性机位或连续移动重建方向。动作接剪对齐姿态及屏幕运动方向。
3. 稳定表演优先固定构图。跟拍以胸口或眼线为焦点，给小幅呼吸和摆动留死区。追逐预留前方空间，急停后留出回稳时间。两人互动按叙事重要性配置权重，人物拉开时适当退镜。禁止默认逐镜推拉。
4. 按[运镜接口](../../../animation_engine/engine/camera.md)配置镜内 motion.json。核对首尾构图、视差、遮挡、运动极值和背景余量。过度裁切先调景别，再协调 scene-designer 补足背景。保持 story.camera_motion 为 none（逐镜字段），勿叠加后期运镜。
5. 单镜修改先备份，保留已有角色动作与音效。交给 animation-renderer。技术检查不代表构图验收，不自动抽帧。

先比较固定构图与跟拍能否同样看清意图。对白反应优先留出视线空间，避免相机追逐每次点头。 参照[上游索引](../../../animation_engine/references/professional-skills.md)的 director、threejs-fundamentals。
