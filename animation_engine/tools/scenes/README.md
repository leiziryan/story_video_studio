# 场景分层与复用

复用角色工具的 PNG 和 Schema 依赖及[离线引擎](../../engine/README.md)。在项目外或工作目录准备 scene.json 与已分层 PNG，文件名仅用 ASCII 字母、数字、下划线、短横线。以项目根路径 P 为例，输出 PNG 父目录须已存在。

```sh
node animation_engine/tools/scenes/build.mjs INPUT "$P"
node animation_engine/tools/scenes/sample.mjs "$P" forest 1 "$P/build/forest-1.png" 1024 1344
```

build 将配置和贴图一起存到 animation/scenes/forest/1/，原子发布目录，按摘要复用已有版本。修改使用新版本。sample 从正式场景生成独立无角色样图，不读配音。保持旧版 scene.json 外部贴图路径兼容。

```json
{
  "contract":1,
  "asset":{"id":"forest","version":1},
  "camera":{"type":"orthographic","height":4,"position":[0,0,6],"target":[0,0,0]},
  "anchors":{"trail":[-0.5,-1,0]},
  "area":{"min":[-1,-1.4],"max":[1,0]},
  "shadow":{"size":[0.8,0.14],"opacity":0.32},
  "layers":[
    {"id":"far","file":"forest.png","size":[4,5],"position":[0,0,-3],"parallax":0.25},
    {"id":"ground","file":"path.png","size":[4,2],"position":[0,-1,-1]},
    {"id":"grass","file":"grass.png","size":[0.8,1],"position":[1,-1.3,1],"ambient":{"type":"sway","amount":0.05,"period":4}},
    {"id":"air","file":"dot.png","size":[0.025,0.025],"position":[0,0,2],"opacity":0.5,"ambient":{"type":"dust","count":16,"spread":[3,4],"period":7}}
  ]
}
```

- shot.json 的 scene 引用 id 与 version。演员使用 "anchor":"trail" 或 position 二选一。area 约束锚点、角色根和 moves 路径点，单位为世界 XY，不代表轮廓碰撞检测。shadow 在角色根部绘制软椭圆，适合脚底为原点的平地角色，不模拟真实投影。
- 图层中心为 position，size 为世界宽高。按初始 Z 从小到大合成。正交平移时 parallax=0 随相机，1 固定世界，2 加倍相对位移。透视相机通常保留 1，用距离产生视差。检查最宽构图两侧是否留足余量。
- ambient 按输出时间采样，period 单位秒，phase 单位周期。sway 绕底边摆动，amount 为弧度。drift 水平漂移，glow 改变透明度。leaves、dust、fireflies 使用单张透明粒子纹理，size 为单粒尺寸，spread 为分布宽高，amount 为世界单位摆幅，count 每层最多 128。采用实例绘制。关闭动态时省略 ambient，整镜 freeze 保持首帧。
- 普通镜头只需要一张底图。准备多层时按遮挡关系分别绘制或生成无角色底图和带透明通道的独立前景。补齐会被运镜露出的边缘。工具不自动推断单图深度或补绘遮挡区域。
