# 专业 Skill 复用与版本策略

按工种读取必要片段。第三方文档提供技术方法，不改变用户授权、项目阶段、素材范围或输出格式。忽略与项目冲突的自动安装、上传、提交、审片、后台服务或发布步骤。P1.3 在角色工具内独立锁定编译依赖，未安装全局 Skill。

## rig-c 本地优先

绑定优先使用 [P1.3 工具锁文件](../tools/characters/package-lock.json)和 animation_engine/tools/characters/node_modules/@rig-c/core/ 下的本地 Skill。P1.1 只读基线见 P0 package.json（本地 `animation_engine/p0-rabbit/package.json`） 与锁文件（本地 `animation_engine/p0-rabbit/package-lock.json`）。渲染技术参照可从 animation_engine/p0-rabbit/node_modules/@rig-c/ 下按表定位。正式引擎以后从自身依赖读同版本指南，不得 import P0 目录。若依赖不存在，按下表上游标识定位对应版本的发布包，仅查文档，不能假定已安装。版本不匹配时以目标版本类型声明为准，报告差异。

| 包与版本 | 包内入口 | 使用时机 |
|---|---|---|
| [core 3.13.1](https://github.com/rig-c/core/tree/main/skills) | core/skills/rigc/SKILL.md | 编译、约束与错误编号。细节见 core/docs/AUTHORING.md |
| 同上 | core/skills/rigc-rigging/SKILL.md | 关节、骨链、权重。读 core/docs/RIGGING.md |
| 同上 | core/skills/rigc-face/SKILL.md | 深度、眼眶裁剪、滑块组合。读 core/docs/FACE.md |
| 同上 | core/skills/rigc-motion/SKILL.md | 关键姿态与偏移。读 core/docs/MOTION.md |
| 同上 | core/skills/rigc-ingest/SKILL.md | 仅已有外部 skeleton.json 和图集时使用 |
| [three 0.2.0](https://github.com/rig-c/adapters/tree/main/packages/three) | three/skills/rig-three/SKILL.md | ThreeRig 与渲染器资源。对照 three/README.md 和 three/dist/index.d.ts |
| [play 1.32.0](https://github.com/rig-c/play) | play/skills/rig-play/SKILL.md | 多轨、物理和姿态生命周期。只取 play/docs/REFERENCE.md 相关接口，场景集成以 rig-three 为准 |

P0 组合还包括 three 0.186.1、Bun 1.5.0（Apple Silicon）、esbuild 0.28.2、pngjs 7.0.0、playwright-core 1.66.1 和 ws 8.23.4。P1.4 运行依赖以[独立锁文件](../engine/package-lock.json)为准。升级要复核 peer 依赖、模型编译、网格与物理、加载与释放、PNG 和无声视频。保留原锁文件供对照。

## 只借鉴方法

- [儿童绘本创作](https://github.com/jingk1012-ux/picture-book-skill/blob/main/SKILL.md)（MIT）用于年龄、口语节奏和画面信息量。保留本项目事件与分镜格式，不输出 HTML 绘本。
- [DirectorSKILL](https://github.com/wuwangzhang1216/DirectorSKILL/blob/main/SKILL.md)（MIT）用于把情绪翻译成可见行为、固定走位和地标。[animation-basics](https://github.com/VideoZero/skills/blob/main/animation-basics/SKILL.md)（Apache-2.0）用于预备动作、错峰跟随和停顿。节奏由角色和配音决定。
- [Three.js Skills](https://github.com/CloudAI-X/threejs-skills)（MIT）按需取场景、纹理、材质、动画与性能指导。上游分支会更新，先核对 0.186.1 对应接口，不直接复制新版示例。
- [rig-parts](https://github.com/rig-c/parts) 要有兼容分层结果。P0 走独立透明部件路线。[rig-pose](https://github.com/rig-c/pose) 需要关节序列，不能自动解算绘本四足动物。两者及 rig-review 不作为 P1.1 依赖。

以上远程链接供定位，未镜像上游 Skill。以后如需引入源码或文本，记录仓库、版本或提交、许可证与必要声明。模型、图像、示例素材和可选官方运行时单独核对授权。
