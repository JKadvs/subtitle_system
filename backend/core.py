import os
import subprocess
import shutil
import time
import json
from dataclasses import dataclass
from typing import List, Tuple, Optional, Dict
import requests
import torch

# ==============================================================================
# 配置管理
# ==============================================================================

CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")

def load_config() -> dict:
    """加载配置文件，如果不存在则返回默认值"""
    default_config = {
        "transcription_provider": "local", # "local" or "openai"
        "whisper_model": "small",
        "model_dir": "", # 模型下载/存储路径，为空则使用默认
        "ffmpeg_path": "", # FFmpeg 可执行文件路径，为空则尝试自动查找
        "openai_api_key": "",
        "openai_base_url": "https://api.openai.com/v1",
        "deepl_api_key": ""
    }
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return {**default_config, **json.load(f)}
        except Exception as e:
            print(f"配置文件加载失败: {e}，使用默认配置。")
            return default_config
    return default_config

def save_config(config: dict) -> None:
    """保存配置到文件"""
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"配置文件保存失败: {e}")

# 初始化配置
CURRENT_CONFIG = load_config()

# 兼容旧配置结构
if "ffmpeg_path" not in CURRENT_CONFIG:
    CURRENT_CONFIG["ffmpeg_path"] = ""

def get_config_value(key: str, default=None):
    """获取配置值，优先从内存配置读取，其次从环境变量"""
    # 优先从内存配置读取
    if key in CURRENT_CONFIG and CURRENT_CONFIG[key]:
        return CURRENT_CONFIG[key]
    
    # 映射环境变量名
    env_map = {
        "whisper_model": "WHISPER_LOCAL_MODEL",
        "deepl_api_key": "DEEPL_API_KEY",
        "openai_api_key": "OPENAI_API_KEY",
        "openai_base_url": "OPENAI_BASE_URL"
    }
    
    if key in env_map:
        return os.environ.get(env_map[key], default)
    
    return default

def update_config(new_config: dict):
    """更新配置并处理副作用（如重置模型缓存）"""
    global CURRENT_CONFIG, WHISPER_MODEL
    
    old_model = CURRENT_CONFIG.get("whisper_model")
    CURRENT_CONFIG.update(new_config)
    save_config(CURRENT_CONFIG)
    
    # 如果模型参数改变，重置缓存
    if new_config.get("whisper_model") != old_model:
        print(f"模型配置变更: {old_model} -> {new_config.get('whisper_model')}，正在卸载旧模型...")
        WHISPER_MODEL = None
        # 显式清理显存（如果可能）
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

# ==============================================================================
# 配置区域：语言与字体映射
# ==============================================================================

# 语言代码映射：前端显示名称 -> DeepL/Whisper 使用的代码
LANG_LABEL_TO_CODE: Dict[str, str] = {
    "中文": "ZH",
    "英语": "EN",
    "日语": "JA",
    "韩语": "KO",
    "法语": "FR",
    "德语": "DE",
    "西班牙语": "ES",
    "葡萄牙语": "PT",
    "俄语": "RU",
    "阿拉伯语": "AR",
}

# 字体映射：前端显示名称 -> 系统字体文件名（用于硬字幕烧录）
FONT_LABEL_TO_NAME: Dict[str, str] = {
    "微软雅黑 (Windows默认)": "Microsoft YaHei",
    "黑体": "SimHei",
    "宋体": "SimSun",
    "Arial (英文通用)": "Arial",
    "Times New Roman (学术)": "Times New Roman",
}

# ==============================================================================
# 数据结构定义
# ==============================================================================

@dataclass
class Segment:
    """
    表示一个字幕片段
    start: 开始时间（秒）
    end: 结束时间（秒）
    text: 字幕文本内容
    speaker: 说话人标识（可选）
    """
    start: float
    end: float
    text: str
    speaker: Optional[str] = None

# ==============================================================================
# 全局模型缓存（避免重复加载）
# ==============================================================================
WHISPER_MODEL = None
VAD_MODEL = None

def get_whisper_model():
    """
    获取或加载 Faster-Whisper 模型。
    首次调用时会下载并加载模型到内存/显存。
    """
    global WHISPER_MODEL
    if WHISPER_MODEL is None:
        try:
            from faster_whisper import WhisperModel
            # 从配置读取模型大小，默认为 'small'
            # 可选值：tiny, base, small, medium, large-v3
            model_name = get_config_value("whisper_model", "small")
            
            # 判断是否使用 CUDA (NVIDIA显卡加速)
            device = "cuda" if os.environ.get("WHISPER_USE_CUDA") == "1" else "cpu"
            print(f"正在加载 Whisper 模型: {model_name}，使用设备: {device}...")
            
            # 获取自定义模型路径
            model_dir = get_config_value("model_dir")
            download_root = None
            if model_dir:
                # 如果指定了路径，则使用该路径下的 whisper 子目录，避免混淆
                download_root = os.path.join(model_dir, "whisper")
                os.makedirs(download_root, exist_ok=True)
                print(f"使用自定义 Whisper 模型路径: {download_root}")

            # compute_type="int8" 可以减少内存占用且速度更快，精度损失很小
            WHISPER_MODEL = WhisperModel(model_name, device=device, compute_type="int8", download_root=download_root)
        except ImportError:
            print("错误：未安装 faster-whisper 库。")
            return None
    return WHISPER_MODEL

def transcribe_with_openai(audio_path: str) -> List[Segment]:
    """
    使用 OpenAI API 进行转录。
    返回 Segment 列表。
    """
    api_key = get_config_value("openai_api_key")
    if not api_key:
        raise ValueError("未配置 OpenAI API Key，无法使用 API 转录。")
        
    base_url = get_config_value("openai_base_url", "https://api.openai.com/v1")
    url = f"{base_url.rstrip('/')}/audio/transcriptions"
    
    print(f"正在调用 OpenAI API: {url} ...")
    
    headers = {
        "Authorization": f"Bearer {api_key}"
    }
    
    try:
        with open(audio_path, "rb") as f:
            files = {
                "file": ("audio.wav", f, "audio/wav")
            }
            data = {
                "model": "whisper-1",
                "response_format": "verbose_json"
            }
            # 增加超时时间，因为上传和处理可能需要较长时间
            response = requests.post(url, headers=headers, files=files, data=data, timeout=300)
            
        if response.status_code != 200:
            raise RuntimeError(f"OpenAI API 请求失败: {response.status_code} - {response.text}")
            
        result = response.json()
        segments = []
        for seg in result.get("segments", []):
            segments.append(Segment(
                start=seg["start"],
                end=seg["end"],
                text=seg["text"].strip(),
                speaker=None
            ))
        return segments
            
    except Exception as e:
        print(f"OpenAI API 转录出错: {e}")
        raise

# ==============================================================================
# 辅助函数：时间格式化
# ==============================================================================

def fmt_srt(ts: float) -> str:
    """将秒数转换为 SRT 格式的时间戳 (00:00:00,000)"""
    ms = int(ts * 1000)
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def fmt_vtt(ts: float) -> str:
    """将秒数转换为 WebVTT 格式的时间戳 (00:00:00.000)"""
    ms = int(ts * 1000)
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"

# ==============================================================================
# 核心功能函数
# ==============================================================================

def find_ffmpeg() -> str:
    """尝试自动查找 FFmpeg 可执行文件路径"""
    # 1. 检查 PATH
    try:
        subprocess.run(["ffmpeg", "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        return "ffmpeg"
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass

    # 2. 检查常见安装位置 (Windows)
    common_paths = [
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
        os.path.join(os.getcwd(), "ffmpeg.exe"),
        os.path.join(os.getcwd(), "bin", "ffmpeg.exe"),
    ]
    
    for path in common_paths:
        if os.path.exists(path):
            print(f"自动找到 FFmpeg: {path}")
            return path
            
    return ""

def get_ffmpeg_cmd() -> str:
    """获取 FFmpeg 命令路径，优先使用配置，其次自动查找"""
    # 1. 检查配置
    config_path = get_config_value("ffmpeg_path")
    print(f"DEBUG: Checking configured ffmpeg_path: '{config_path}'")
    if config_path:
        exists = os.path.exists(config_path)
        print(f"DEBUG: os.path.exists('{config_path}'): {exists}")
        if exists:
            return config_path
        else:
            print(f"DEBUG: Configured path '{config_path}' not found!")
    else:
        print("DEBUG: No ffmpeg_path configured.")
        
    # 2. 自动查找
    found_path = find_ffmpeg()
    if found_path:
        return found_path
        
    # 3. 检查系统 PATH 中的 ffmpeg
    if shutil.which("ffmpeg"):
        return "ffmpeg"

    # 4. 如果都没找到，抛出明确的错误
    # 不再返回 "ffmpeg" 让 subprocess 去碰壁，而是直接告诉用户问题所在
    error_msg = (
        "错误：系统未检测到 FFmpeg。\n"
        "原因：\n"
        "1. 系统环境变量 PATH 中没有 ffmpeg。\n"
        "2. 配置文件中未指定有效的 ffmpeg_path。\n"
        "解决办法：\n"
        "请安装 FFmpeg 并添加到 PATH，或者在网页设置中手动选择 ffmpeg.exe 的路径。"
    )
    # 这里打印一下，确保控制台也能看到
    print(error_msg)
    raise RuntimeError(error_msg)

def extract_audio(input_video: str, output_wav: str) -> None:
    """
    使用 FFmpeg 从视频中提取音频。
    强制转换为 16kHz 单声道 WAV 格式（Whisper 模型要求的格式）。
    """
    ffmpeg_cmd = get_ffmpeg_cmd()
    
    cmd = [
        ffmpeg_cmd, "-y", "-i", input_video,
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
        output_wav,
    ]
    
    try:
        # check=True 会在命令执行失败时抛出异常
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    except FileNotFoundError:
        error_msg = (
            "错误：找不到 FFmpeg。\n"
            "请确保已安装 FFmpeg 并将其添加到系统环境变量 PATH 中，\n"
            "或者在设置中指定 FFmpeg 的可执行文件路径 (ffmpeg.exe)。"
        )
        print(error_msg)
        raise RuntimeError(error_msg)
    except subprocess.CalledProcessError as e:
        error_msg = f"FFmpeg 执行失败: {e.stderr.decode() if e.stderr else '未知错误'}"
        print(error_msg)
        raise RuntimeError(error_msg)

def run_uvr(input_wav: str, output_dir: str) -> str:
    """
    运行 UVR (Ultimate Vocal Remover) 进行人声分离。
    依赖 audio-separator 库。
    返回分离出的人声文件路径。
    """
    try:
        from audio_separator.separator import Separator
    except ImportError:
        print("警告：未安装 audio-separator，跳过 UVR 步骤。")
        return input_wav
        
    print(f"正在对 {input_wav} 进行人声分离...")
    
    # 获取自定义模型路径
    model_dir = get_config_value("model_dir")
    model_file_dir = None
    if model_dir:
        # 使用 uvr 子目录
        model_file_dir = os.path.join(model_dir, "uvr")
        os.makedirs(model_file_dir, exist_ok=True)
        print(f"使用自定义 UVR 模型路径: {model_file_dir}")
    else:
        # 默认路径
        model_file_dir = "/tmp/audio-separator-models/"

    # 初始化分离器
    separator = Separator(output_dir=output_dir, model_file_dir=model_file_dir)
    # 加载模型 (MDX-Net 模型的 Kim_Vocal_2 效果较好且速度适中)
    # 首次运行会自动下载模型文件
    separator.load_model(model_filename="Kim_Vocal_2.onnx") 
    
    # 开始分离
    output_files = separator.separate(input_wav)
    
    # 在输出文件中寻找包含 "Vocals" 的文件
    vocal_file = None
    for f in output_files:
        if "Vocals" in f or "vocals" in f:
            vocal_file = os.path.join(output_dir, f)
            break
            
    if vocal_file and os.path.exists(vocal_file):
        return vocal_file
    
    return input_wav

def translate_text_list(texts: List[str], target_lang: Optional[str]) -> List[str]:
    """
    调用 DeepL API 翻译文本列表。
    需要设置环境变量 DEEPL_API_KEY。
    """
    if not target_lang:
        return texts
        
    deepl_key = get_config_value("deepl_api_key", "")
    if not deepl_key:
        print("提示：未设置 DEEPL_API_KEY，跳过翻译。")
        return texts

    try:
        url = "https://api-free.deepl.com/v2/translate"
        out_texts: List[str] = []
        # 逐条翻译（实际生产中建议批量合并请求以节省配额）
        for t in texts:
            payload = {"auth_key": deepl_key, "text": t, "target_lang": target_lang.upper()}
            r = requests.post(url, data=payload, timeout=30)
            if r.ok:
                j = r.json()
                out_texts.append(j["translations"][0]["text"])
            else:
                out_texts.append(t)
        return out_texts
    except Exception as e:
        print(f"翻译出错: {e}")
        return texts

def write_srt(segments: List[Segment], srt_path: str) -> None:
    """生成 SRT 字幕文件"""
    with open(srt_path, "w", encoding="utf-8") as f:
        for idx, seg in enumerate(segments, start=1):
            f.write(f"{idx}\n")
            f.write(f"{fmt_srt(seg.start)} --> {fmt_srt(seg.end)}\n")
            if seg.speaker:
                f.write(f"[{seg.speaker}] {seg.text}\n")
            else:
                f.write(f"{seg.text}\n")
            f.write("\n")

def write_vtt(segments: List[Segment], vtt_path: str) -> None:
    """生成 WebVTT 字幕文件"""
    with open(vtt_path, "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for seg in segments:
            f.write(f"{fmt_vtt(seg.start)} --> {fmt_vtt(seg.end)}\n")
            if seg.speaker:
                f.write(f"[{seg.speaker}] {seg.text}\n\n")
            else:
                f.write(f"{seg.text}\n\n")

def mux_soft_subtitle(input_video: str, srt_path: str, output_video: str) -> None:
    """
    将 SRT 字幕封装进视频（软字幕）。
    使用流复制模式 (-c copy)，速度极快，无画质损失。
    """
    ffmpeg_cmd = get_ffmpeg_cmd()
    cmd = [
        ffmpeg_cmd, "-y", "-i", input_video, "-i", srt_path,
        "-c", "copy", "-map", "0", "-map", "1",
        "-metadata:s:s:0", "language=chi", # 默认标记为中文
        output_video,
    ]
    
    print(f"DEBUG: Executing FFmpeg cmd: {cmd}") # 调试日志
    
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    except (FileNotFoundError, OSError) as e:
        # WinError 2 通常是找不到 ffmpeg 可执行文件
        raise RuntimeError(f"无法执行 FFmpeg (路径: {ffmpeg_cmd})。请确保 FFmpeg 已安装并在设置中正确配置路径。详细错误: {e}")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"FFmpeg 封装失败: {e.stderr.decode() if e.stderr else '未知错误'}")

def burn_hard_subtitle(input_video: str, srt_path: str, output_video: str, font: Optional[str] = None) -> None:
    """
    将字幕烧录到视频画面中（硬字幕）。
    需要重新编码视频，速度较慢。
    """
    # 构建字幕样式字符串
    # Windows 下路径处理比较麻烦，需要转义
    style = f"force_style='FontName={font},Fontsize=18'" if font else "force_style='Fontsize=18'"
    
    # 路径转义技巧：将反斜杠替换为正斜杠，并转义冒号
    srt_path_fwd = srt_path.replace("\\", "/")
    srt_path_esc = srt_path_fwd.replace(":", "\\:")
    
    ffmpeg_cmd = get_ffmpeg_cmd()
    cmd = [
        ffmpeg_cmd, "-y", "-i", input_video,
        "-vf", f"subtitles='{srt_path_esc}':{style}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "23", # 使用 H.264 编码
        "-c:a", "aac", # 音频转码为 AAC，确保 MP4 兼容性
        output_video,
    ]
    
    print(f"DEBUG: Executing FFmpeg cmd: {cmd}") # 调试日志
    
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    except (FileNotFoundError, OSError) as e:
        raise RuntimeError(f"无法执行 FFmpeg (路径: {ffmpeg_cmd})。请确保 FFmpeg 已安装并在设置中正确配置路径。详细错误: {e}")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"FFmpeg 烧录失败: {e.stderr.decode() if e.stderr else '未知错误'}")

# ==============================================================================
# 主流程控制函数
# ==============================================================================

def process_video_logic(
    video_path: str,
    target_lang: Optional[str],
    do_vad: bool,
    do_uvr: bool,
    do_hard_burn: bool,
    font_name: Optional[str],
    task_id: str,
    log_callback=None
) -> dict:
    """
    处理视频的主入口函数。
    包含：提取音频 -> (UVR) -> (VAD+ASR) -> (翻译) -> 生成文件 -> (烧录)
    """
    
    # 定义日志记录辅助函数
    def log(msg):
        if log_callback:
            log_callback(msg)
        print(f"[{task_id}] {msg}")

    # 创建工作目录
    base_dir = os.path.join(os.path.dirname(video_path), "workspace", task_id)
    os.makedirs(base_dir, exist_ok=True)
    
    # 定义中间文件路径
    audio_path = os.path.join(base_dir, "audio_16k.wav")
    srt_path = os.path.join(base_dir, "result.srt")
    vtt_path = os.path.join(base_dir, "result.vtt")
    soft_mkv = os.path.join(base_dir, "with_subs_soft.mkv")
    burned_mp4 = os.path.join(base_dir, "with_subs_burned.mp4") if do_hard_burn else None

    # --- 步骤 1: 提取音频 ---
    log("Step 1/6: 正在提取音频...")
    try:
        extract_audio(video_path, audio_path)
    except Exception as e:
        log(f"提取音频失败: {e}")
        raise

    # --- 步骤 2: 人声分离 (UVR) ---
    processing_audio = audio_path
    if do_uvr:
        log("Step 2/6: 正在运行 UVR 进行人声分离...")
        uvr_dir = os.path.join(base_dir, "uvr")
        os.makedirs(uvr_dir, exist_ok=True)
        try:
            vocal_path = run_uvr(audio_path, uvr_dir)
            if vocal_path != audio_path:
                processing_audio = vocal_path
                log(f"UVR 完成，使用分离后的人声轨道: {os.path.basename(vocal_path)}")
            else:
                log("UVR 未生成新文件或被跳过，使用原始音频。")
        except Exception as e:
            log(f"UVR 运行出错: {e}，将使用原始音频继续。")
    else:
        log("Step 2/6: 跳过 UVR 步骤。")

    # --- 步骤 3: 语音识别 (ASR) ---
    log("Step 3/6: 正在运行语音识别...")
    
    segs = []
    
    # 获取转录提供商配置
    provider = get_config_value("transcription_provider", "local")
    
    if provider == "openai":
        log("使用 OpenAI API 进行转录...")
        try:
            segs = transcribe_with_openai(processing_audio)
            log(f"OpenAI 识别完成，共生成 {len(segs)} 条字幕。")
        except Exception as e:
            log(f"OpenAI API 转录失败: {e}")
            raise
    else:
        # 默认使用本地模型
        log("使用本地 Faster-Whisper 模型进行转录...")
        model = get_whisper_model()
        if model is None:
            raise RuntimeError("无法加载 Whisper 模型，请检查依赖安装。")

        # 配置 VAD 过滤器
        vad_filter = do_vad
        
        log(f"开始转录... (VAD增强: {'开启' if vad_filter else '关闭'})")
        
        # 调用模型进行转录
        # beam_size=5 提升准确率
        # language=None 让模型自动检测语言
        segments_gen, info = model.transcribe(
            processing_audio, 
            beam_size=5, 
            language=None, 
            vad_filter=vad_filter,
            vad_parameters=dict(min_silence_duration_ms=500) if vad_filter else None
        )
        
        # 收集转录结果
        for seg in segments_gen:
            segs.append(Segment(start=seg.start, end=seg.end, text=seg.text.strip(), speaker=None))
            
        log(f"本地识别完成，共生成 {len(segs)} 条字幕。")
    
    # --- 步骤 4: 翻译 ---
    if target_lang:
        log(f"Step 4/6: 正在翻译为 {target_lang}...")
        
        # 检查是否配置了 API KEY
        if not get_config_value("deepl_api_key"):
            log("警告：未检测到 DEEPL_API_KEY，翻译功能将跳过。请在系统设置中配置。")
        else:
            try:
                texts = [s.text for s in segs]
                texts_tr = translate_text_list(texts, target_lang=target_lang)
                # 将翻译结果回填
                for s, t in zip(segs, texts_tr):
                    s.text = t
                log("翻译完成。")
            except Exception as e:
                log(f"翻译过程出错: {e}，将保留原文。")
    else:
        log("Step 4/6: 跳过翻译步骤。")
        
    # --- 步骤 5: 生成字幕文件 ---
    log("Step 5/6: 生成 SRT 和 VTT 文件...")
    write_srt(segs, srt_path)
    write_vtt(segs, vtt_path)
    
    # --- 步骤 6: 视频封装/烧录 ---
    log("Step 6/6: 正在封装软字幕视频...")
    try:
        mux_soft_subtitle(video_path, srt_path, soft_mkv)
    except Exception as e:
        log(f"封装软字幕失败: {e}")
    
    if do_hard_burn:
        log("正在烧录硬字幕（这可能需要一些时间）...")
        try:
            burn_hard_subtitle(video_path, srt_path, burned_mp4, font=font_name)
        except Exception as e:
            log(f"烧录硬字幕失败: {e}")
        
    log("所有任务已完成！")
    
    return {
        "srt": srt_path,
        "vtt": vtt_path,
        "soft_video": soft_mkv if os.path.exists(soft_mkv) else None,
        "hard_video": burned_mp4 if burned_mp4 and os.path.exists(burned_mp4) else None,
        "audio": audio_path if os.path.exists(audio_path) else None
    }
