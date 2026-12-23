# P1.4 单镜离线引擎

在仓库根目录安装锁定依赖。需要 Node 22+、WebGL2 Chromium、FFmpeg 和 ffprobe。默认浏览器同 P0 的 macOS Chromium 1255，其他路径设置 CHROME。macOS 默认 h264_videotoolbox，不支持时可明确设置 STAGE_CODEC=libx264。

```sh
npm ci --prefix animation_engine/tools/characters
npm ci --prefix animation_engine/engine
npm test --prefix animation_engine/engine
node animation_engine/engine/render.mjs PROJECT JOB.json TEMP.mp4
node animation_engine/engine/render.mjs PROJECT JOB.json TEMP.png
```

输出父目录须存在，目标须未占用。PNG 取独立初始化姿态，单角色透明样图使用空 layers 和单实例。MP4 输出完整无声视频。不要直接写生产路径。只运行可信本地输入。可选第四参数为显式选择的可信 TS 模块路径，默认导出同步函数，接收 {frame,fps,scene,camera,rigs}，初始化帧及后续每个模拟步调用，frame 可为小数。不得自行推进 rig、发起网络请求或引入墙钟与未设种子的随机数。扩展可调整镜头与程序控制，不能绕开输出检查。

## 作业

见[可运行测试](test.mjs)和[接口定义](../references/asset-contract.schema.json)。独立 JSON 包含 width、height（正偶数）、shot、task（taskExcerpt，整数 fps 1–120）。正式分镜由 scripts/visuals.py 根据 Python 任务生成，当前不要改写故事。scene.json 在 animation/scenes/{id}/{version}/，角色使用 P1.3 已校验版本。图层路径使用项目相对 ASCII 文件名，PNG 贴图。世界坐标 Y 向上，角色比例为 scale / pixelsPerUnit。按初始 Z 从小到大排列，等深按图层再角色的输入顺序。移动不会自动交换遮挡顺序。

以下字段均为作业顶层可选项，可按需合并。

```json
{
  "warmup": 60,
  "moves": {"kit": [{"frame": 24, "value": [1,0,0]}]},
  "follow": "kit",
  "cameraMove": [{"frame": 36, "value": [0,0,6]}],
  "lookAt": [{"frame": 36, "value": [0,0.6,0]}],
  "bindings": {"kit": {"tail.raise": {"property":"rotation","gain":22,"omega":14,"damping":0.8}}},
  "tracks": [
    {"actor":"kit","frame":6,"track":1,"clip":"wave","alpha":0.8,"mix":0.18,"loop":false},
    {"actor":"kit","frame":30,"track":1,"clip":null,"mix":0.2}
  ]
}
```

- 初始 controls 与 timeline 使用语义名。目标范围 [-1,1]，默认按 30 度增量旋转。也可选 x/y（模型像素）、scaleX/scaleY（局部增量）。omega 默认 16，范围 (0,45]，damping 默认 0.86，范围 [0.4,1.2]。事件向上对齐输出帧，目标经弹簧响应，达到峰值有延迟。
- moves 为实例位置曲线，cameraMove 和 lookAt 分别控制相机与目标。关键帧严格递增，平滑插值。follow 跟随实例相对起点的 XY 位移。世界平移只向原生物理发送一次增量。相机位置和目标分别阻尼。预热默认 60 个 120 Hz 步，可设 0–600。
- actor.clip 为循环基础动作。tracks 按帧在 0–31 轨触发，mix 单位秒，alpha 为权重，additive 默认为 false。一次动作结束后保持末姿，clip 为 null 淡出，轨 0 回到中性。运行时在内存添加保留名 __studio_setup__ 空轨以推进无动作角色的物理与控制。升级 rig-play 时复测。
- hold 为保持首姿的实例 ID 数组。freeze=true 固定整镜首帧，忽略后续动作和运镜。静止镜仍输出全部帧。每镜单进程组，逐帧确认，不并发启动多个作业。
- 返回 count、draws、steps、models、末帧绘制调用数 calls、关键姿态数值 signature 和 ms（含浏览器启动与编码，不含构建与清理）。失败检查输入版本、帧号、浏览器和编码器，再用新临时目标重试。禁止据数值推断画面质量。

角色表演参阅 [actions 预设](actions.md)。
