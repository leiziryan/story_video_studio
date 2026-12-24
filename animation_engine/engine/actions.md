# 角色表演预设

在镜内 motion.json 顶层使用 actions 数组。没有 actions 时不自动添加表演。每项 actor 是镜内实例，control 是 character.json 的 controls 键。frame 从 0 起，或改用 event、edge（start 或 end）、offsetSec，事件按实际配音向上对齐输出帧。duration 包含首尾，至少两帧，不得跨镜。

以下示例要求角色有对应控制、事件后至少 24 帧。视线先到，头部随后过冲回稳，身体最后跟上。按实际绑定校准正负方向。

```json
{
  "actions": [
    {"actor":"kit","control":"eye.x","preset":"gaze","event":"sound","duration":4,"property":"x","amount":5,"persist":true},
    {"actor":"kit","control":"head.yaw","preset":"headTurn","event":"sound","offsetSec":0.08,"duration":10,"amount":12,"persist":true},
    {"actor":"kit","control":"chest","preset":"bodyFollow","event":"sound","offsetSec":0.2,"duration":13,"amount":4,"persist":true},
    {"actor":"kit","control":"lid","preset":"blink","frame":15,"duration":6,"property":"scaleY","amount":-0.94}
  ]
}
```

## 通道和组合

每项只改变一个局部属性。amount 默认 1，rotation 默认单位度，x/y 为模型像素，scaleX/scaleY 为比例增量。叠加在原生轨道及弹簧上。persist 默认 false，结束后撤销偏移。保持终点用 true，随后用反向同幅动作回中。hold 预设保持常量偏移，整角色冻结用顶层 hold。cycles 为完整周期数，默认 1。避免同骨重复累加或缩放穿零。

| 意图 | 预设与用法 |
|---|---|
| 微表演 | breathing 胸部小幅起伏，blink 分开安排非等间隔闭眼，gaze 眼球位移，headTurn 轻过冲，bodyFollow 延后启动，secondaryMotion 阻尼跟随，weightShift 重心偏移，settle 余振 |
| 姿态 | smooth 平滑进入，release 回到基准，overshoot 轻微过冲，pulse 单次起落，stop 收势 |
| 移动 | swing 周期摆动，stride 交替脚步。jump 驱动重心 y，land 用于单独落地 |
| 手部 | wave 挥动，伸手用 overshoot，握紧用 smooth |

情绪由姿态组合表达。惊讶可先停、眼神转向、再抬头。只需要让观众知道角色听见时，耳尖动一下即可。具体角度与方向由绑定决定。

## 接触

以下例子要求 49 帧、两条可用的原生 IK 腿和独立道具层。骨架根保持单位变换，目标骨直接挂根，XY 世界平面内移动。步幅须在两腿可达范围内。先按模型 pixelsPerUnit 换算，再调整路径。

```json
{
  "moves":{"kit":[{"frame":48,"value":[0.8,0,0]}]},
  "actions":[
    {"actor":"kit","preset":"stride","control":"foot.L","side":"left","lift":0.08,"cycles":2,"frame":0,"duration":49},
    {"actor":"kit","preset":"stride","control":"foot.R","side":"right","lift":0.08,"cycles":2,"frame":0,"duration":49},
    {"actor":"kit","preset":"grab","control":"hand","layer":"basket","frame":10,"duration":25}
  ]
}
```

stride 把 moves 分为交替摆动和世界空间支撑，lift 为世界高度，gait 默认 walk，run 缩短支撑。plant 在给定时间内单独固定目标，不能与同足 stride 重叠。抓取前用 overshoot 将手送到接触点。grab 保留初始偏移或用 offset [x,y] 指定世界偏移，仅随手平移，结束后保留最后位置。一个道具层限一个角色。没有自动碰撞、地形检测或跨角色交接。
