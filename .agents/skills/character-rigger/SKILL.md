---
name: character-rigger
description: 为 story_video_studio 的分层角色设计或检查 rig-c 骨骼、网格权重、IK、Physics、面部滑块、能力映射和模型编译。适用于已有部件或骨骼资产，不负责故事编排和整镜渲染。
---

# 角色绑定

执行资产任务先读[绑定、编译与 check](references/build.md)和[本地角色工具](../../../animation_engine/tools/characters/README.md)。只执行授权的步骤，不启动正式分镜。

为全动画保留独立可恢复的中性姿态。按需求暴露待机、注视与眨眼控制，允许关闭自动循环和扰动以保持停顿。不要把镜内节奏固化到通用骨架。

读[角色接口](../../../animation_engine/references/p1.md#assets)。按[专业指南索引](../../../animation_engine/references/professional-skills.md)先定位版本匹配的 rigc，再按任务读 rigc-rigging、rigc-face、rigc-motion 或 rigc-ingest。以当前包文档和类型为准。

1. 从组装坐标建立父子骨骼及插槽。骨骼按关节旋转，图层按遮挡排序，二者分别维护。刚性肢体绑定单骨，柔性部件沿纵向布骨并规范化权重。所需语义映射到模型中的真实名称。
2. IK 限制可达距离，测量求解后末端和目标的误差。脚底接地点要包含踝到脚底偏移。给柔性链选择单一被动响应来源。调参前读[P0 物理经验](../../../animation_engine/references/p0-lessons.md#physics)。
3. 面部按需增加眼眶裁剪、滑块和深度变形。检查 yaw 与 pitch 同时作用时的组合范围和网格翻折。缺少远侧贴图时不要宣称支持大角度转身。
4. 授权编译时使用原生 rig 和 motion 规格，目标为 rig-play 配置。验证失败按规则编号回到源规格修复。分别报告 PASS、FAIL、SKIP 及原因，缺少官方解析器的往返检查不能算通过。
5. 核对模型、图集页、插槽、可用动作与能力映射。保留规格、编译版本和报告，失败不替换可用版本。禁止直接修改生成物来掩盖问题。

输出交给[渲染](../animation-renderer/SKILL.md)。不以编译成功推断造型自然，不自动运行第三方审片流程。

仅为实际接触部位增加 IK。记录控制方向、单位和可达范围，供动作编排使用。 参照[上游索引](../../../animation_engine/references/professional-skills.md)的 rigc-rigging、rigc-face。
