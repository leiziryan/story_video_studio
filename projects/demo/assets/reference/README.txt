将单人、清晰、无配乐的参考录音放在此目录。demo 旁白使用 voice_narrator.wav，咔咔使用 voice_kaka.wav。
在 render_config.json 的 tts.voices.<speaker_id>.reference 中填写相对项目根目录的路径。
即使使用 text 模式，原声也会影响音色、音区、轻重和节奏。建议先对比平静句和转折句，再调整情绪强度。
详见仓库 README.md 第 5.1 节“先选参考音频，再调参数”。
