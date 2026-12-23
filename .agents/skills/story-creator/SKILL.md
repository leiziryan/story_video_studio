---
name: story-creator
description: 在 story_video_studio 策划儿童故事、分镜蓝图或创作 story.json。用于确定角色、旁白、场景、动画镜头数和情节连续性。已有故事的视觉制作交给 animation-director。
---

# 故事与分镜

先读[项目边界](../../../AGENTS.md)和完整的[故事创作规范](../../../prompts/story_generation_prompt.md)。本文只补充创作决策，当前输出遵循[现有 Schema](../../../schemas/story.schema.json)，不切换后端。

1. 从用户要求中提取年龄、时长、核心愿望、困难与结尾。缺动画数 N 时先询问，每轮只问一件影响故事的事。通常先展示蓝图，用户明确要求直接生成时跳过蓝图确认。
2. 每个情节安排一次能看见的变化。低龄故事优先短句、重复中有变化和直接因果。把“他很犹豫”落成“伸出的手停住，又缩回胸前”。旁白可补充角色猜测，避免复述动作。
3. 按独立空间划分 Scene，按观察视角划分 Shot。优先把恰好 N 个动画名额留给选择、接触和情绪转折。先在策划时识别侧脸、换手、转身等素材成本，不把工程参数写入故事。
4. 静态镜写 frame_state。动画镜写 start_state、end_state、action，camera_motion 用 none。beats 引用本镜语音事件，等真实配音确定动作时刻。核查相邻镜的朝向、道具归属和地标。
5. 按原提示词交付，唯一故事文件为 story.json。到此停止，不制作素材或启动配音。

需要核对故事如何传给后续工种时，读[阶段与接口](../../../animation_engine/references/p1.md)。
