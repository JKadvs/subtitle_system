# 开发文档（本地视频字幕生成系统）

## 架构概览
- 单机运行，核心文件：[app.py](file:///e:/Trae_project/subtitle_system/app.py)（Gradio 界面 + 处理流水线）。
- 关键步骤：FFmpeg 抽音频 → VAD（可选）→ 本地 ASR（faster-whisper）→（翻译可选）→ 写 SRT/VTT → 软字幕封装（可选硬字幕）。
- 外部依赖：
  - FFmpeg/ffprobe（必须，命令行可用）。
  - Python 包：`gradio`、`faster-whisper`（可选，若用本地 ASR）、`webrtcvad`（可选，VAD）。
  - 翻译可选：设置 `DEEPL_API_KEY` 使用 DeepL API。

## 目录结构
```
subtitle_system/
 ├─ app.py                  # 主程序（界面 + 流水线）
 ├─ DEVELOPMENT.md          # 本开发文档
 └─ USER_GUIDE.md           # 使用手册
```
运行时会在视频同级生成 `workspace/` 存储工件：
```
workspace/
 ├─ audio_16k.wav           # 抽取的人声音轨（16kHz/mono）
 ├─ result.srt              # SRT 字幕
 ├─ result.vtt              # WebVTT 字幕
 ├─ with_subs_soft.mkv      # 软字幕封装后的视频
 └─ with_subs_burned.mp4    # 硬字幕视频（可选）
```

## 关键模块说明
- 音频抽取：`extract_audio()`，使用 FFmpeg 输出 16kHz PCM WAV。
- VAD：`run_webrtc_vad()`，优先使用 `webrtcvad`，缺失则整段视为语音。
- ASR：`asr_local_faster_whisper()`，基于 `faster-whisper`，模型名由环境变量 `WHISPER_LOCAL_MODEL` 控制（默认 `small`），`WHISPER_USE_CUDA=1` 使用 GPU。
- 翻译：`translate_text_list()`，若设置 `DEEPL_API_KEY` 则调用 DeepL；无则原样返回。
- 字幕写出：`write_srt()` / `write_vtt()`。
- 视频封装：
  - 软字幕：`mux_soft_subtitle()`（MKV 容器，直接封装 SRT）。
  - 硬字幕：`burn_hard_subtitle()`（FFmpeg 字幕滤镜，重编码）。

## 质量与扩展
- 若需严格按 VAD 片段调用 ASR，可将 `process_video()` 中 ASR 调用拆分为遍历 `speech_segs` 分段识别并拼接。
- 说话人分离（Diarization）与关键词/实体抽取可集成第三方 API，在生成 `Segment` 时补充 `speaker` 字段，并在字幕行前加标签。
- 领域词库与受限润色可在写字幕前插入文本处理环节，保证不改变时间轴。

## 常见问题
- 找不到 FFmpeg/ffprobe：将 FFmpeg 所在目录加入 PATH，或将完整路径写入 `cmd` 列表。
- 本地 ASR 报错：安装 `faster-whisper` 并保证具备相应模型；或改用云端 API 路线（需自行扩展）。
- 硬字幕耗时：为重编码过程，长视频请优先使用软字幕封装。

