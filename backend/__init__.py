import os
import sys
import subprocess
import time
import webbrowser
import threading

# 强制设置控制台输出编码为 utf-8，解决 Windows 下中文乱码问题
if sys.platform.startswith('win'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        import codecs
        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
        sys.stderr = codecs.getwriter("utf-8")(sys.stderr.detach())

def run_backend(project_root: str):
    """
    启动 FastAPI 后端服务。
    使用 subprocess 调用 uvicorn。
    """
    print("[System] 正在启动后端服务 (Backend)...")
    
    # 构造启动命令
    # 使用 sys.executable 确保使用当前 Python 环境
    # cwd 设置为项目根目录，确保模块导入路径正确 (backend.main:app)
    cmd = [
        sys.executable, "-m", "uvicorn", 
        "backend.main:app", 
        "--reload", 
        "--host", "127.0.0.1", 
        "--port", "8001"
    ]
    
    # 传递环境变量，强制子进程也使用 utf-8
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    
    # 关键修复：将项目根目录加入 PYTHONPATH
    # 确保 uvicorn 子进程(特别是 Windows 下 spawn 模式)能找到 backend 包
    current_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{project_root}{os.pathsep}{current_pythonpath}"
    
    try:
        # 使用 Popen 启动进程，不阻塞主线程
        return subprocess.Popen(
            cmd, 
            cwd=project_root,
            env=env,
            stdout=sys.stdout,
            stderr=sys.stderr,
            shell=True # Windows 下可能需要 shell=True
        )
    except Exception as e:
        print(f"[Backend Error] 启动失败: {e}")
        return None

def run_frontend(project_root: str):
    """
    启动 React 前端开发服务器。
    使用 subprocess 调用 npm run dev。
    """
    print("[System] 正在启动前端服务 (Frontend)...")
    
    frontend_dir = os.path.join(project_root, "frontend")
    if not os.path.exists(frontend_dir):
        print(f"[Frontend Error] 找不到前端目录: {frontend_dir}")
        return None
        
    # 检查 node_modules 是否存在，不存在则提示安装
    if not os.path.exists(os.path.join(frontend_dir, "node_modules")):
        print("[System] 检测到前端依赖未安装，正在自动执行 'npm install'...")
        try:
            subprocess.run(["npm", "install"], cwd=frontend_dir, shell=True, check=True)
        except subprocess.CalledProcessError:
            print("[Frontend Error] 依赖安装失败，请手动检查 npm 环境。")
            return None

    # 构造启动命令
    # Windows 下 npm 需要通过 shell 执行
    cmd = ["npm", "run", "dev"]
    
    try:
        return subprocess.Popen(
            cmd, 
            cwd=frontend_dir,
            stdout=sys.stdout,
            stderr=sys.stderr,
            shell=True
        )
    except Exception as e:
        print(f"[Frontend Error] 启动失败: {e}")
        return None

def open_browser(url: str, delay: int = 3):
    """延迟打开浏览器"""
    def _open():
        time.sleep(delay)
        print(f"[System] 正在打开浏览器: {url}")
        webbrowser.open(url)
    
    threading.Thread(target=_open, daemon=True).start()

def main():
    """
    主启动逻辑。
    同时启动前后端，并监听进程状态。
    """
    print("================================================================")
    print("      本地视频字幕生成系统 - 一键启动脚本")
    print("================================================================")
    
    # 1. 确定项目根目录
    # __file__ 是 backend/__init__.py 的路径
    # dirname(__file__) 是 backend 目录
    # dirname(dirname(__file__)) 是项目根目录 (subtitle_system)
    current_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(current_dir)
    
    print(f"[System] 项目根目录: {project_root}")
    
    # 2. 启动服务
    backend_process = run_backend(project_root)
    frontend_process = run_frontend(project_root)
    
    if not backend_process or not frontend_process:
        print("[System] 服务启动失败，请检查错误日志。")
        # 尝试清理已启动的进程
        if backend_process: backend_process.terminate()
        if frontend_process: frontend_process.terminate()
        return

    print("[System] 服务已启动！按 Ctrl+C 停止所有服务。")
    print("----------------------------------------------------------------")
    print("后端 API: http://127.0.0.1:8000/docs")
    print("前端页面: http://localhost:5173")
    print("----------------------------------------------------------------")
    
    # 3. 自动打开浏览器
    open_browser("http://localhost:5173")
    
    # 4. 保持主进程运行，直到用户中断
    try:
        while True:
            time.sleep(1)
            # 检查子进程是否意外退出
            if backend_process.poll() is not None:
                print("[System] 后端服务已停止。")
                break
            # 前端 npm 进程在 Windows shell=True 下可能不太好检测，通常不用太严格
            # if frontend_process.poll() is not None: ...
            
    except KeyboardInterrupt:
        print("\n[System] 接收到停止信号，正在关闭服务...")
    finally:
        # 清理子进程
        # 注意：Windows 下 terminate 可能无法完全杀掉 shell=True 启动的子进程树
        try:
            print("[System] 正在终止后端进程...")
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(backend_process.pid)], 
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
            print("[System] 正在终止前端进程...")
            # frontend_process 是 npm，可能需要 taskkill
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(frontend_process.pid)], 
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            print(f"[System] 清理进程时出错: {e}")
            
        print("[System] 已退出。")

if __name__ == "__main__":
    main()
