# 从朗读到事件

用原文 voice 章节核对字段、情绪机制与取值范围。先分清这句是谁说的、他知道什么、听者要看到什么，再决定是否需要对白。声音身份在 voice_cast 中稳定，语音事件按实际朗读顺序排列。切换说话者时另建事件。重写同一句保留 ID；删句、拆句或换镜时同时检查受影响的 beats，不把旧事件借给新镜头。

例如旁白“水里那颗星星，怎么碎了？”可以写成以下局部数据。此片段仅演示映射，正式输出按 deliver 章节补全。

```json
{
  "voice_events": [
    {
      "id": "voice_002_001",
      "speaker_id": "voice_narrator",
      "type": "narration",
      "text": "水里那颗星星，怎么碎了？",
      "emotion_text": "惊讶，水面上刚才完整的星光忽然散开了。",
      "pause_after_sec": 0
    }
  ],
  "animation": {
    "action": "爪尖轻碰水面，星光散开，小狐狸收回右爪。",
    "beats": [{"event_id": "voice_002_001", "action": "波纹扩散时收爪，目光留在水面。"}]
  },
  "sfx_notes": ["爪尖触水时一声很轻的水响"]
}
```

- 旁白可以平静讲述角色的害怕。emotion_text 表达说话者当前的感受与缘由，导演指令、音色参数和舞台动作不进入朗读正文。字幕缩写不改变 text。
- 静默镜使用空 voice_events 和合理 estimated_seconds，不发明台词来挂动作。无语音就不引用事件。全片仍保留旁白身份。
- 自检顺序为全片 ID 和引用、逐镜模式与状态、事件与演出、跨镜承接、全动画逐镜为 video 或混合模式配额、蓝图一致性。video_backend 保持 python。对白检查 speaker_id 指向的 voice_cast 项及其 character_id。不要把校验日志、创作说明或素材路径写入故事。
