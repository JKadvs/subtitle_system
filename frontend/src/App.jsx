import { useState, useEffect, useRef } from 'react'
import axios from 'axios'
import { 
  Upload, 
  FileVideo, 
  Settings, 
  Play, 
  CheckCircle, 
  AlertCircle, 
  Download, 
  Terminal, 
  Loader2,
  Cpu,
  Mic,
  Languages,
  Type,
  FileAudio
} from 'lucide-react'
import clsx from "clsx"
import { twMerge } from "tailwind-merge"

// Utility for merging tailwind classes
function cn(...inputs) {
  return twMerge(clsx(inputs))
}

function App() {
  // --- State ---
  const [serverStatus, setServerStatus] = useState('loading') // 'loading' | 'ok' | 'error'
  const [config, setConfig] = useState({ languages: {}, fonts: {} })
  
  // Settings Modal State
  const [showSettings, setShowSettings] = useState(false)
  const [showWelcome, setShowWelcome] = useState(false)
  const [settings, setSettings] = useState({
    transcription_provider: 'local',
    whisper_model: 'small',
    model_dir: '',
    openai_api_key: '',
    openai_base_url: 'https://api.openai.com/v1',
    deepl_api_key: ''
  })
  
  const [file, setFile] = useState(null)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [uploadedFilename, setUploadedFilename] = useState(null)
  
  const [options, setOptions] = useState({
    target_lang: "",
    enable_vad: true,
    enable_uvr: true,
    enable_burn: false,
    font_name: "Microsoft YaHei"
  })
  
  const [taskId, setTaskId] = useState(null)
  const [taskStatus, setTaskStatus] = useState('idle') // 'idle' | 'processing' | 'completed' | 'failed'
  const [logs, setLogs] = useState([])
  const [result, setResult] = useState(null)
  const [errorMsg, setErrorMsg] = useState(null)

  const logsEndRef = useRef(null)

  // --- Effects ---

  // Initial Check & Config Load
  useEffect(() => {
    checkServer()
    fetchConfig()
  }, [])

  // Auto-scroll logs
  useEffect(() => {
    logsEndRef.current?.scrollIntoView({ behavior: "smooth" })
  }, [logs])

  // Polling for task status
  useEffect(() => {
    let interval
    if (taskId && (taskStatus === 'processing' || taskStatus === 'pending')) {
      interval = setInterval(async () => {
        try {
          const res = await axios.get(`/api/tasks/${taskId}`)
          const data = res.data
          setTaskStatus(data.status)
          setLogs(data.logs || [])
          
          if (data.status === 'completed') {
            setResult(data.result)
            clearInterval(interval)
          } else if (data.status === 'failed') {
            setErrorMsg(data.error || "任务执行失败")
            clearInterval(interval)
          }
        } catch (err) {
          console.error("Polling error", err)
        }
      }, 1000)
    }
    return () => clearInterval(interval)
  }, [taskId, taskStatus])

  // --- Actions ---

  const checkServer = async () => {
    try {
      await axios.get('/api/health')
      setServerStatus('ok')
    } catch (e) {
      setServerStatus('error')
    }
  }

  const fetchConfig = async () => {
    try {
      const res = await axios.get('/api/config')
      setConfig(res.data)
      
      // Load user settings
      const settingsRes = await axios.get('/api/settings')
      setSettings(settingsRes.data)

      // First run check
      const data = settingsRes.data
      if (!data.model_dir && !data.openai_api_key && !data.deepl_api_key) {
        setShowWelcome(true)
        setShowSettings(true)
      }
    } catch (e) {
      console.error("Failed to load config", e)
    }
  }

  const saveSettings = async () => {
    try {
      await axios.post('/api/settings', settings)
      setShowSettings(false)
      setShowWelcome(false)
      alert("设置已保存！")
    } catch (e) {
      alert("保存设置失败: " + e.message)
    }
  }

  const selectFolder = async () => {
    try {
      const res = await axios.get('/api/select-folder')
      if (res.data.path) {
        setSettings({...settings, model_dir: res.data.path})
      }
    } catch (e) {
      alert("无法打开文件夹选择器: " + e.message)
    }
  }

  const selectFile = async () => {
    try {
      const res = await axios.get('/api/select-file')
      if (res.data.path) {
        setSettings({...settings, ffmpeg_path: res.data.path})
      }
    } catch (e) {
      alert("无法打开文件选择器: " + e.message)
    }
  }

  const handleFileChange = (e) => {
    if (e.target.files && e.target.files[0]) {
      setFile(e.target.files[0])
      setUploadedFilename(null)
      setTaskStatus('idle')
      setLogs([])
      setResult(null)
      setErrorMsg(null)
    }
  }

  const handleUpload = async () => {
    if (!file) return
    
    const formData = new FormData()
    formData.append('file', file)
    
    try {
      setUploadProgress(10) // Start
      const res = await axios.post('/api/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (progressEvent) => {
          const percentCompleted = Math.round((progressEvent.loaded * 100) / progressEvent.total)
          setUploadProgress(percentCompleted)
        }
      })
      setUploadedFilename(res.data.filename)
      setUploadProgress(100)
    } catch (err) {
      setErrorMsg("文件上传失败: " + (err.response?.data?.detail || err.message))
      setUploadProgress(0)
    }
  }

  const startProcess = async () => {
    if (!uploadedFilename) return

    try {
      setTaskStatus('pending')
      setLogs(["正在提交任务..."])
      setResult(null)
      setErrorMsg(null)

      const payload = {
        video_filename: uploadedFilename,
        target_lang: options.target_lang || null,
        enable_vad: options.enable_vad,
        enable_uvr: options.enable_uvr,
        enable_burn: options.enable_burn,
        font_name: options.font_name
      }

      const res = await axios.post('/api/process', payload)
      setTaskId(res.data.task_id)
      setTaskStatus('processing')
    } catch (err) {
      setTaskStatus('failed')
      setErrorMsg("任务提交失败: " + (err.response?.data?.detail || err.message))
    }
  }

  const downloadFile = (path) => {
    // 处理相对路径
    let url = path
    if (!path.startsWith('http')) {
       // 如果是相对路径 (例如 "workspace/..."), 加上 /api/download?path=
       // 或者直接用静态资源路径 /files/...
       // 这里为了兼容性，使用 download 接口
       url = `/api/download?path=${encodeURIComponent(path)}`
    }
    
    // 创建一个隐藏的 a 标签进行下载
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', '') // 尝试触发下载
    document.body.appendChild(link)
    
    // 监听加载错误 (对于直接链接可能无效，但对于 fetch 可以)
    // 更好的方式是先 HEAD 请求检查是否存在，但这会增加延迟
    // 这里简单处理：直接点击
    link.click()
    document.body.removeChild(link)
  }

  // --- Render Helpers ---

  const StatusBadge = ({ status }) => {
    const styles = {
      loading: "bg-yellow-100 text-yellow-800",
      ok: "bg-green-100 text-green-800",
      error: "bg-red-100 text-red-800"
    }
    const labels = {
      loading: "连接中...",
      ok: "服务正常",
      error: "服务离线"
    }
    return (
      <span className={cn("px-2.5 py-0.5 rounded-full text-xs font-medium", styles[status])}>
        {labels[status]}
      </span>
    )
  }

  return (
    <div className="min-h-screen bg-gray-50 text-gray-900 font-sans">
      {/* Header */}
      <header className="bg-white border-b border-gray-200 sticky top-0 z-10">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="bg-blue-600 p-1.5 rounded-lg">
              <FileVideo className="w-6 h-6 text-white" />
            </div>
            <h1 className="text-xl font-bold text-gray-900">本地视频字幕生成系统</h1>
          </div>
          <div className="flex items-center gap-4">
            <button 
              onClick={() => setShowSettings(true)}
              className="p-2 text-gray-500 hover:text-blue-600 hover:bg-gray-100 rounded-lg transition-colors"
              title="系统设置"
            >
              <Settings className="w-6 h-6" />
            </button>
            <StatusBadge status={serverStatus} />
          </div>
        </div>
      </header>

      {/* Settings Modal */}
      {showSettings && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4">
          <div className="bg-white rounded-xl shadow-xl w-full max-w-lg overflow-hidden animate-in zoom-in-95 duration-200">
            <div className="px-6 py-4 border-b border-gray-200 flex items-center justify-between bg-gray-50">
                <h3 className="text-lg font-bold text-gray-800 flex items-center gap-2">
                  <Settings className="w-5 h-5" />
                  系统设置
                </h3>
                <button 
                  onClick={() => setShowSettings(false)}
                  className="text-gray-400 hover:text-gray-600 text-2xl leading-none"
                >
                  &times;
                </button>
              </div>
              
              {showWelcome && (
                <div className="bg-blue-50 px-6 py-3 border-b border-blue-100 flex items-start gap-3">
                  <div className="text-blue-600 mt-0.5">ℹ️</div>
                  <div>
                    <p className="text-sm font-medium text-blue-800">欢迎使用！</p>
                    <p className="text-xs text-blue-600 mt-1">
                      首次使用请先配置 **模型存储路径**，以便存放 Whisper 和 UVR 模型文件。
                      如果您有 OpenAI API Key，也可以直接使用云端识别，无需下载模型。
                    </p>
                  </div>
                </div>
              )}

              <div className="p-6 space-y-6 max-h-[70vh] overflow-y-auto">
              {/* Transcription Provider */}
              <div className="space-y-2">
                <label className="block text-sm font-medium text-gray-700">
                  语音识别引擎
                </label>
                <div className="flex items-center gap-4">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="radio"
                      name="provider"
                      value="local"
                      checked={settings.transcription_provider === 'local'}
                      onChange={() => setSettings({...settings, transcription_provider: 'local'})}
                      className="w-4 h-4 text-blue-600 focus:ring-blue-500 border-gray-300"
                    />
                    <span className="text-gray-900">本地 Whisper 模型 (免费/需下载)</span>
                  </label>
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="radio"
                      name="provider"
                      value="openai"
                      checked={settings.transcription_provider === 'openai'}
                      onChange={() => setSettings({...settings, transcription_provider: 'openai'})}
                      className="w-4 h-4 text-blue-600 focus:ring-blue-500 border-gray-300"
                    />
                    <span className="text-gray-900">OpenAI API (无需下载/付费)</span>
                  </label>
                </div>
              </div>

              {/* Local Whisper Settings */}
              {settings.transcription_provider === 'local' && (
                <div className="space-y-2 pl-4 border-l-2 border-gray-200">
                  <label className="block text-sm font-medium text-gray-700">
                    Whisper 模型大小 (本地)
                  </label>
                  <select
                    value={settings.whisper_model}
                    onChange={e => setSettings({...settings, whisper_model: e.target.value})}
                    className="w-full rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 p-2.5 border"
                  >
                    <option value="tiny">Tiny (最快/精度低)</option>
                    <option value="base">Base (快/精度一般)</option>
                    <option value="small">Small (推荐/平衡)</option>
                    <option value="medium">Medium (较慢/精度高)</option>
                    <option value="large-v3">Large-v3 (最慢/精度最高)</option>
                  </select>
                  <p className="text-xs text-gray-500">
                    首次切换模型需要下载文件。
                  </p>
                </div>
              )}

              {/* Model Download Path */}
              <div className="space-y-2">
                <label className="block text-sm font-medium text-gray-700">
                  模型存储路径 (可选)
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={settings.model_dir || ''}
                    onChange={e => setSettings({...settings, model_dir: e.target.value})}
                    placeholder="留空则使用默认路径 (例如 D:\Models)"
                    className="flex-1 rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 p-2.5 border"
                  />
                  <button
                    onClick={selectFolder}
                    className="px-3 py-2 bg-gray-100 text-gray-700 rounded-lg border border-gray-300 hover:bg-gray-200 transition-colors whitespace-nowrap"
                  >
                    选择文件夹
                  </button>
                </div>
                <p className="text-xs text-gray-500">
                  设置后，Whisper 和 UVR 模型将下载到此目录。如果空间不足，建议设置到大容量磁盘。
                </p>
              </div>

              {/* FFmpeg Path */}
              <div className="space-y-2">
                <label className="block text-sm font-medium text-gray-700">
                  FFmpeg 路径 (可选)
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={settings.ffmpeg_path || ''}
                    onChange={e => setSettings({...settings, ffmpeg_path: e.target.value})}
                    placeholder="留空则尝试自动查找 (建议直接安装到 PATH)"
                    className="flex-1 rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 p-2.5 border"
                  />
                  <button
                    onClick={selectFile}
                    className="px-3 py-2 bg-gray-100 text-gray-700 rounded-lg border border-gray-300 hover:bg-gray-200 transition-colors whitespace-nowrap"
                  >
                    选择文件
                  </button>
                </div>
                <p className="text-xs text-gray-500">
                  如果系统提示找不到 FFmpeg，请手动指定 ffmpeg.exe 的位置。
                </p>
              </div>

              {/* OpenAI API Settings */}
              {settings.transcription_provider === 'openai' && (
                <div className="space-y-4 pl-4 border-l-2 border-blue-200 bg-blue-50 p-4 rounded-r-lg">
                  <div className="space-y-2">
                    <label className="block text-sm font-medium text-gray-700">
                      OpenAI API Key
                    </label>
                    <input
                      type="password"
                      value={settings.openai_api_key || ''}
                      onChange={e => setSettings({...settings, openai_api_key: e.target.value})}
                      placeholder="sk-..."
                      className="w-full rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 p-2.5 border"
                    />
                  </div>
                  <div className="space-y-2">
                    <label className="block text-sm font-medium text-gray-700">
                      API Base URL (可选)
                    </label>
                    <input
                      type="text"
                      value={settings.openai_base_url || 'https://api.openai.com/v1'}
                      onChange={e => setSettings({...settings, openai_base_url: e.target.value})}
                      placeholder="https://api.openai.com/v1"
                      className="w-full rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 p-2.5 border"
                    />
                    <p className="text-xs text-gray-500">
                      如果使用中转服务，请修改此地址。
                    </p>
                  </div>
                </div>
              )}

              {/* DeepL API Key */}
              <div className="space-y-2">
                <label className="block text-sm font-medium text-gray-700">
                  DeepL API Key (翻译用)
                </label>
                <input
                  type="password"
                  value={settings.deepl_api_key}
                  onChange={e => setSettings({...settings, deepl_api_key: e.target.value})}
                  placeholder="例如: xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx:fx"
                  className="w-full rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 p-2.5 border"
                />
                <p className="text-xs text-gray-500">
                  如果为空，翻译功能将不可用。请从 DeepL 官网获取 Free API Key。
                </p>
              </div>
            </div>

            <div className="px-6 py-4 border-t border-gray-200 bg-gray-50 flex justify-end gap-3">
              <button
                onClick={() => setShowSettings(false)}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg transition-colors"
              >
                取消
              </button>
              <button
                onClick={saveSettings}
                className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 shadow-sm transition-colors font-medium"
              >
                保存设置
              </button>
            </div>
          </div>
        </div>
      )}

      <main className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
        
        {/* Step 1: Upload */}
        <section className="bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden">
          <div className="px-6 py-4 border-b border-gray-200 bg-gray-50 flex items-center gap-2">
            <span className="bg-blue-100 text-blue-700 w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold">1</span>
            <h2 className="text-lg font-semibold text-gray-800">上传视频</h2>
          </div>
          <div className="p-6">
            <div className="flex items-center gap-4">
              <label className="flex-1 cursor-pointer group">
                <div className="flex items-center justify-center w-full h-32 px-4 transition bg-white border-2 border-gray-300 border-dashed rounded-lg hover:border-blue-500 hover:bg-blue-50">
                  <div className="flex flex-col items-center space-y-2">
                    <Upload className="w-8 h-8 text-gray-400 group-hover:text-blue-500" />
                    <span className="font-medium text-gray-600 group-hover:text-blue-600">
                      {file ? file.name : "点击选择或拖拽视频文件"}
                    </span>
                    <span className="text-xs text-gray-400">支持 MP4, MOV, MKV 等格式</span>
                  </div>
                  <input type="file" className="hidden" accept="video/*" onChange={handleFileChange} />
                </div>
              </label>
            </div>

            {file && !uploadedFilename && (
              <div className="mt-4">
                <button
                  onClick={handleUpload}
                  disabled={uploadProgress > 0 && uploadProgress < 100}
                  className="w-full sm:w-auto px-6 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors font-medium flex items-center justify-center gap-2"
                >
                  {uploadProgress > 0 && uploadProgress < 100 ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      上传中 {uploadProgress}%
                    </>
                  ) : (
                    <>
                      <Upload className="w-4 h-4" />
                      开始上传
                    </>
                  )}
                </button>
              </div>
            )}
            
            {uploadedFilename && (
              <div className="mt-4 flex items-center gap-2 text-green-600 bg-green-50 p-3 rounded-lg border border-green-100">
                <CheckCircle className="w-5 h-5" />
                <span className="font-medium">上传成功，可以开始配置任务。</span>
              </div>
            )}
          </div>
        </section>

        {/* Step 2: Configuration */}
        <section className={cn("bg-white rounded-xl shadow-sm border border-gray-200 transition-opacity duration-300", !uploadedFilename && "opacity-50 pointer-events-none")}>
          <div className="px-6 py-4 border-b border-gray-200 bg-gray-50 flex items-center gap-2">
            <span className="bg-blue-100 text-blue-700 w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold">2</span>
            <h2 className="text-lg font-semibold text-gray-800">任务配置</h2>
          </div>
          <div className="p-6 grid grid-cols-1 md:grid-cols-2 gap-6">
            
            {/* Left Column: Basic Toggles */}
            <div className="space-y-4">
              <div className="flex items-start gap-3">
                <div className="mt-1"><Mic className="w-5 h-5 text-gray-500" /></div>
                <div className="flex-1">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input 
                      type="checkbox" 
                      className="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
                      checked={options.enable_vad}
                      onChange={e => setOptions({...options, enable_vad: e.target.checked})}
                    />
                    <span className="font-medium text-gray-700">启用 VAD (语音检测)</span>
                  </label>
                  <p className="text-xs text-gray-500 mt-1 ml-6">
                    推荐开启。自动过滤静音片段，减少幻觉字幕。
                  </p>
                </div>
              </div>

              <div className="flex items-start gap-3">
                <div className="mt-1"><Cpu className="w-5 h-5 text-gray-500" /></div>
                <div className="flex-1">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input 
                      type="checkbox" 
                      className="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
                      checked={options.enable_uvr}
                      onChange={e => setOptions({...options, enable_uvr: e.target.checked})}
                    />
                    <span className="font-medium text-gray-700">启用 UVR (人声分离)</span>
                  </label>
                  <p className="text-xs text-gray-500 mt-1 ml-6">
                    推荐开启。自动去除背景音乐，大幅提升识别准确率，但会增加处理时间。
                  </p>
                </div>
              </div>
            </div>

            {/* Right Column: Advanced Options */}
            <div className="space-y-4">
              <div className="flex items-start gap-3">
                <div className="mt-1"><Languages className="w-5 h-5 text-gray-500" /></div>
                <div className="flex-1">
                  <label className="block font-medium text-gray-700 mb-1">翻译目标语言</label>
                  <select 
                    className="w-full rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 sm:text-sm p-2.5 border"
                    value={options.target_lang}
                    onChange={e => setOptions({...options, target_lang: e.target.value})}
                  >
                    <option value="">不翻译 (仅生成原文字幕)</option>
                    {Object.entries(config.languages).map(([label, code]) => (
                      <option key={code} value={code}>{label}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="flex items-start gap-3">
                <div className="mt-1"><Type className="w-5 h-5 text-gray-500" /></div>
                <div className="flex-1">
                  <label className="flex items-center gap-2 cursor-pointer mb-2">
                    <input 
                      type="checkbox" 
                      className="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
                      checked={options.enable_burn}
                      onChange={e => setOptions({...options, enable_burn: e.target.checked})}
                    />
                    <span className="font-medium text-gray-700">烧录硬字幕 (视频内嵌)</span>
                  </label>
                  
                  {options.enable_burn && (
                    <select 
                      className="w-full rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 sm:text-sm p-2.5 border mt-1"
                      value={options.font_name}
                      onChange={e => setOptions({...options, font_name: e.target.value})}
                    >
                      {Object.entries(config.fonts).map(([label, name]) => (
                        <option key={name} value={name}>{label}</option>
                      ))}
                    </select>
                  )}
                </div>
              </div>
            </div>
          </div>
          
          <div className="px-6 py-4 bg-gray-50 border-t border-gray-200 text-right">
            <button
              onClick={startProcess}
              disabled={taskStatus === 'processing' || taskStatus === 'pending'}
              className="px-8 py-2.5 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-all font-bold shadow-sm hover:shadow-md flex items-center gap-2 ml-auto"
            >
              {taskStatus === 'processing' ? (
                <>
                  <Loader2 className="w-5 h-5 animate-spin" />
                  处理中...
                </>
              ) : (
                <>
                  <Play className="w-5 h-5" />
                  开始生成字幕
                </>
              )}
            </button>
          </div>
        </section>

        {/* Step 3: Logs & Status */}
        {(taskStatus !== 'idle' || logs.length > 0) && (
          <section className="bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden">
            <div className="px-6 py-4 border-b border-gray-200 bg-gray-50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="bg-blue-100 text-blue-700 w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold">3</span>
                <h2 className="text-lg font-semibold text-gray-800">任务进度</h2>
              </div>
              <span className={cn("text-sm font-medium px-3 py-1 rounded-full", 
                taskStatus === 'processing' ? "bg-blue-100 text-blue-700" :
                taskStatus === 'completed' ? "bg-green-100 text-green-700" :
                taskStatus === 'failed' ? "bg-red-100 text-red-700" : "bg-gray-100 text-gray-600"
              )}>
                {taskStatus === 'processing' && "正在处理"}
                {taskStatus === 'completed' && "处理完成"}
                {taskStatus === 'failed' && "处理失败"}
                {taskStatus === 'pending' && "等待中"}
              </span>
            </div>
            
            <div className="p-0 bg-gray-900 text-gray-300 font-mono text-sm h-64 overflow-y-auto">
              {logs.length === 0 ? (
                <div className="p-4 text-gray-500 italic">暂无日志...</div>
              ) : (
                <div className="p-4 space-y-1">
                  {logs.map((log, i) => (
                    <div key={i} className="break-all border-l-2 border-transparent hover:border-blue-500 pl-2">
                      <span className="text-gray-500 mr-2">[{new Date().toLocaleTimeString()}]</span>
                      {log}
                    </div>
                  ))}
                  <div ref={logsEndRef} />
                </div>
              )}
            </div>
            
            {errorMsg && (
              <div className="p-4 bg-red-50 border-t border-red-100 text-red-700 flex items-center gap-2">
                <AlertCircle className="w-5 h-5" />
                <span>{errorMsg}</span>
              </div>
            )}
          </section>
        )}

        {/* Step 4: Results */}
        {result && (
          <section className="bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden animate-in fade-in slide-in-from-bottom-4 duration-500">
             <div className="px-6 py-4 border-b border-gray-200 bg-green-50 flex items-center gap-2">
              <CheckCircle className="w-6 h-6 text-green-600" />
              <h2 className="text-lg font-bold text-green-800">处理完成！点击下载结果</h2>
            </div>
            <div className="p-6 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <button onClick={() => downloadFile(result.srt)} className="flex items-center justify-center gap-2 p-4 rounded-lg border border-gray-200 hover:border-blue-500 hover:bg-blue-50 transition-all group">
                <div className="bg-gray-100 p-2 rounded group-hover:bg-blue-100">
                  <Download className="w-6 h-6 text-gray-600 group-hover:text-blue-600" />
                </div>
                <div className="text-left">
                  <div className="font-semibold text-gray-800">SRT 字幕</div>
                  <div className="text-xs text-gray-500">通用字幕格式</div>
                </div>
              </button>

              <button onClick={() => downloadFile(result.vtt)} className="flex items-center justify-center gap-2 p-4 rounded-lg border border-gray-200 hover:border-blue-500 hover:bg-blue-50 transition-all group">
                <div className="bg-gray-100 p-2 rounded group-hover:bg-blue-100">
                  <Download className="w-6 h-6 text-gray-600 group-hover:text-blue-600" />
                </div>
                <div className="text-left">
                  <div className="font-semibold text-gray-800">VTT 字幕</div>
                  <div className="text-xs text-gray-500">Web 字幕格式</div>
                </div>
              </button>

              {result.soft_video && (
                <button onClick={() => downloadFile(result.soft_video)} className="flex items-center justify-center gap-2 p-4 rounded-lg border border-gray-200 hover:border-blue-500 hover:bg-blue-50 transition-all group">
                  <div className="bg-gray-100 p-2 rounded group-hover:bg-blue-100">
                    <FileVideo className="w-6 h-6 text-gray-600 group-hover:text-blue-600" />
                  </div>
                  <div className="text-left">
                    <div className="font-semibold text-gray-800">软字幕视频</div>
                    <div className="text-xs text-gray-500">MKV (内嵌字幕流)</div>
                  </div>
                </button>
              )}

              {result.hard_video && (
                <button onClick={() => downloadFile(result.hard_video)} className="flex items-center justify-center gap-2 p-4 rounded-lg border border-gray-200 hover:border-blue-500 hover:bg-blue-50 transition-all group">
                  <div className="bg-gray-100 p-2 rounded group-hover:bg-blue-100">
                    <FileVideo className="w-6 h-6 text-gray-600 group-hover:text-blue-600" />
                  </div>
                  <div className="text-left">
                    <div className="font-semibold text-gray-800">硬字幕视频</div>
                    <div className="text-xs text-gray-500">MP4 (画面烧录)</div>
                  </div>
                </button>
              )}

              {result.audio && (
                <button onClick={() => downloadFile(result.audio)} className="flex items-center justify-center gap-2 p-4 rounded-lg border border-gray-200 hover:border-blue-500 hover:bg-blue-50 transition-all group">
                  <div className="bg-gray-100 p-2 rounded group-hover:bg-blue-100">
                    <FileAudio className="w-6 h-6 text-gray-600 group-hover:text-blue-600" />
                  </div>
                  <div className="text-left">
                    <div className="font-semibold text-gray-800">提取音频</div>
                    <div className="text-xs text-gray-500">WAV (16kHz)</div>
                  </div>
                </button>
              )}
            </div>
          </section>
        )}

      </main>
    </div>
  )
}

export default App
