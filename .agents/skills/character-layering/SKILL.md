---
name: character-layering
description: 将 story_video_studio 角色原画、分层重绘图或现成透明部件规划为可绑定的部件集。用于补绘遮挡、裁切定位、关节重叠、图层顺序与 parts.json 交接。骨骼权重交给 character-rigger。
---

# 角色拆分与定位

执行资产任务先读[标定与 prepare](references/prepare.md)和[本地角色工具](../../../animation_engine/tools/characters/README.md)。只执行授权的步骤，不启动正式分镜。

综合全部授权镜头的动作范围拆分一次。仅需微表演时按需分离眼皮、瞳孔和柔性末端，安静镜复用同一组部件。

先读[角色接口](../../../animation_engine/references/p1.md#assets)和[P0 分层经验](../../../animation_engine/references/p0-lessons.md#parts)。保留原图与手工修订，不直接覆盖共享部件。

- 独立透明 PNG 可直接标定，复用现有分层。完整原画先标记关节、遮挡和会露出的区域，再按需重绘分离部件。只有已有兼容的 See-through 分层结果时才考虑 [rig-parts 路线](../../../animation_engine/references/professional-skills.md)。不得默认启动外部模型。
- 分离眼白、瞳孔、眼皮与眉毛。脸底清除会重复出现的五官。前后爪分层，肘膝在最大预定弯曲处保留重叠。长耳与围巾保留根部覆盖，给加权网格留连续轮廓。
- 分层重绘图上的裁切框与组装画布上的放置位置分别记录。去透明边后修正左上角偏移和局部支点，保持世界支点不动。视角不同要分别标定。
- 检查透明度非空、文件可解码、尺寸一致、ID 唯一、父链无环、层序可解释。用部件坐标复原中性姿态，记录缺口和仍需补绘的区域。不可把重绘轮廓变化误记为裁剪误差。

交付版本化 PNG 和 parts.json，注明刚性、柔性、面部或替换部件。缺必要部件时列出名称及影响，不编造坐标。授权包含绑定时再读[角色绑定](../character-rigger/SKILL.md)。

先核对遮挡关系与关节旋转后暴露区域。只有需要独立变形或遮挡的部件才拆层。 参照[上游索引](../../../animation_engine/references/professional-skills.md)的 rig-parts。
