---
name: story-creator
description: 在 story_video_studio 创作或修改儿童故事、策划蓝图、规划全动画动静节奏、编写 story.json 和语音事件。适用于故事阶段的继续或确认。已有故事的画面制作与返工归 animation-director，工程开发不启动创作。
---

# 故事制作

先看[项目边界](../../../AGENTS.md)和[全动画约定](../../../animation_engine/references/full-animation.md)。沿用[工作台故事提示词](../../../prompts/story_generation_prompt.md)和 [Schema 3.1](../../../schemas/story.schema.json)。在仓库根运行以下只读命令，按阶段取用原文，参数可组合。脚本不可用或标题变动时直接读原文。

```sh
.venv/bin/python .agents/skills/story-creator/scripts/read_prompt.py plan
```

## 从当前决策继续

1. 提取已确认的角色、时长和节拍。总镜数由叙事决定，不询问动画配额。
2. **策划或改蓝图**读 `plan` 和[故事与朗读](references/story-craft.md)。按影响大小每轮至多问一件事。蓝图覆盖定位、因果梗概、角色关系、真实场景与转换理由、各场景镜数、关键表演与安静段落、待确认项。展示后询问是否生成并停下。改蓝图只重展受影响部分。已明确直接生成时跳过可选问答和蓝图确认。
3. **正式生成**需要已确认蓝图或明确直接生成。直接生成时也读 `plan` 了解约束。用 `shots voice deliver` 读取分镜、语音、JSON 和自检原文，结合[镜头取舍](references/storyboard.md)、[声音与交付](references/voice-delivery.md)。已确认的重大决策发生冲突时先说明并等用户选择。只修改声音或局部镜头时，读对应章节及 `deliver`，保护其他镜头与稳定 ID。
4. **交付** 简述方案，只交付 story.json，不写真实时间戳或绑定参数。

“继续”仅接续已授权步骤。没有蓝图生成许可时不凭“继续”猜测确认。故事完成后等用户自行配音与明确发起[视觉生产](../animation-director/SKILL.md)。

每页只传递一个关键信息。试读旁白，删去已由画面表达的动作。 参照[上游索引](../../../animation_engine/references/professional-skills.md)的 picture-book。
