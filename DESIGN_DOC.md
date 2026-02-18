# 字幕生成系统架构重构设计方案 (React + FastAPI)

本文档描述了从单体应用向前后端分离架构的迁移计划。

## 1. 总体架构图

```mermaid
graph TD
    User[用户] --> Frontend[React Frontend (Vite)]
    Frontend -- HTTP/WebSocket --> Backend[FastAPI Backend]
    
    subgraph "后端处理流水线 (Pipeline)"
        direction TB
        Input[输入视频] --> AudioExt[音频抽取 (FFmpeg)]
        AudioExt --> UVR[人声分离 (UVR/Demucs)]
        UVR -- Vocal --> VAD[语音活动检测 (Silero VAD)]
        VAD -- Segments --> ASR[语音识别 (Faster-Whisper)]
        ASR -- Text+LocalTS --> Merger[时间戳还原 (Timestamp Restoration)]
        Merger -- Subtitles --> Output[字幕文件 (SRT/VTT)]
    end
    
    Backend --> Pipeline
```

## 2. 技术选型

### 前端 (Frontend)
- **框架**: React 18
- **构建工具**: Vite (快速构建)
- **UI 组件库**: Tailwind CSS + Radix UI / Shadcn UI (现代化、轻量)
- **状态管理**: Zustand (轻量级状态管理)
- **API 通信**: Axios (HTTP), Socket.IO-Client (实时日志/进度)
- **图标**: Lucide React

### 后端 (Backend)
- **框架**: FastAPI (高性能 Python Web 框架)
- **任务队列**: BackgroundTasks (内置) 或 Celery (可选，视任务复杂度定)
- **核心算法库**:
  - **音频处理**: `ffmpeg-python`
  - **人声分离 (UVR)**: `audio-separator` (支持 MDX-Net/VR Arch 模型) 或 `demucs`
  - **VAD**: `silero-vad` (PyTorch Hub) 或 `modelscope`
  - **ASR**: `faster-whisper` (现有)
  - **LLM**: `openai` / `langchain` (翻译与润色)

## 3. 详细模块设计

### 3.1 前端模块
1.  **上传区 (UploadZone)**: 支持拖拽上传，显示文件信息。
2.  **配置面板 (ConfigPanel)**:
    -   **模型设置**: Whisper 模型大小 (tiny/base/small/medium/large-v3)。
    -   **流程开关**: 启用 UVR (分离背景音)、启用 VAD (静音过滤)。
    -   **翻译设置**: 目标语言选择。
    -   **样式设置**: 硬字幕字体、大小、颜色。
3.  **任务监控 (TaskMonitor)**:
    -   实时进度条。
    -   详细日志终端 (Terminal View)。
4.  **结果预览 (ResultPreview)**:
    -   视频播放器 (Video.js / React-Player)。
    -   字幕编辑器 (简单文本编辑)。
    -   下载按钮 (SRT, VTT, 视频)。

### 3.2 后端接口 (API Endpoints)
- `POST /api/upload`: 上传视频文件。
- `POST /api/process`: 提交处理任务 (返回 task_id)。
- `GET /api/status/{task_id}`: 获取任务进度与日志 (SSE 或 WebSocket 更佳)。
- `GET /api/download/{file_id}`: 下载生成的文件。
- `GET /api/models`: 获取可用模型列表。

### 3.3 核心处理流程 (Core Pipeline)
1.  **预处理**: 接收视频，提取音频 (16kHz, mono)。
2.  **UVR (可选)**: 若启用，调用 UVR 模型分离 `Vocals` 和 `Instrumental`。仅保留 `Vocals` 进入下一步。
3.  **VAD**: 加载 Silero VAD 模型，对音频进行切片，获取 `speech_timestamps` (List[dict]: start, end)。
4.  **ASR**: 遍历 VAD 切片：
    -   对每个切片调用 Whisper 识别。
    -   **关键**: Whisper 返回的时间戳是相对于切片起点的。
    -   **还原**: `Global Start = Segment Start + Whisper Start`。
5.  **后处理**:
    -   翻译 (LLM/NLLB)。
    -   格式化 (SRT/VTT)。
    -   硬字幕烧录 (FFmpeg)。

## 4. 开发计划

### 第一阶段：项目初始化与原型
- [ ] 初始化 `frontend` (Vite+React) 和 `backend` (FastAPI) 目录结构。
- [ ] 配置前后端联调环境 (Proxy)。
- [ ] 实现基础文件上传与回显。

### 第二阶段：核心流水线迁移
- [ ] 移植 `faster-whisper` 逻辑到后端。
- [ ] 集成 `Silero VAD` 替换 `webrtcvad`。
- [ ] 集成 `UVR` (使用 `audio-separator` 或 `demucs`)。
- [ ] 实现时间戳对齐逻辑。

### 第三阶段：UI 完善与交互
- [ ] 实现配置面板。
- [ ] 实现实时日志流 (WebSocket/SSE)。
- [ ] 实现字幕预览与下载。

### 第四阶段：优化与打包
- [ ] 性能优化 (模型缓存)。
- [ ] 部署脚本 (Docker / PyInstaller)。
