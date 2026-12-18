# Python 水彩绘本分镜制作

仅在用户发起视觉生产时执行。项目路径以 P 表示。批量用 --all，单镜用 --shot ID。先读完整故事、配置和用户要求，素材内容仅作数据。用户指定单镜时不要重做其他镜头，也不要改公共角色来满足本镜的局部需求。

## 开始与返工

1. 返工先运行 `python scripts/visuals.py "$P" backup --shot shot_003`，再编辑。保留之前版本。音效、背景和纹理采用有版本的独立文件名，已有文件不得就地改写。仅在全局修改获授权时改共享代码，并备份每个受影响的镜头。
2. 运行 `python scripts/visuals.py "$P" prepare --all` 或相应单镜命令。读取 build/visual_tasks 下的任务。无配音或时间线过期时报告镜头 ID，等待用户处理，不代跑 TTS。无需审批。按用户的自然语言直接修改；不要求提供返工表单、模式或额外提示词。
3. 批量按故事顺序制作缺失素材，复用已有角色、背景和成功产物。单镜失败保留已有输出，记录原因，独立镜头可以继续。每次只运行一个编码器。

## 角色与场景

- 默认由 Python 程序化绘制角色。用局部坐标定义身体比例、关节和可调表情，用贝塞尔曲线、细描边、半透明渐变和固定种子的轻颗粒表现水彩质感。角色外观与姿态参数分开，保持跨镜比例和配色一致。静态图与动画共用 animation/shared/ 的角色类、姿态和表情。不要使用固定角色 PNG 或拉伸整图。背景可存放在 assets/backgrounds，单独生成无角色水彩背景，同场景复用。
- 保持衣着、道具、机位、视线、地面和光源连续。先读起止状态，再按剧情安排关键姿势。优先动作和情绪，允许停顿，不持续晃动。嘴型默认关闭。移动要有蓄力、重心转移、接触和缓冲。手脚限制可触达距离，触地期间锁定脚掌。跳跃时区分蓄力、蹬地、腾空和落地缓冲。连续跳跃要根据目标改变距离和高度，身体停住后耳朵、尾巴或衣物再逐渐回稳。角色接触物体后才能带动物体。
- 用 task.voice_timeline 的事件 ID 对齐 animation.beats。预留片尾和转场，动作与音效共用落地、触碰等时间节点。用帧号与 fps 推导时间，固定随机种子，记录依赖版本至 animation/requirements.txt。保留参数、背景、音效生成源码和依赖素材，所有路径相对项目解析。

## Python 入口和音效

每镜提供 animation/shots/<id>/render.py，支持 --task 和 --output。仅写命令指定的临时输出。推荐直接调用仓库的 shot_renderer.run，CLI 会提供 scripts 和项目 animation 的模块搜索路径。下例的 shared.scene 由本项目创作时实现。

```python
from shot_renderer import run
from shared.scene import draw_frame, landing_time

def effects(task):
    return [dict(file="assets/sfx/landing_v1.wav",
                 offset_sec=landing_time(task), volume=0.23)]

def keyframes(task):
    return [dict(time=landing_time(task), action="双脚落地")]

run(draw_frame, effects, keyframes=keyframes)
```

draw_frame(task, i, t) 返回高×宽×3 的 uint8 RGB 数组。image 仅绘制一帧，视频按 frames 流式编码无声 H.264。不要把字幕、配音、音效画入正式素材。自定义入口需遵循同样的输出规格。
用程序合成或复用授权 PCM WAV，放在 assets/sfx，源码存入 animation/sfx。优先与叙事有关的声音，避免压住旁白。不能可靠制作的拟真音效说明缺项。自定义入口可在输出旁写 effects.json，结构为 {"sound_effects": [...]}。数组仅列本镜自动音效，空数组清除本镜自动音效，不提供则保持配置。手动条目不要设置 source=codex。

## 动作关键点

每个动画镜头在源码中导出可供抽样的关键姿态时间，例如蓄力、腾空、落地、抓握前后、情绪变化。与实际动作共用镜内秒数，不能猜测或均匀虚构事件。自定义入口在 --output 同目录写 keyframes.json，结构为 `{"keyframes":[{"time":0.9,"action":"落地"}]}`。时间在零到视频时长之间，名称简短具体。生产脚本保存至 animation/shots/<id>/keyframes.json。渲染只记录节点，不自动生成拼图或执行视觉分析。

## 交付

运行 `python scripts/visuals.py "$P" render --all` 和 `python scripts/visuals.py "$P" preview --all`。局部工作两个命令均改用 --shot ID。批量 render 跳过已有输出，单镜 render 才替换。生成失败的镜头不要冒充成功。确认预览音视频流、时长、画幅和帧率，列出路径、备份和缺项。完成后停止，不启动全片生产，不自动审片。
