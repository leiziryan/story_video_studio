# 全动画分镜约定 · P1.2 补充

## 三种上下文

| 上下文 | 策划与交付 |
|---|---|
| 新故事，未另选混合模式 | 默认全动画。先定故事和总镜数，不询问动画数 N。用户固定总镜数时遵守。每镜均为视频，包括完全静止的停顿。 |
| 当前 Python 可执行交付 | 在已允许使用当前后端时，沿用现有 Schema 3.1、hybrid_image_video 和 python，所有镜为 video，max_video_shots 由实际总镜数推导。运动等级只用于内部策划，以现有 action、expression、environment、camera 或 beats 描述动作。不把新字段写进生产故事。 |
| 已有 Python 故事或明确指定混合、固定动画配额 | 沿用原工作流和已定 N，不批量迁移。新混合故事缺 N 才询问，N=0 有效。用户同时要求全动画和更小的动画配额时，先厘清冲突。 |

新故事默认 visual_plan.video_backend=threejs、strategy=full_animation，省略 max_video_shots，不询问动画数。每镜 video、camera_motion=none，写 start_state、end_state 和 animation.action、animation.motion_level（ambient、subtle、action、performance、custom 五选一）。仅旧项目或明确选择 Python 混合模式时适用下文静态图、配额及后期运镜规则，混合模式缺 N 时询问用户。

## 运动等级与节奏

目标字段为 animation.motion_level。规划时每镜选一个主等级，允许随真实配音细化，不要求每个等级都出现。等级描述镜头所需的表演，不代表角色绑定复杂度，也不强制引入特效、代码或摄像机运动。

| 等级 | 值 | 何时选用 | 优先复用 |
|---|---|---|---|
| L0 | ambient | 建立空间、等待、余韵。可仅有环境变化，也可全部静止 | 场景、稳定姿态、固定机位 |
| L1 | subtle | 眼神、倾听、迟疑、微表情 | 注视、非等间隔眨眼、克制的呼吸 |
| L2 | action | 单一明确动作，比如起身、拾物、一次跳跃 | 基础动作、IK、接触事件 |
| L3 | performance | 追逐、协作、复杂情绪转折、动作与镜头配合 | 动作组合、路径、接触和跟拍 |
| L4 | custom | 通用能力不足的特殊交互或视觉效果 | 先查模型能力和现有模块，再评估局部扩展，缺能力明确标出 |

先找到角色做决定、接触物体或情绪转折的时刻，再安排之前的预备和之后的停顿。让观众在动作后看清结果。不要为“全动画”逐镜加推拉、周期性呼吸或环境漂移。需要完全静止时保持已稳定姿态，停止自动眨眼、循环轨道、物理扰动与镜头漂移，仍输出完整时长。可动对象和接触效果不烘进共用背景。

## 镜间交接与独立返工

- 每镜 visual_mode=video、camera_motion=none。image_prompt 描述起始构图，不要求生成首帧文件。continuity 只用 start_state 与 end_state，不写 frame_state。静止允许两者一致，action 明确保持什么、何时结束。无对白可用空 voice_events 和 estimated_seconds，不能为挂动作捏造事件。
- 连续镜按文字核对位置、朝向、表情、道具归属与接触点。独立声明起始状态；可选交接姿态只能作可恢复的优化，不能依赖上一镜视频或要求重渲全片。切地点或跳时重建空间、重置不适用的动力学，保留角色和道具事实。
- 各镜按版本复用模型、场景、动作与环境。改配音后按实际任务复核时长、事件、片尾和转场，只处理授权范围内受影响的镜头。逐镜输出 assets/videos/{id}.mp4，Python 负责预览。PNG 用于原画、贴图、背景、角色/姿态样图和旧项目，不作为全动画正式镜头。样图确认与正式合成权限不变。

[两镜示例](full-animation.example.json)是对[资产样例](example.json)的增量演示，使用相同角色和场景。story 是故事字段摘录，shots 是镜内运行配置，tasks 是 Python 任务摘录。合并原样例的 parts、character、scene 后按[独立接口草案](asset-contract.schema.json)校验。摘录不是完整生产故事，不能直接传给生产 CLI。
