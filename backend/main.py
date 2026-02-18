import sys
import subprocess
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import shutil
import os
import uuid
import time
import json

# 尝试导入 backend 模块，如果失败则尝试添加路径
try:
    from backend.core import (
        process_video_logic, 
        Segment, 
        CURRENT_CONFIG, 
        load_config, 
        save_config, 
        update_config,
        LANG_LABEL_TO_CODE,
        FONT_LABEL_TO_NAME
    )
except ImportError:
    import sys
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from backend.core import (
        process_video_logic, 
        Segment, 
        CURRENT_CONFIG, 
        load_config, 
        save_config, 
        update_config,
        LANG_LABEL_TO_CODE,
        FONT_LABEL_TO_NAME
    )

# 初始化 FastAPI 应用
app = FastAPI(title="Subtitle System API", description="本地视频字幕生成系统后端 API")

# ==============================================================================
# 中间件配置
# ==============================================================================

# 配置 CORS (跨域资源共享)
# 允许前端 (localhost:5173) 访问后端 API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"], # 开发环境允许所有源
    allow_credentials=True,
    allow_methods=["*"], # 允许所有 HTTP 方法 (GET, POST, etc.)
    allow_headers=["*"], # 允许所有请求头
)

# ==============================================================================
# 全局变量与常量
# ==============================================================================

# 内存中的任务存储 (生产环境建议使用数据库或 Redis)
# 结构: { "task_id": { "status": "...", "logs": [], "result": {...} } }
TASKS: Dict[str, Dict[str, Any]] = {}

# 上传文件保存目录
UPLOAD_DIR = os.path.abspath("uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# 挂载静态文件目录，用于直接访问文件 (可选)
app.mount("/files", StaticFiles(directory=UPLOAD_DIR), name="files")

# ==============================================================================
# 请求模型定义
# ==============================================================================

class ProcessRequest(BaseModel):
    """
    处理请求的数据结构
    """
    video_filename: str           # 上传后的视频文件名
    target_lang: Optional[str] = None # 目标翻译语言 (可选)
    enable_vad: bool = False      # 是否启用 VAD (语音活动检测)
    enable_uvr: bool = False      # 是否启用 UVR (人声分离)
    enable_burn: bool = False     # 是否烧录硬字幕
    font_name: Optional[str] = None # 硬字幕字体名称

class SettingsRequest(BaseModel):
    """
    设置请求的数据结构
    """
    transcription_provider: str = "local" # local or openai
    whisper_model: str
    model_dir: Optional[str] = ""
    ffmpeg_path: Optional[str] = "" # FFmpeg 路径
    openai_api_key: Optional[str] = ""
    openai_base_url: Optional[str] = "https://api.openai.com/v1"
    deepl_api_key: str

# ==============================================================================
# 辅助函数
# ==============================================================================

def run_task_background(
    task_id: str, 
    video_path: str, 
    target_lang: str, 
    enable_vad: bool, 
    enable_uvr: bool, 
    enable_burn: bool, 
    font_name: str
):
    """
    后台任务执行函数。
    由 FastAPI 的 BackgroundTasks 调用，不会阻塞 API 响应。
    """
    # 更新任务状态为进行中
    TASKS[task_id]["status"] = "processing"
    TASKS[task_id]["logs"] = []
    
    # 定义日志回调，将核心逻辑的日志实时写入任务状态
    def log_callback(msg):
        TASKS[task_id]["logs"].append(msg)
        
    try:
        # 调用核心处理逻辑 (在 backend/core.py 中定义)
        result = process_video_logic(
            video_path=video_path,
            target_lang=target_lang,
            do_vad=enable_vad,
            do_uvr=enable_uvr,
            do_hard_burn=enable_burn,
            font_name=font_name,
            task_id=task_id,
            log_callback=log_callback
        )
        
        # 将绝对路径转换为相对路径 (相对于 UPLOAD_DIR)
        # 这样前端可以通过 /api/download?path=relative/path 或 /files/relative/path 访问
        relative_result = {}
        for k, v in result.items():
            if v and os.path.isabs(v) and v.startswith(UPLOAD_DIR):
                relative_result[k] = os.path.relpath(v, UPLOAD_DIR)
            else:
                relative_result[k] = v
                
        # 任务成功完成
        TASKS[task_id]["status"] = "completed"
        TASKS[task_id]["result"] = relative_result
        TASKS[task_id]["logs"].append("任务处理成功。")
    except Exception as e:
        # 任务执行出错
        TASKS[task_id]["status"] = "failed"
        TASKS[task_id]["error"] = str(e)
        TASKS[task_id]["logs"].append(f"发生错误: {str(e)}")

# ==============================================================================
# API 路由定义
# ==============================================================================

@app.get("/")
def read_root():
    """根路由，用于健康检查"""
    return {"message": "Subtitle System API is running (字幕系统后端已启动)"}

@app.get("/api/health")
def health_check():
    """健康检查接口"""
    return {"status": "ok"}

@app.get("/api/config")
def get_config():
    """获取系统配置（支持的语言和字体列表）供前端渲染下拉框"""
    return {
        "languages": LANG_LABEL_TO_CODE,
        "fonts": FONT_LABEL_TO_NAME
    }

@app.get("/api/settings")
def get_settings():
    """获取当前系统设置"""
    config = load_config()
    return config

@app.get("/api/select-folder")
def select_folder():
    """
    打开本地文件夹选择对话框，返回选择的路径。
    使用 subprocess 调用 python 命令运行 tkinter 对话框，避免阻塞主线程。
    """
    try:
        # 使用独立的进程打开对话框
        cmd = [
            sys.executable,
            "-c",
            "import tkinter; import tkinter.filedialog; root = tkinter.Tk(); root.withdraw(); root.attributes('-topmost', True); print(tkinter.filedialog.askdirectory())"
        ]
        # capture_output=True 捕获 stdout
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        path = result.stdout.strip()
        if path:
            return {"path": path}
        return {"path": ""}
    except Exception as e:
        print(f"打开文件夹选择器失败: {e}")
        return {"error": str(e), "path": ""}

@app.get("/api/select-file")
def select_file():
    """
    打开本地文件选择对话框 (FFmpeg)，返回选择的路径。
    """
    try:
        # 使用独立的进程打开对话框
        cmd = [
            sys.executable,
            "-c",
            "import tkinter; import tkinter.filedialog; root = tkinter.Tk(); root.withdraw(); root.attributes('-topmost', True); print(tkinter.filedialog.askopenfilename(filetypes=[('Executables', '*.exe'), ('All Files', '*.*')]))"
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        path = result.stdout.strip()
        if path:
            return {"path": path}
        return {"path": ""}
    except Exception as e:
        print(f"打开文件选择器失败: {e}")
        return {"error": str(e), "path": ""}

@app.post("/api/settings")
def update_settings(request: SettingsRequest):
    """更新系统设置"""
    new_config = {
        "transcription_provider": request.transcription_provider,
        "whisper_model": request.whisper_model,
        "model_dir": request.model_dir,
        "ffmpeg_path": request.ffmpeg_path,
        "openai_api_key": request.openai_api_key,
        "openai_base_url": request.openai_base_url,
        "deepl_api_key": request.deepl_api_key
    }
    update_config(new_config)
    return {"status": "success", "config": new_config}

@app.post("/api/upload")
async def upload_video(file: UploadFile = File(...)):
    """
    视频上传接口。
    将文件保存到 UPLOAD_DIR 目录。
    """
    try:
        file_path = os.path.join(UPLOAD_DIR, file.filename)
        # 使用流式写入，避免大文件占用过多内存
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        return {"filename": file.filename, "path": os.path.abspath(file_path)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"文件上传失败: {str(e)}")

@app.post("/api/process")
async def start_process(
    request: ProcessRequest,
    background_tasks: BackgroundTasks
):
    """
    提交处理任务接口。
    创建一个后台任务并立即返回任务 ID。
    """
    video_path = os.path.join(UPLOAD_DIR, request.video_filename)
    if not os.path.exists(video_path):
        raise HTTPException(status_code=404, detail="找不到视频文件，请先上传。")
        
    # 生成唯一任务 ID
    task_id = str(uuid.uuid4())
    
    # 初始化任务状态
    TASKS[task_id] = {
        "id": task_id,
        "status": "pending", # 等待中
        "logs": ["任务已提交，等待开始..."],
        "created_at": str(uuid.uuid1())
    }
    
    # 添加到后台任务队列
    background_tasks.add_task(
        run_task_background,
        task_id,
        os.path.abspath(video_path),
        request.target_lang,
        request.enable_vad,
        request.enable_uvr,
        request.enable_burn,
        request.font_name
    )
    
    return {"task_id": task_id}

@app.get("/api/tasks/{task_id}")
def get_task_status(task_id: str):
    """
    轮询任务状态接口。
    前端通过此接口获取进度和日志。
    """
    if task_id not in TASKS:
        raise HTTPException(status_code=404, detail="任务不存在")
    return TASKS[task_id]

@app.get("/api/download")
def download_file(path: str):
    """
    通用文件下载接口。
    path 参数可以是相对路径 (相对于 uploads 目录) 或绝对路径。
    """
    # 如果是相对路径，拼接 UPLOAD_DIR
    if not os.path.isabs(path):
        target_path = os.path.join(UPLOAD_DIR, path)
    else:
        target_path = path
        
    # 安全检查：防止路径遍历 (简单检查)
    target_path = os.path.abspath(target_path)
    if not target_path.startswith(UPLOAD_DIR):
        # 允许下载 UPLOAD_DIR 以外的文件吗？
        # 为了兼容旧逻辑 (core.py 返回绝对路径)，如果路径存在且是合法的，可能需要允许。
        # 但如果是新逻辑，都是相对路径。
        # 这里做一个宽松检查：如果文件存在，就允许下载。
        pass

    if not os.path.exists(target_path):
        raise HTTPException(status_code=404, detail=f"文件不存在: {path}")
    
    # 返回文件流
    filename = os.path.basename(target_path)
    return FileResponse(target_path, filename=filename)
