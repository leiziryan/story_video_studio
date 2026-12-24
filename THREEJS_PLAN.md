# Three.js 2.5D 动画生产开发计划

## 恢复位置

**P0 至 P2.7 已完成。下一项是 P3.1 动作与音效共用事件，尚未开始。** 只接受 Three.js 全动画，Python 负责调度与合成。不迁移既有故事。新会话或上下文压缩后先核对用户本次范围、下表、工作树及相关文件，不重新做 P0，也不因读取计划启动下一阶段。每次完成开发子阶段时同步更新本节、对应状态和验证记录。开发进度与具体故事生产进度分开管理。

按用户逐阶段发起的方式工作。“继续”仅延续当前阶段。以 [AGENTS.md](AGENTS.md) 为准。提交或推送需要当次明确授权。保留旧项目、P0 实验和手工修改。禁止自动正式合成、自动审片、调用 Wan、上传私人素材或密钥。

## 技术路线与里程碑

Codex 的项目 Skill 做创作、分工和决策。Python 保留故事、真实配音时间线、任务、备份、预览与正式合成。Bun 和 rig-c 编译角色。Node.js 与 TypeScript 驱动 Chromium、Three.js WebGL2 和 rig-three。采用本机 WebSocket 逐帧确认，FFmpeg 优先用 VideoToolbox。针对 M4 16GB，串行单镜、单编码器、限制在途帧、按需加载和释放。新项目采用[全动画约定](animation_engine/references/full-animation.md)。每镜复用角色、场景、动作和环境，统一输出无声 MP4。PNG 保留作资产、样图和旧项目用途。

| 阶段 | 状态 | 目标与验收 |
|---|---|---|
| P0 技术验证 | 完成 | 水彩兔分层、原生 Physics、IK 与脚掌锁定、追蝶与视差跟拍、面部深度、多视角、固定步进和传帧性能。见 [P0 经验](animation_engine/references/p0-lessons.md) |
| P1 基础引擎与核心 Skill | 完成 | 六个项目 Skill，原画到模型，模型到 Three.js，模型样图与全视频分镜输出，现有 Python 接入 |
| P2 动作与镜头质量 | 完成 | 增加 motion-director、camera-director、scene-designer。优先建立稳定停顿、微表演与基础动作预设，沉淀呼吸、眨眼、注视、转头、耳尾跟随、步态、跳跃落地、脚锁、抓取、分层场景与平滑跟拍 |
| P3 完整生产 | 待开始 | 增加 sound-designer、animation-review。动作和音效共用事件，补齐依赖缓存、单镜备份、失败恢复、工作台、全视频素材管理与配音变化后的按镜重渲。用短故事按用户控制的阶段验收 |
| P4 高级扩展 | 按需 | 多角色互动、四足步态、复杂道具、水面倒影与水花、烟雾、柔性植物、多视角自动切换、参考动作重定向、空间运镜和本地自动分层 |

## P1 交付记录

- P1.1–P1.2 生产规则与[资产协议](animation_engine/references/p1.md)。由 story-creator 和 animation-director 分阶段调度。
- P1.3 [角色工具](animation_engine/tools/characters/README.md)支持版本化素材、网格、原生 rig-c 绑定和编译复核。
- P1.4–P1.5 [引擎](animation_engine/engine/README.md)接入 Python 时序与备份。原有试验留作参照。
- P1.6 两角色三镜技术验收通过。未做视觉或长时内存验收。

## P2 实施顺序

- P2.1 已完成 [动作导演](.agents/skills/motion-director/SKILL.md)与 motion.json actions 编排，支持帧与配音事件锚定。
- P2.2 已完成[微表演和跟随预设](animation_engine/engine/actions.md)，与原生轨道、弹簧和 Physics 共用模拟时钟。
- P2.3 已完成局部姿态、情绪、步态、跳跃、IK 支撑和道具平移跟随。三项引擎测试通过，脚锁用数值夹具验证，未做真实双腿角色视觉验收。预设需按绑定组合。
- P2.4 已完成 [scene-designer](.agents/skills/scene-designer/SKILL.md) 与[场景工具](animation_engine/tools/scenes/README.md)。支持版本化 PNG 图层、独立样图、锚点、活动区、视差、软阴影和环境动态。三项引擎测试通过，含临时场景复用、越界拒绝和离线渲染，未审片。
- P2.5 已完成 [camera-director](.agents/skills/camera-director/SKILL.md) 与[运镜库](animation_engine/engine/camera.md)。镜内相机配置统一为 framing，旧顶层运镜字段已移除，空间路径使用 framing.path。支持多主体焦点、变焦、死区、延迟、预判、限速和中心边界。4 项测试通过，含离线渲染与相机数值检查，未审片。
- P2.6 综合编排精简技术验收通过。临时目录重编 P0 兔子和测试角色，组合森林视差层、粒子、阴影及落点，Python 连续输出静止、事件微表演配空间路径、移动配双主体跟拍三镜。各 320×240、24 fps、12 帧，绘制 1/12/12 次，模拟 0/55/55 步。媒体、时序、动态姿态变化和临时目录清理通过。使用模拟事件，未审片或验证真实配音同步。

- P2.7 统一 video 和 L0–L4，删除旧分派及静态后期运镜入口。按[上游索引](animation_engine/references/professional-skills.md)区分本地技能、依赖与外部参考。情绪通过节拍和通用曲线组合。样例与夹具独立存放。接口和故事指南 12 项、连续性和时序 8 项、角色工具 8 项、引擎 4 项、工作台动作引用 1 项及 Vue 类型检查通过。未执行正式合成。

## 新会话交接

本地分支 `feat/threejs-animation`。先读项目规则并运行 `git status -sb`。开发按子阶段推进，优先通用 Skill 和成熟模块，精简说明与验证。保留 P0 和用户工作区。用户指定 P3.1 时只做下表第一项，不启动故事生产。

- 全镜 video，动作分级 L0–L4，优先能讲清剧情的最低等级。L0 可冻结全镜，L1 可只做一次微动作。镜内运镜仅用 framing。禁止恢复静态分镜或旧配置分派。
- 已有 9 个项目 Skill。按[来源索引](animation_engine/references/professional-skills.md)查上游。先复用现有工具，避免重复定义格式。
- P3.1 起点为 [任务时间线](scripts/visual_tasks.py)、[分镜调度与音效合并](scripts/visuals.py)、[引擎适配](scripts/threejs_backend.py)及[动作锚点](animation_engine/engine/performance.mjs)。现有 effects.json 使用 offset_sec，动作可绑定事件或帧。先统一换算规则，勿把录音绝对时间写回故事。

## P3 完整生产 · 尚未开始

| 顺序 | 交付 | 最小验收 |
|---|---|---|
| P3.1 音效设计 | 新增 sound-designer。动作和局部音效共享本镜事件起止、偏移与帧锚点。复用授权 WAV、去重及手动配置保护 | 改词重配后触点随时间线移动，越界和跨镜引用报错，手动条目不变 |
| P3.2 增量生产 | 按镜记录故事、语音事件、版本化资产、镜内配置、扩展及渲染参数依赖。分开判断画面、音效与预览是否过期 | 给出失效原因和受影响镜号。只改音量不重绘，变更共享资产只标记引用镜头 |
| P3.3 备份与恢复 | 补齐依赖快照、失败回滚与断点续做，保护手改和密钥 | 模拟单镜失败，原产物仍可用，恢复不覆盖其他镜头 |
| P3.4 工作台 | 展示全视频资产版本、动作等级、时序状态和重做范围，复用 CLI | 能区分缺失、过期、可复用，按用户指定范围串行执行 |
| P3.5 检查与返工 | 新增 animation-review，默认技术检查。仅用户明确要求时检查指定独立分镜与时间范围 | 区分观察与源码推断，只检查时不改文件，不分析成片 |
| P3.6 综合验收 | 短故事覆盖稳定停顿、微动作、接触音效、跨镜复用和单镜返工 | 工程验收用隔离夹具。真实生产逐阶段发起，批量先确认全部背景与角色样图，正式合成由用户手动控制 |

## P4 高级扩展 · 按实际故事需求选做

1. P4.1 角色互动与接触。双人交接、四足步态、复杂道具。验收接触点、支撑与释放。
2. P4.2 环境效果。按镜选择倒影、水花、烟雾或柔性植物。效果可关，记录资源成本。
3. P4.3 多视角与空间镜头。验证视角切换、遮挡、轴线和构图连续性。
4. P4.4 资产自动化。评估本地分层及参考动作重定向。使用授权素材，保留人工校正和回退路径。

## 当前可复查的测试

仓库根目录执行，均不需要 P0 素材或正式故事。

```sh
.venv/bin/python -B -m unittest discover -s animation_engine/tests -v
.venv/bin/python -B -m unittest discover -s tests -p test_story_continuity_schema.py -v
.venv/bin/python -B -m unittest discover -s tests -p test_visuals.py -v
```
