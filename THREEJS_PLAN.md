# Three.js 2.5D 动画生产开发计划

## 恢复位置

**P0 至 P2.3 已完成。下一项是 P2.4 场景设计与分层，尚未开始。** 新项目默认 Three.js 全动画，Python 调度两个后端，保留旧项目。新会话或上下文压缩后先核对用户本次范围、下表、工作树及相关文件，不重新做 P0，也不因读取计划启动下一阶段。每次完成开发子阶段时同步更新本节、对应状态和验证记录。开发进度与具体故事生产进度分开管理。

按用户逐阶段发起的方式工作。“继续”仅延续当前阶段。以 [AGENTS.md](AGENTS.md) 为准。提交或推送需要当次明确授权。保留旧项目、P0 实验和手工修改。禁止自动正式合成、自动审片、调用 Wan、上传私人素材或密钥。

## 技术路线与里程碑

Codex 的项目 Skill 做创作、分工和决策。Python 保留故事、真实配音时间线、任务、备份、预览与正式合成。Bun 和 rig-c 编译角色。Node.js 与 TypeScript 驱动 Chromium、Three.js WebGL2 和 rig-three。采用本机 WebSocket 逐帧确认，FFmpeg 优先用 VideoToolbox。针对 M4 16GB，串行单镜、单编码器、限制在途帧、按需加载和释放。新项目采用[全动画约定](animation_engine/references/full-animation.md)。每镜复用角色、场景、动作和环境，统一输出无声 MP4。PNG 保留作资产、样图和旧项目用途。

| 阶段 | 状态 | 目标与验收 |
|---|---|---|
| P0 技术验证 | 完成 | 水彩兔分层、原生 Physics、IK 与脚掌锁定、追蝶与视差跟拍、面部深度、多视角、固定步进和传帧性能。见 [P0 经验](animation_engine/references/p0-lessons.md) |
| P1 基础引擎与核心 Skill | 完成 | 六个项目 Skill，原画到模型，模型到 Three.js，模型样图与全视频分镜输出，现有 Python 接入 |
| P2 动作与镜头质量 | 进行中 | 增加 motion-director、camera-director、scene-designer。优先建立稳定停顿、微表演与基础动作预设，沉淀呼吸、眨眼、注视、转头、耳尾跟随、步态、跳跃落地、脚锁、抓取、分层场景与平滑跟拍 |
| P3 完整生产 | 待开始 | 增加 sound-designer、animation-review。动作和音效共用事件，补齐依赖缓存、单镜备份、失败恢复、工作台、全视频素材管理与配音变化后的按镜重渲。用短故事按用户控制的阶段验收 |
| P4 高级扩展 | 按需 | 多角色互动、四足步态、复杂道具、水面倒影与水花、烟雾、柔性植物、多视角自动切换、参考动作重定向、空间运镜和本地自动分层 |

## P1 实施顺序

### P1.1 工程规范与 Skill 基础 · 已完成

- [六个入口与交接](animation_engine/references/p1.md)和[专业指南索引](animation_engine/references/professional-skills.md)。第三方指南按任务、已锁版本读取，保留项目授权和停止条件。
- [接口草案](animation_engine/references/asset-contract.schema.json)、[示例](animation_engine/references/example.json)及[测试](animation_engine/tests/test_contract.py)独立于生产 Schema。样例集合仅用于测试，实际按资产和镜号分文件存放。
- P0 在本机 animation_engine/p0-rabbit/ 中独立保存，含未跟踪素材与输出。新克隆可能没有该目录。不得将实验源码或 node_modules 当正式运行依赖。实测基线为 three 0.186.1、@rig-c/core 3.13.1、play 1.32.0、three 适配器 0.2.0、Bun 1.5.0。
- 已验六个 Skill 的结构、示例契约、故事连续性和 Python 视觉相关测试。尚未验证新会话的自动触发或新引擎生产。

### P1.2 故事与生产总控 · 已完成

- 完善 [story-creator](.agents/skills/story-creator/SKILL.md)。整理[故事提示词](prompts/story_generation_prompt.md)为按需指南，覆盖年龄与朗读节奏、叙事结构、镜头分配、连续性、声音事件和动画可制作性。保留混合模式的动画数 N、蓝图确认与明确跳过规则、Schema 3.1、只交付 story.json。精确动作时间留给真实配音。
- 完善 [animation-director](.agents/skills/animation-director/SKILL.md)。结合[视觉提示词](prompts/visual_generation_prompt.md)整理生产范围、素材复用、按缺口分派、批量两类效果确认、续做、单镜返工与恢复。已有匹配模型跳过重制。当前正式生产仍遵循 Python 规范。
- 用场景用例验证路由和停止条件。混合模式缺 N 不擅定，配音过期不代跑 TTS，只确认背景不进入分镜，单镜不改共享资产，仅检查不返工。避免复制两份相互冲突的规则。暂不切换后端。

- 已交付五份专项指南与[按章节读取工具](.agents/skills/story-creator/scripts/read_prompt.py)。工作台继续读取完整原提示词，四组章节合并与原文一致。视觉总控区分批量补缺、重做全部、局部返工和预览恢复。
- 本阶段验证通过两个入口的格式、内部链接、6 项引擎目录测试、6 项连续性测试及 2 项配音时序测试。独立只读模拟覆盖缺 N、N=0、蓝图修改、只确认背景、配音过期、单镜返工、只检查、全量重做和已有模型复用九种请求。未测试全新会话自动发现率或真实生产。

### P1.2 补充 · 新故事全动画 · 已完成

- 新故事默认所有镜头都是 video，不询问 N。按剧情分配 L0 ambient、L1 subtle、L2 action、L3 performance、L4 custom，不设比例。可完全静止，保留每镜独立起止状态。旧 Python 故事及用户明确选择的混合模式保留原规则。
- 当前 Python 兼容交付只使用现行字段，全部为视频时 N 由实际镜头数推导。Three.js 目标策略 full_animation 无配额，animation.motion_level 属于[接口草案](animation_engine/references/asset-contract.schema.json)。[两镜示例](animation_engine/references/full-animation.example.json)仅供测试。P1.5 前不修改生产 Schema、模板、CLI 或工作台，不自动迁移。
- 六个 Skill 已同步。验证覆盖等级、完全静止、镜头引用、跨层拒绝 image、Python 全视频兼容及旧混合规则。正式渲染和多镜内存验收仍在后续阶段。

### P1.3 角色资产生产 · 已完成

完善 character-designer、character-layering、character-rigger。实现版本化原画与部件、裁切测量、透明边偏移修正、组装、统一语义映射、rig-c 编译与验证。优先复用独立 PNG 或分层重绘，See-through 与 rig-parts 按需。IK、Physics、面部滑块按角色能力提供，保留稳定中性姿态、可复用待机与可关闭的微表演控制，分开报告 PASS、FAIL、SKIP。禁止把兔子专用坐标、骨名和图集布局固化到公共代码。

- 三个角色 Skill 已接入[角色工具与配方指南](animation_engine/tools/characters/README.md)。按 doctor、prepare、build、check 操作。自动模式提供刚性部件及双节加权骨链，可选 Physics。复杂角色通过原生 rig.json、motion.json 定制。按角色 ID 和版本共享资产，镜内动作时序留给分镜。
- 使用独立临时素材运行 8 项 Node 测试，覆盖支点修正、斜向网格、打包、IK、深度滑块、空动作、版本保护与失败处理。空目录样例用 rig-c 3.13.1 和 Bun 1.5.0 编译，最终打包 26 PASS、0 FAIL、27 SKIP（含未使用 Spine 官方解析器的往返检查）。复核成功，重复构建返回 reuse。详见各版本 report.json。
- 当前只验证素材处理和模型编译。中性装配图不作为正式样图。运行时姿态、微表演开关、物理预热与冻结、实际画面和资源占用留给 P1.4。

### P1.4 统一引擎 · 已完成

完善 animation-renderer。在 animation_engine 中实现通用资产加载、角色适配、场景与相机、稳定姿态、时钟、独立 PNG 样图和全时长 MP4 分镜输出（含静止镜）、传帧与资源释放。24 fps 时参考 120 Hz，其他帧率按时间累计。基础镜用配置，特殊镜保留局部 TypeScript 扩展。验证关键姿态可复现、输出规格和失败清理。

- [独立引擎](animation_engine/engine/README.md) 与 animation-renderer 已就绪。作业使用 taskExcerpt，允许可信局部 TS。按镜共享模型，120 Hz 累计步进，原生多轨与物理，程序跟随、预热、单角色保持和整镜冻结。无动作角色通过内存空轨推进控制。
- npm test --prefix animation_engine/engine 使用隔离角色实际验证 Chromium、PNG、无声 H.264、29 fps 双实例复用、重复关键姿态、冻结、控制和扩展失败清理。未审片，长镜和多体型内存验收留给 P1.6。未接入 Python。

### P1.5 Python 接入 · 已完成

扩展 Schema、模板、检查、visual_tasks 和 visuals 的后端分派及必要的工作台字段。保留旧项目 Python 默认值与 render.py 入口，不批量迁移。新项目默认 threejs + full_animation，统一起止状态和运动等级，移除全动画配额与静态后期运镜。新增 threejs 后端复用 prepare、backup、render、preview 及配音时序，校验临时输出后替换，扩展角色与场景备份。同步更新项目规则和说明，Three.js 样图用正式模型独立渲染。确认门槛保持不变。

- 已接入 [Python 分派](scripts/visuals.py)与[Three.js 适配器](scripts/threejs_backend.py)。shot.json 引用版本，motion.json 配置运动，可选 hook.ts、effects.json。prepare、backup、render、preview 共用原入口。工作台新建模板、提示词与项目 Skill 已同步。
- 按本次要求精简检查。新模板通过 Schema 与连续性检查，旧 demo 通过 check_story，Vue 类型检查通过。临时空场景从 Python produce 到引擎输出 320×240 两帧视频并通过媒体与时序检查。未做完整故事、真实配音预览、备份恢复或跨角色验收。

### P1.6 跨角色验收 · 精简通过

用 P0 兔子及另一种体型的原创测试角色验证原画到模型、独立样图、全动画连续多镜（静止、微表演、动作）、时间和控制器、现有 Python 流程、失败保留、连续多镜资源回收。测试夹具隔离于用户项目。技术检查与艺术确认分开，不自动启动正式合成。

精简验收使用 P0 兔子原画与原生绑定副本、另一体型的测试角色。两模型重编译及独立 PNG 成功。Python produce 连续输出静止、微表演、移动三镜（320×240、24 fps、各 12 帧），模拟事件和帧控制，媒体与时序检查通过，未残留引擎临时目录。失败清理沿用 P1.4 结果，未复测恢复、长时内存或视觉效果。

## P2 实施顺序

- P2.1 已完成 [动作导演](.agents/skills/motion-director/SKILL.md)与 motion.json actions 编排，支持帧与配音事件锚定。
- P2.2 已完成[微表演和跟随预设](animation_engine/engine/actions.md)，与原生轨道、弹簧和 Physics 共用模拟时钟。
- P2.3 已完成局部姿态、情绪、步态、跳跃、IK 支撑和道具平移跟随。三项引擎测试通过，脚锁用数值夹具验证，未做真实双腿角色视觉验收。预设需按绑定组合。
- P2.4 下一项，scene-designer 与场景分层工具。
- P2.5 待开始，camera-director 与构图、跟拍、运镜库。
- P2.6 待开始，综合编排与精简验收。

## 当前可复查的测试

仓库根目录执行，均不需要 P0 素材或正式故事。

```sh
.venv/bin/python -B -m unittest discover -s animation_engine/tests -v
.venv/bin/python -B -m unittest discover -s tests -p test_story_continuity_schema.py -v
.venv/bin/python -B -m unittest discover -s tests -p test_visuals.py -v
```
