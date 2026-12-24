# P1.3 本地角色资产工具

只做角色资产。输入是本地可信的、已分离的 PNG 或透明分层重绘图和标定配方。不会自动推断原画中被遮住的内容、调用生图服务、启动浏览器或生产分镜。使用独立的 Node 工具目录，不导入 P0，不依赖 Python 生产代码。

## 复现

从仓库根运行。使用 Node ≥22.18。首次安装到本工具专用目录，已有依赖时无需重装。Apple Silicon 附带本地 Bun 1.5.0，其他环境可将 BUN_BIN 指向 Bun ≥1.4 的可执行文件绝对路径。

```sh
T=animation_engine/tools/characters
npm --prefix "$T" ci --ignore-scripts --no-audit --no-fund
node "$T/cli.mjs" doctor
npm --prefix "$T" test
```

在空临时目录运行最小技术样例。demo 生成两个几何部件和配置，不读取故事、用户素材或 P0。

```sh
T=animation_engine/tools/characters
P="$(mktemp -d)"
node "$T/tests/demo.mjs" "$P/input"
node "$T/cli.mjs" prepare "$P/input" "$P"
node "$T/cli.mjs" build "$P/input" "$P"
node "$T/cli.mjs" check test_actor "$P" 1
```

实际使用时将 input 换成独立的素材工作目录，P 换成已存在的项目根。生产环境不要运行 demo。prepare 只生成独立装配检查目录 build/character_samples/{id}/{version}/sample-*/art，含裁切结果、源文件副本、assembly.png、measurements.json 和拟发布的 parts.json。后者的相对路径指向未来正式位置。可重复调整标定；不以这张检查图代替正式渲染样图。

## 配方与坐标

参考[可运行样例](tests/demo.mjs)和[配方校验](recipe.schema.json)。配方名固定为 recipe.json，引用同目录文件名（ASCII 字母、数字、下划线、短横线和扩展名），不引用远程文件、子路径或符号链接。只列出允许归档的源文件，不包含密钥。为节约 M4 内存，单张输入图与画布不超过 16777216 像素，单边不超过 16384。

- contract 为 1。asset.id 对应故事角色，asset.version 是正整数。canvas 为组装宽高，origin 为画布根锚点，pixelsPerUnit 为正。建模使用像素，运行时再换算到世界单位。sources 可列原画 PNG、提示词 TXT 和设计 JSON，原样归档。
- 每项 parts[] 的 source 为独立 PNG 或分层图。crop 是可选的 [左,上,宽,高]，默认整图。position 是**去透明边之前**裁片左上角在画布的位置，pivot 和 tip 都相对该裁片左上角。图片坐标向下为正。自动模式默认 trim=true，原生模式默认 false。非零 alpha 全部保留。输出 parts.json 的位置和支点已修正，不能当作输入再修正一次。
- parent 引用父部件或 null，drawOrder 为互异整数，从小到大绘制。部件 ID 同时作为生成的 PNG 文件名，避免大小写冲突。输出须落在组装画布内。replacement 仅归档并交给原生绑定，不叠入中性装配。
- 自动模式支持 rigid 和 weighted_mesh。后者须给出 tip，使用从 pivot 指向 tip 的两节骨链、8×8 网格单元、连续权重。可选 physics 的 strength、damping、inertia 均需明确，作用于两节骨。root 与自动生成的 {id}_tip 名称保留。复杂权重、替换表情、IK、深度和滑块使用原生模式。
- native=true 时同目录提供 rig.json，按部件 ID 引用 {id}.png。深度图在 depthMaps 中单列。保留原 rig 与 motion，编译副本仅调整 images 目录。原生规格自行负责骨架、旋转中心与权重；position 和 pivot 仅用于组装对照。不要同时设置自动 tip 或 physics。
- 可选 motion.json 为 rigc-motion/1。缺省只生成 setup 状态，不伪造待机动画。bones 和 controls 为语义到真实骨名，clips 为语义到真实动画名。缺省根映射 root。待机动画原名建议用 idle，以便 rig-c 执行 A15_IDLE_NO_MESH_BONE_KEYS 检查。约束能力从实际编译结果提取，不能凭名称推断角色能完成某项表演。示例尾巴控制指向骨骼，并不代表已经实现了镜内控制器。

## 输出与恢复

| 路径 | 交付物 |
|---|---|
| assets/characters/{id}/{version}/ | source/ 原始输入、parts/ 部件与深度图、measurements.json、assembly.png |
| animation/characters/{id}/{version}/ | 修正后的 parts.json、rig.json、motion.json、character.json、build.log、report.json 和 manifest.json |
| 上述目录的 compiled/ | skeleton.model.json、skeleton.json、skeleton.atlas、编译器生成的图集页和 run.json |

build 在同项目临时目录用 rig-play 配置执行真实 rigc build --pack，分别保留完整日志和最终打包检查的 PASS、FAIL、SKIP。使用 cli_core.ts，不含 Spine 官方解析器，A00_ROUNDTRIP_PARSE 应标为 SKIP。错误返回非零并输出原因。check 校对已记录文件摘要与映射，不重跑编译，不做视觉评价。输入相同且输出校验一致时返回 reuse；源文件或工具版本需要升级时使用新 asset.version。禁止覆盖手改。

两个目标目录分别改名发布，普通失败会尝试回滚。断电等硬中断可能留下单侧目录或 .character-* 临时目录。先核对原始配方和已发布版本，保留现场，使用新版本恢复，不自动清除历史。按角色串行构建。不能把 assembly.png 或编译成功当成 Three.js 角色效果验收。
