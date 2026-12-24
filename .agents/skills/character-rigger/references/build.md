# 绑定路线与交付

先按[工具说明](../../../../animation_engine/tools/characters/README.md)定位 CLI，运行 doctor。技术细节读工具目录 node_modules/@rig-c/core/skills 下版本一致的 rigc、rigc-rigging，按需补充 rigc-face 和 rigc-motion。复现[示例](../../../../animation_engine/tools/characters/tests/demo.mjs)时只使用临时目录。不要改动 P0。

## 选择骨架

- 常规独立部件用自动模式。rigid 以修正后的 pivot 为旋转中心。长耳、尾巴和围巾用 weighted_mesh，tip 指向真实末端。骨轴局部 +X 沿部件延伸，网格反向变换回局部坐标。先保证中立形状，再逐项调惯性、阻尼和强度。不要同时叠加自定义被动弹簧。
- 复杂结构写原生 rig.json 和 motion.json，设置 native=true。先看[真实编译测试](../../../../animation_engine/tools/characters/tests/characters.test.mjs)中的原生样例。原生贴图按 {id}.png 解析。普通部件与深度图的坐标范围必须一致，默认不裁透明边。手工权重必须按原生骨空间计算。
- IK 用两节相邻骨和独立目标骨，明确弯曲方向、可达区与脚底偏移。通过编译不代表足底锁定，运行时还需测实际末端误差。
- 面部变形使用 grid 时显式声明 invariants.meshSlots 与 meshTriangles 预算。深度图使用相同取向，控制骨驱动 slider，滑块名不等于控制骨名。按模型上限设角度，共用顶点的双轴应 additive 并声明 deformSliderCombinations。眼球超出眼眶用 alphaClip，不靠缩小全部表情掩盖。
- 基础 setup 为无自动轨道的中性姿态。微表演按需要分别授权控制，待机动画原名优先用 idle，映射为 clips.idle，检查 A15_IDLE_NO_MESH_BONE_KEYS 是否实际执行。controls 指向真实控制骨。动作回路首尾匹配，给稳定停顿留独立姿态。不得把某镜旁白时刻写入共享动作。用[独立引擎](../../../../animation_engine/engine/README.md)配置轨道、预热和冻结。

## 验收与修复

build 只生成新版本。核对 character.json 中根骨、控制器和动作名称，report.json 中约束、图集页与最终门检。缺控制骨回到映射或骨架，缺贴图回到配方，网格翻折先缩小允许控制范围或调整深度，不跳过验证。失败时保留原版本并按错误编号查 core/docs/AUTHORING.md。check 复核已发布资产，摘要不符时先保留手改。

汇报资产 ID、版本、路径、工具版本、PASS/FAIL/SKIP 数和影响交付的未验证项。当前不使用官方 Spine 解析器；未运行的往返测试、未覆盖姿态和画面质量独立列出。未授权渲染时停止在模型交付，不能直接用 rigc 的自动预览或审片命令。
