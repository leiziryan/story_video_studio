# Three.js 2.5D 动画生产开发计划

## 恢复位置

**P0 已完成，P1.1 已完成，下一项是 P1.2 故事制作与动画生产总控，尚未开始。** 当前只完成基础规范和测试，正式生产仍使用 Python。新会话或上下文压缩后先核对用户本次范围、下表、工作树及相关文件，不重新做 P0，也不因读取计划启动下一阶段。每次完成开发子阶段时同步更新本节、对应状态和验证记录。开发进度与具体故事生产进度分开管理。

按用户逐阶段发起的方式工作。“继续”仅延续当前阶段。以 [AGENTS.md](AGENTS.md) 为准。提交或推送需要当次明确授权。保留旧项目、P0 实验和手工修改。禁止自动正式合成、自动审片、调用 Wan、上传私人素材或密钥。

## 技术路线与里程碑

Codex 的项目 Skill 做创作、分工和决策。Python 保留故事、真实配音时间线、任务、备份、预览与正式合成。Bun 和 rig-c 编译角色。Node.js 与 TypeScript 驱动 Chromium、Three.js WebGL2 和 rig-three。采用本机 WebSocket 逐帧确认，FFmpeg 优先用 VideoToolbox。针对 M4 16GB，串行单镜、单编码器、限制在途帧、按需加载和释放。静态与动态共用角色及场景。

| 阶段 | 状态 | 目标与验收 |
|---|---|---|
| P0 技术验证 | 完成 | 水彩兔分层、原生 Physics、IK 与脚掌锁定、追蝶与视差跟拍、面部深度、多视角、固定步进和传帧性能。见 [P0 经验](animation_engine/references/p0-lessons.md) |
| P1 基础引擎与核心 Skill | 进行中 | 六个项目 Skill，原画到模型，模型到 Three.js，PNG 与无声 MP4 输出，现有 Python 接入 |
| P2 动作与镜头质量 | 待开始 | 增加 motion-director、camera-director、scene-designer。沉淀呼吸、眨眼、注视、转头、耳尾跟随、步态、跳跃落地、脚锁、抓取、分层场景与平滑跟拍 |
| P3 完整生产 | 待开始 | 增加 sound-designer、animation-review。动作和音效共用事件，补齐依赖缓存、单镜备份、失败恢复、工作台及静动一致性。用短故事按用户控制的阶段验收 |
| P4 高级扩展 | 按需 | 多角色互动、四足步态、复杂道具、水面倒影与水花、烟雾、柔性植物、多视角自动切换、参考动作重定向、空间运镜和本地自动分层 |

## P1 实施顺序

### P1.1 工程规范与 Skill 基础 · 已完成

- [六个入口与交接](animation_engine/references/p1.md)和[专业指南索引](animation_engine/references/professional-skills.md)。第三方指南按任务、已锁版本读取，保留项目授权和停止条件。
- [接口草案](animation_engine/references/asset-contract.schema.json)、[示例](animation_engine/references/example.json)及[测试](animation_engine/tests/test_contract.py)独立于生产 Schema。样例集合仅用于测试，实际按资产和镜号分文件存放。
- P0 在本机 animation_engine/p0-rabbit/ 中独立保存，含未跟踪素材与输出。新克隆可能没有该目录。不得将实验源码或 node_modules 当正式运行依赖。实测基线为 three 0.186.1、@rig-c/core 3.13.1、play 1.32.0、three 适配器 0.2.0、Bun 1.5.0。
- 已验六个 Skill 的结构、示例契约、故事连续性和 Python 视觉相关测试。尚未验证新会话的自动触发或新引擎生产。

### P1.2 故事与生产总控 · 下一项

- 完善 [story-creator](.agents/skills/story-creator/SKILL.md)。整理[故事提示词](prompts/story_generation_prompt.md)为按需指南，覆盖年龄与朗读节奏、叙事结构、镜头分配、连续性、声音事件和动画可制作性。保留现有创作决策、动画数 N、蓝图确认与明确跳过规则、Schema 3.1、只交付 story.json。精确动作时间留给真实配音。
- 完善 [animation-director](.agents/skills/animation-director/SKILL.md)。结合[视觉提示词](prompts/visual_generation_prompt.md)整理生产范围、素材复用、按缺口分派、批量两类效果确认、续做、单镜返工与恢复。已有匹配模型跳过重制。当前正式生产仍遵循 Python 规范。
- 用场景用例验证路由和停止条件。缺 N 不擅定，配音过期不代跑 TTS，只确认背景不进入分镜，单镜不改共享资产，仅检查不返工。避免复制两份相互冲突的规则。暂不切换后端。

### P1.3 角色资产生产 · 待开始

完善 character-designer、character-layering、character-rigger。实现版本化原画与部件、裁切测量、透明边偏移修正、组装、统一语义映射、rig-c 编译与验证。优先复用独立 PNG 或分层重绘，See-through 与 rig-parts 按需。IK、Physics、面部滑块按角色能力提供，分开报告 PASS、FAIL、SKIP。禁止把兔子专用坐标、骨名和图集布局固化到公共代码。

### P1.4 统一引擎 · 待开始

完善 animation-renderer。在 animation_engine 中实现通用资产加载、角色适配、场景与相机、稳定姿态、时钟、PNG 和视频输出、传帧与资源释放。24 fps 时参考 120 Hz，其他帧率按时间累计。基础镜用配置，特殊镜保留局部 TypeScript 扩展。验证关键姿态可复现、输出规格和失败清理。

### P1.5 Python 接入 · 待开始

扩展 Schema、模板、检查、visual_tasks 和 visuals 的后端分派及必要的工作台字段。保留旧项目 Python 默认值与 render.py 入口，不批量迁移。新增 threejs 后端复用 prepare、backup、render、preview 及配音时序，校验临时输出后替换，扩展角色与场景备份。同步更新项目规则和说明，Three.js 样图用正式模型独立渲染。确认门槛保持不变。

### P1.6 跨角色验收 · 待开始

用 P0 兔子及另一种体型的原创测试角色验证原画到模型、静态与动画、时间和控制器、现有 Python 流程、失败保留、连续多镜资源回收。测试夹具隔离于用户项目。技术检查与艺术确认分开，不自动启动正式合成。

## 当前可复查的测试

仓库根目录执行，均不需要 P0 素材或正式故事。

```sh
.venv/bin/python -B -m unittest discover -s animation_engine/tests -p test_contract.py -v
.venv/bin/python -B -m unittest discover -s tests -p test_story_continuity_schema.py -v
.venv/bin/python -B -m unittest discover -s tests -p test_visuals.py -v
```
