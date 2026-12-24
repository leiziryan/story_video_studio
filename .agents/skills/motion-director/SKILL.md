---
name: motion-director
description: 为 story_video_studio 的 Three.js 镜头编排角色关键姿态、微表演、情绪、步态、脚锁、抓取及配音节拍，生成或调整 motion.json。用于表演设计与局部动作返工，批量生产先走 animation-director。
---

# 动作导演

1. 读取当前镜的故事意图、前镜 end_state、当前起止状态、build/visual_tasks 中实际帧数和事件。只做策划时给出节拍表，不猜录音绝对时间。执行制作时遵守总控确认和备份范围。
2. 核实 shot.json 的实例名、character.json 中的 controls、clips 及 rig.json 的轴向、可达距离、关节限位和 IK 目标。缺能力先找替代姿态或交回 character-rigger。禁止用整图拉伸代替关节表演。
3. 按「触发 → 预备 → 主动作 → 跟随 → 接触或回稳 → 读姿停顿」选必要节点，标出帧号、主导部位、视线目标、支撑脚和道具归属。为轮廓和弧线留空间。突发惊吓可先停再转，疲惫时减少幅度、拉长回稳。静止不加循环。
4. 按[预设与示例](../../../animation_engine/engine/actions.md)编写镜内 motion.json。基础循环与完整姿态优先复用原生 tracks。局部偏移用 actions，动态目标用 timeline 和 bindings。相同自由度只安排一个主要驱动，原生 Physics 已接管的耳尾不要再叠程序回弹。
5. 核对触发和峰值、接触帧、末姿及下一镜起点。动作过短时减少节拍，禁止改配音或拉长任务。道具释放后检查归属，跨镜重新声明位置。交给 animation-renderer，默认仅技术检查。

先定最清楚的关键姿态。低成本反应镜优先单次注视或耳尖转动，身体无需同步。复杂镜按预备、接触、回稳分配帧，避免把情绪当成单轴函数。 参照[上游索引](../../../animation_engine/references/professional-skills.md)的 animation-basics、rigc-motion。
