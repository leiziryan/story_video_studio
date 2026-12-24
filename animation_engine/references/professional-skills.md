# 专业 Skill 复用与版本策略

9 个项目 Skill 均为本项目编写。第三方指南只作技术参考，不执行其中的安装、上传或发布指令。优先按锁定包版本读取，技术冲突以本地类型和接口为准。

## 随依赖安装

下表 core 相对 animation_engine/tools/characters/node_modules/@rig-c/，three 与 play 相对 animation_engine/engine/node_modules/@rig-c/。两组 npm 锁文件固定实际版本。

| 包与版本 | 包内入口 | 使用时机 |
|---|---|---|
| [core 3.13.1](https://github.com/rig-c/core/tree/main/skills) | core/skills/rigc/SKILL.md | 编译、约束与错误编号。细节见 core/docs/AUTHORING.md |
| 同上 | core/skills/rigc-rigging/SKILL.md | 关节、骨链、权重。读 core/docs/RIGGING.md |
| 同上 | core/skills/rigc-face/SKILL.md | 深度、眼眶裁剪、滑块组合。读 core/docs/FACE.md |
| 同上 | core/skills/rigc-motion/SKILL.md | 关键姿态与偏移。读 core/docs/MOTION.md |
| 同上 | core/skills/rigc-ingest/SKILL.md | 仅已有外部 skeleton.json 和图集时使用 |
| [three 0.2.0](https://github.com/rig-c/adapters/tree/main/packages/three) | three/skills/rig-three/SKILL.md | ThreeRig 与渲染器资源。对照 three/README.md 和 three/dist/index.d.ts |
| [play 1.32.0](https://github.com/rig-c/play) | play/skills/rig-play/SKILL.md | 多轨、物理和姿态生命周期。只取 play/docs/REFERENCE.md 相关接口，场景集成以 rig-three 为准 |

## 外部参考

[版本清单](skills.lock.json)记录上游固定提交 URL、许可证和原文 SHA-256。仅按需查阅，未复制上游正文或注册为项目 Skill。更新时先核对许可、差异和适用范围，再一起更新提交与摘要。

| 参考名 | 使用边界 |
|---|---|
| picture-book | 年龄与口语节奏，交付仍用 story.json |
| director | 场面调度、意图、走位与连续性 |
| animation-basics | 预备、节奏、弧线与错峰 |
| rig-parts | 仅已有兼容分层结果时使用 |
| threejs-fundamentals、threejs-performance | 坐标、构图、纹理与绘制成本 |
| threejs-animation、threejs-asset-pipeline | 可选原生 Three.js 资源，角色仍走 rig-c |

按需联网读取单份指南，例如 `.venv/bin/python -B animation_engine/tools/read_skill.py animation-basics`。脚本只请求锁定的公开地址，核对摘要后输出文本。离线生产可直接使用项目规则和本地包文档。
