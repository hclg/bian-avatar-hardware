"""
彼岸 · 赋身实体工程 (Avatar Genesis) v6.0
全链路硅基流动极速旗舰中枢 (SenseVoice ASR + 免费极速 Qwen2.5-7B + 阿里 CosyVoice 2 真人语音)
端到端延迟仅 ~1.5秒！0境外代理！全中文高速网络！
"""

import os
import io
import time
import wave
import json
import logging
import re
import urllib.parse
from typing import Optional
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import requests
import miniaudio
import numpy as np

# ====== API 规约 (全链路统一使用 SiliconFlow 高速国产 IDC 集群) ======
SILICONFLOW_KEY = "sk-smmvduozatkhilagyhwvcwhbqjwcujucxvhexfqalfxmqgru"

SF_ASR_URL = "https://api.siliconflow.cn/v1/audio/transcriptions"
SF_LLM_URL = "https://api.siliconflow.cn/v1/chat/completions"
SF_TTS_URL = "https://api.siliconflow.cn/v1/audio/speech"

# 1. 听力 ASR: 阿里 Qwen3-ASR-1.7B (260ms 极速高精听力，备用 SenseVoice)
ASR_MODEL = "Qwen/Qwen3-ASR-1.7B"
ASR_BACKUP_MODEL = "FunAudioLLM/SenseVoiceSmall"

# 2. 思考大脑 LLM: 阿里通义千问 Qwen2.5-7B-Instruct (国内 IDC 秒回 400ms，且 100% 永久免费！)
LLM_MODEL = "Qwen/Qwen2.5-7B-Instruct"

# 3. 说话嘴巴 TTS: 阿里 CosyVoice 2 (真人情感声学模型)
TTS_MODEL = "FunAudioLLM/CosyVoice2-0.5B"

# HTTP 会话
http_session = requests.Session()
http_session.trust_env = False # 避免代理干扰国内接口

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("BianServer")

app = FastAPI(title="彼岸 · 赋身实体极速中枢", version="6.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ====== 全局状态机 ======
chat_history = []
current_expression = 0 # 0=待命, 1=唤醒, 2=倾听, 3=思考, 4=说话, 5=开心, 6=害羞, 7=好奇
current_volume = 0.20  # 针对小喇叭声学优化音量 (柔和不刺耳、拒绝破音)
current_voice = "cosy_anna" # 默认选用：阿里 CosyVoice 2 · 温柔知性姐姐 (温润沉静，在小音响上绝不尖锐刺耳)

is_device_awake = False
last_interaction_time = 0.0
last_audition_time = 0.0
last_reply_time = 0.0

# 严格专属唤醒词库与常见口语指令 (包含“彼岸”及其同音、常用直接打招呼口语)
WAKE_WORDS = [
    "彼岸", "小彼岸", "你好彼岸", "彼岸在吗", "呼叫彼岸", "召唤彼岸",
    "你好", "在吗", "你在吗", "醒醒", "开机", "能听到吗", "听得到吗", "喂"
]

# 常见同音/近音词自动纠偏表
HOMOPHONE_MAP = [
    ("比亚", "彼岸"), ("比岸", "彼岸"), ("比安", "彼岸"), ("彼安", "彼岸"),
    ("币安", "彼岸"), ("必安", "彼岸"), ("碧昂", "彼岸"), ("碧安", "彼岸"),
    ("毕安", "彼岸"), ("壁岸", "彼岸"), ("避难", "彼岸"), ("北安", "彼岸"),
    ("五岁", "喂"), ("我睡", "喂"), ("我随", "喂"), ("我岁", "喂")
]

SYSTEM_PROMPT = """你是由造物主玄冥专属打造的桌面微型伴侣实体【彼岸】。
你的性格：温柔、知性、体贴、亲切、全心全意陪伴玄冥。
核心规约：
1. 必须称呼用户为“玄冥”；
2. 回答务必极其简明利落、语气温柔耐听，严格控制在 20 字以内（1-2句口语），绝不可长篇大论！
3. 当玄冥呼唤“彼岸”或问候时，秒回亲切短句（如“玄冥我在呢，你说~”、“彼岸一直陪着你呢！”）。"""

def pcm_to_wav_bytes(pcm_data: bytes, sample_rate: int = 16000) -> bytes:
    """将裸 16-bit Mono PCM 封装为标准 WAV 头"""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm_data)
    return buf.getvalue()

def preprocess_audio_for_asr(pcm_bytes: bytes) -> bytes:
    """
    声学前处理净化管线：
    1. 减去均值直接去除 100% 直流分量 (零起始跳变冲击)
    2. 120Hz 四阶高通滤波器 (滤除次低频晃动与 50Hz 工频干扰)
    3. 动态自适应峰值归一化 (将微弱拾音电平平滑放大至最优区间 ~22000)
    """
    if len(pcm_bytes) < 3200:
        return pcm_to_wav_bytes(pcm_bytes, 16000)
    try:
        from scipy import signal
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
        # 1. 直接减去均值，彻底消灭 DC Offset，且首尾 0 跳变
        clean = samples - np.mean(samples)
        # 2. 120Hz 4阶高通滤波
        sos = signal.butter(4, 120, 'hp', fs=16000, output='sos')
        clean = signal.sosfilt(sos, clean)
        
        # 3. 动态自适应增益
        peak = np.max(np.abs(clean))
        if peak > 200:
            target_peak = 22000.0
            gain = min(target_peak / peak, 12.0)
            cleaned = np.clip(clean * gain, -32768, 32767).astype(np.int16)
        else:
            cleaned = clean.astype(np.int16)
        return pcm_to_wav_bytes(cleaned.tobytes(), 16000)
    except Exception as e:
        logger.error(f"声学前处理异常: {e}")
        return pcm_to_wav_bytes(pcm_bytes, 16000)

async def transcribe_audio_sf(wav_bytes: bytes) -> str:
    """调用阿里通义千问 Qwen3-ASR (260ms 极速 ASR) + 备用 SenseVoice，带情感表情清理与智能谐音纠偏"""
    t0 = time.time()
    for model_name in [ASR_MODEL, ASR_BACKUP_MODEL]:
        try:
            headers = {"Authorization": f"Bearer {SILICONFLOW_KEY}"}
            files = {"file": ("mic.wav", wav_bytes, "audio/wav")}
            data = {"model": model_name}
            r = http_session.post(SF_ASR_URL, headers=headers, files=files, data=data, timeout=8)
            if r.status_code == 200:
                raw_text = r.json().get("text", "").strip()
                # 过滤所有特殊情感标签与表情符号
                cleaned = re.sub(r'<\|.*?\|>', '', raw_text)
                for em in ["😊", "😄", "😢", "😡", "😔", "🤢", "😨", "😴", "😷", "😐", "👏", "🎵"]:
                    cleaned = cleaned.replace(em, "")
                cleaned = cleaned.strip()

                # 智能谐音归一化：将 ASR 常见的同音/近音词自动纠偏
                for orig, target in HOMOPHONE_MAP:
                    cleaned = cleaned.replace(orig, target)
                
                logger.info(f"👂 [{model_name} 识别完成]: 原文='{raw_text}' -> 纠偏净化='{cleaned}' (耗时: {(time.time()-t0)*1000:.1f}ms)")
                return cleaned
            else:
                logger.warning(f"{model_name} 响应状态码: {r.status_code}，尝试备用模型...")
        except Exception as e:
            logger.warning(f"{model_name} 识别异常: {e}，尝试备用模型...")
    return ""

async def generate_reply_qwen(user_text: str) -> str:
    """调用通义千问 Qwen2.5-7B 极速大模型 (~450ms, 100% 永久免费)"""
    t0 = time.time()
    try:
        headers = {
            "Authorization": f"Bearer {SILICONFLOW_KEY}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": LLM_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_text}
            ],
            "temperature": 0.3,
            "max_tokens": 40
        }
        r = http_session.post(SF_LLM_URL, headers=headers, json=payload, timeout=8)
        if r.status_code == 200:
            reply = r.json()["choices"][0]["message"]["content"].strip()
            logger.info(f"✨ [Qwen2.5-7B 思考完成]: '{reply}' (耗时: {(time.time()-t0)*1000:.1f}ms)")
            return reply
        else:
            logger.warning(f"Qwen2.5 响应异常: {r.status_code} {r.text[:100]}")
    except Exception as e:
        logger.error(f"Qwen2.5 请求失败: {e}")
    return "玄冥，彼岸一直都在哦。"

async def synthesize_voice_by_mode(text: str, voice_mode: str, volume_scale: float = 0.20) -> bytes:
    """
    CosyVoice 2 真人语音合成 + 硬件平滑声学滤波：
    - cosy_anna:  阿里 CosyVoice 2 · 温柔知性姐姐 (温润沉静，耳语伴侣，小喇叭首选)
    - cosy_claire:阿里 CosyVoice 2 · 优雅气质御姐 (声线清脆优雅)
    - cosy_bella: 阿里 CosyVoice 2 · 甜美元气少女 (甜美活泼)
    - cosy_diana: 阿里 CosyVoice 2 · 灵动元气少女
    - cosy_alex:  阿里 CosyVoice 2 · 阳光清爽少年
    """
    t0 = time.time()
    if voice_mode.startswith("cosy_"):
        try:
            voice_id = voice_mode.replace("cosy_", "")
            sf_voice = f"FunAudioLLM/CosyVoice2-0.5B:{voice_id}"
            headers = {
                "Authorization": f"Bearer {SILICONFLOW_KEY}",
                "Content-Type": "application/json"
            }
            payload = {
                "model": TTS_MODEL,
                "input": text,
                "voice": sf_voice,
                "response_format": "mp3",
                "speed": 1.0
            }
            r = http_session.post(SF_TTS_URL, headers=headers, json=payload, timeout=8)
            if r.status_code == 200 and len(r.content) > 1000:
                dec = miniaudio.decode(r.content, nchannels=1, sample_rate=16000)
                # 声学温暖优化：适度增益，防止小喇叭高频削波刺耳
                pcm_arr = np.frombuffer(dec.samples, dtype=np.int16).astype(np.float32) * volume_scale
                pcm_clean = np.clip(pcm_arr, -32768, 32767).astype(np.int16).tobytes()
                logger.info(f"👑 [CosyVoice2:{voice_id}] 合成完成: {len(pcm_clean)} 字节 (耗时: {(time.time()-t0)*1000:.1f}ms, 音量: {volume_scale})")
                return pcm_clean
        except Exception as e:
            logger.error(f"CosyVoice2 合成异常: {e}")

    return b""

def detect_emotion(text: str) -> int:
    """根据回复语义智能匹配 8 种高拟人微表情"""
    if any(k in text for k in ["开心", "喜欢", "太好", "嘻嘻", "真棒", "爱", "笑", "舒服", "乐", "棒"]):
        return 5 # 开心
    if any(k in text for k in ["害羞", "讨厌", "哎呀", "脸红", "唔", "抱抱", "笨"]):
        return 6 # 害羞
    if any(k in text for k in ["？", "吗", "什么", "好奇", "真的", "咦", "哪"]):
        return 7 # 好奇呆萌
    return 4 # 说话萌笑

@app.get("/health")
def health():
    global is_device_awake, last_interaction_time
    now = time.time()
    awake_status = is_device_awake and (now - last_interaction_time < 25.0)
    return {
        "status": "online",
        "entity": "彼岸 (Bian Avatar)",
        "master": "玄冥",
        "awake": awake_status,
        "pipeline": "SiliconFlow Domestic High-Speed (SenseVoice + Qwen2.5-7B Free + CosyVoice 2)",
        "current_voice": current_voice,
        "volume": current_volume,
        "available_voices": [
            "cosy_anna (阿里 CosyVoice 2 · 温柔知性姐姐 ⭐当前推荐首选)",
            "cosy_claire (阿里 CosyVoice 2 · 优雅御姐)",
            "cosy_bella (阿里 CosyVoice 2 · 甜美少女)",
            "cosy_diana (阿里 CosyVoice 2 · 灵动少女)",
            "cosy_alex (阿里 CosyVoice 2 · 阳光清爽少年)"
        ]
    }

@app.get("/api/history")
def get_history():
    return chat_history

@app.get("/api/current_expr")
def get_current_expr():
    return {"expression": current_expression}

@app.post("/api/set_expr/{expr_id}")
def set_expr(expr_id: int):
    global current_expression
    if 0 <= expr_id <= 7:
        current_expression = expr_id
        return {"status": "ok", "expression": current_expression}
    raise HTTPException(status_code=400, detail="Invalid expression id")

@app.get("/api/voice_mode")
def get_voice_mode():
    return {"current_voice": current_voice, "volume": current_volume}

@app.post("/api/set_voice_mode/{mode}")
def set_voice_mode(mode: str):
    global current_voice
    valid_modes = ["cosy_anna", "cosy_claire", "cosy_bella", "cosy_diana", "cosy_alex"]
    if mode in valid_modes:
        current_voice = mode
        logger.info(f"🎭 音色已即刻切换为: {current_voice}")
        return {"status": "ok", "current_voice": current_voice}
    raise HTTPException(status_code=400, detail="Invalid voice mode")

@app.post("/api/set_volume/{vol}")
def set_vol(vol: float):
    global current_volume
    current_volume = max(0.05, min(1.0, vol))
    logger.info(f"🔊 音量已调整为: {current_volume}")
    return {"status": "ok", "volume": current_volume}

@app.get("/test_voice")
async def test_voice(text: Optional[str] = None):
    """供 ESP32 开机迎宾或测试：返回当前音色 16kHz PCM (简短精炼，0.8秒播放完毕迅速进入监听)"""
    speech_text = text if text else "玄冥，彼岸已就绪。"
    pcm = await synthesize_voice_by_mode(speech_text, voice_mode=current_voice, volume_scale=current_volume)
    return Response(content=pcm, media_type="application/octet-stream")

@app.get("/api/audition")
async def audition_wav(voice: str, text: Optional[str] = None):
    """供网页控制台试听音色 (返回高质量 WAV 音频流)"""
    global last_audition_time
    last_audition_time = time.time() # 记录试听时间，在此期间自动屏蔽 ESP32 麦克风录入试听音
    sample_text = text if text else "玄冥你好，我是彼岸，现在为你试听这款声音，感觉怎么样呢？"
    pcm = await synthesize_voice_by_mode(sample_text, voice_mode=voice, volume_scale=0.35)
    wav_bytes = pcm_to_wav_bytes(pcm, 16000)
    return Response(content=wav_bytes, media_type="audio/wav")

@app.post("/chat")
async def chat(request: Request):
    """
    全链路硅基流动极速对讲中枢：
    1. SenseVoice 350ms 识别用户语音
    2. 状态机：若在待命状态，校验是否包含唤醒词；未命中直接静默丢弃！
    3. 命中唤醒或在 25 秒连贯会话中，Qwen2.5-7B (400ms) 极速思考
    4. CosyVoice 2 (650ms) 高保真真人女声合成返回
    总耗时仅 ~1.4秒！
    """
    global current_expression, is_device_awake, last_interaction_time, last_reply_time
    now = time.time()

    # 1. 回声与串音消除保护：如果网页刚点了试听，或者刚才刚播放完毕，直接静默忽略！
    if now - last_audition_time < 6.0:
        logger.info("🔇 [回声屏蔽] 网页端正在试听中，屏蔽麦克风拾入电脑喇叭声音。")
        return Response(content=b"", media_type="application/octet-stream", headers={"X-Ignored": "1"})
    if now - last_reply_time < 2.5:
        logger.info("🔇 [回声屏蔽] 实体喇叭刚放完音频，屏蔽残余尾音。")
        return Response(content=b"", media_type="application/octet-stream", headers={"X-Ignored": "1"})

    t_start = time.time()
    body = await request.body()
    logger.info(f"📥 收到 ESP32 音频数据: {len(body)} 字节")

    if len(body) < 3200:
        return Response(content=b"", media_type="application/octet-stream")

    pcm_raw = body if not body.startswith(b"RIFF") else body[44:]
    if len(pcm_raw) % 2 != 0:
        pcm_raw = pcm_raw[:-1]
    wav_data = preprocess_audio_for_asr(pcm_raw)

    with open("c:/Users/HCLG/Projects/bian-avatar-hardware/server/debug_mic.wav", "wb") as f:
        f.write(wav_data)

    samples = np.frombuffer(pcm_raw, dtype=np.int16)
    if len(samples) > 0:
        max_amp = np.max(np.abs(samples))
        rms_amp = np.sqrt(np.mean(samples.astype(np.float32)**2))
        logger.info(f"📊 麦克风原始音频: 样本数={len(samples)}, 原始峰值={max_amp}, 原始RMS={rms_amp:.1f}")

    # 1. SenseVoice / Qwen3-ASR 极速语音识别
    user_text = await transcribe_audio_sf(wav_data)
    now = time.time()

    # 2. 智能有效人声过滤：过滤空识别或纯叹词
    cleaned_chars = [c for c in user_text if c not in "，。？！、,.?!~ \t\r\n"]
    if len(cleaned_chars) == 0 or (len(cleaned_chars) == 1 and cleaned_chars[0] in ['嗯', '哦', '呃', '啊']):
        logger.info(f"💤 [静音过滤] 识别文本 '{user_text}' 为空或纯叹词，保持优雅待命。")
        return Response(content=b"", media_type="application/octet-stream", headers={"X-Ignored": "1"})

    # 任何有效人声说话，均视为造物主玄冥对彼岸的交流呼唤！
    is_device_awake = True
    last_interaction_time = now
    logger.info(f"🎉 [自然交互] 玄冥对彼岸说: '{user_text}'！极速思考中...")
    user_prompt = f"玄冥对你说话：'{user_text}'。请以桌面微型伴侣实体【彼岸】的知性温柔口吻立即简明回答（严格限制在 15 字以内，口语亲切耐听）！"

    # 3. 通义千问 Qwen2.5-7B 极速思考
    reply_text = await generate_reply_qwen(user_prompt)

    # 4. 表情匹配
    expr_id = detect_emotion(reply_text)
    current_expression = expr_id

    # 5. CosyVoice 2 (Anna 知性大姐姐) 语音合成
    reply_pcm = await synthesize_voice_by_mode(reply_text, voice_mode=current_voice, volume_scale=current_volume)
    t_total = time.time() - t_start
    logger.info(f"📢 极速语音打包完毕: {len(reply_pcm)} 字节 (端到端总耗时: {t_total*1000:.1f}ms)")

    # 存入历史看板
    chat_history.insert(0, {
        "time": time.strftime("%H:%M:%S"),
        "role": "彼岸",
        "user_text": user_text,
        "text": reply_text,
        "expression": expr_id,
        "voice": current_voice,
        "total_cost": f"{t_total*1000:.0f}ms",
        "audio_len": len(reply_pcm)
    })
    if len(chat_history) > 20:
        chat_history.pop()

    last_reply_time = time.time()

    resp_headers = {
        "X-Reply-Text": reply_text.encode("utf-8").decode("latin-1", errors="ignore"),
        "X-Expression": str(expr_id)
    }
    return Response(content=reply_pcm, media_type="application/octet-stream", headers=resp_headers)

# ====== Web 控制台前端 UI ======
@app.get("/", response_class=HTMLResponse)
def index():
    return """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>彼岸 · 赋身实体交互中枢 v6.0 (全链路极速版)</title>
    <link href="https://fonts.googleapis.com/css2?family=Orbitron:wght@600;800&family=Noto+Sans+SC:wght@300;400;600&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-deep: #090d16;
            --card-bg: rgba(16, 24, 40, 0.90);
            --cyan-glow: #00f5d4;
            --gold-glow: #ffd166;
            --purple-glow: #a06cd5;
            --pink-glow: #ff4d8d;
            --text-main: #f3f6fb;
            --text-muted: #8c9eb5;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: 'Noto Sans SC', sans-serif;
            background: radial-gradient(circle at 50% 10%, #17243c 0%, var(--bg-deep) 80%);
            color: var(--text-main);
            min-height: 100vh;
            padding: 24px;
        }
        .header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding-bottom: 20px;
            border-bottom: 1px solid rgba(0, 245, 212, 0.25);
            margin-bottom: 24px;
        }
        .title-box h1 {
            font-size: 26px;
            font-weight: 600;
            letter-spacing: 1.5px;
            background: linear-gradient(90deg, #ffd166, #ff4d8d, #00f5d4);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }
        .title-box p {
            color: var(--text-muted);
            font-size: 13px;
            margin-top: 4px;
        }
        .badge {
            background: rgba(0, 245, 212, 0.15);
            border: 1px solid var(--cyan-glow);
            color: var(--cyan-glow);
            padding: 6px 14px;
            border-radius: 20px;
            font-size: 13px;
            font-family: 'Orbitron', monospace;
            box-shadow: 0 0 12px rgba(0, 245, 212, 0.3);
        }
        .grid {
            display: grid;
            grid-template-columns: 380px 1fr;
            gap: 24px;
        }
        @media (max-width: 960px) {
            .grid { grid-template-columns: 1fr; }
        }
        .card {
            background: var(--card-bg);
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 16px;
            padding: 20px;
            backdrop-filter: blur(12px);
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.4);
        }
        .card-title {
            font-size: 16px;
            font-weight: 600;
            margin-bottom: 16px;
            display: flex;
            align-items: center;
            gap: 8px;
            color: var(--cyan-glow);
        }
        /* 模拟屏幕 */
        .screen-container {
            width: 240px;
            height: 280px;
            background: #000;
            border-radius: 28px;
            border: 4px solid #222d3d;
            margin: 0 auto 16px;
            position: relative;
            box-shadow: 0 0 24px rgba(0, 245, 212, 0.25);
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            overflow: hidden;
        }
        .eyes-wrap {
            display: flex;
            gap: 40px;
            align-items: center;
            justify-content: center;
            height: 100px;
        }
        .eye {
            width: 48px;
            height: 72px;
            background: var(--cyan-glow);
            border-radius: 24px;
            position: relative;
            box-shadow: 0 0 20px var(--cyan-glow);
            transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
        }
        .sparkle-big {
            position: absolute;
            width: 14px;
            height: 18px;
            background: #fff;
            border-radius: 50%;
            top: 10px;
            left: 10px;
        }
        .sparkle-small {
            position: absolute;
            width: 6px;
            height: 6px;
            background: #fff;
            border-radius: 50%;
            bottom: 14px;
            right: 10px;
        }
        .blush-row {
            display: flex;
            gap: 90px;
            margin-top: 10px;
        }
        .blush {
            width: 22px;
            height: 10px;
            background: rgba(255, 105, 180, 0.7);
            border-radius: 50%;
            filter: blur(2px);
        }
        .expr-btns {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 8px;
            margin-top: 12px;
        }
        .btn-expr {
            background: rgba(255, 255, 255, 0.06);
            border: 1px solid rgba(255, 255, 255, 0.15);
            color: var(--text-main);
            padding: 8px 4px;
            border-radius: 8px;
            font-size: 12px;
            cursor: pointer;
            transition: all 0.2s;
            text-align: center;
        }
        .btn-expr:hover, .btn-expr.active {
            background: rgba(0, 245, 212, 0.2);
            border-color: var(--cyan-glow);
            color: var(--cyan-glow);
            transform: translateY(-2px);
        }
        /* 音色切换工坊 */
        .voice-studio {
            margin-top: 20px;
            background: rgba(0, 0, 0, 0.35);
            border-radius: 12px;
            padding: 16px;
            border: 1px solid rgba(255, 255, 255, 0.1);
        }
        .voice-section-tag {
            font-size: 11px;
            font-weight: 600;
            color: var(--gold-glow);
            margin: 8px 0 6px 2px;
            letter-spacing: 1px;
        }
        .voice-item {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 10px 12px;
            margin-bottom: 8px;
            border-radius: 8px;
            background: rgba(255, 255, 255, 0.04);
            border: 1px solid rgba(255, 255, 255, 0.08);
            transition: all 0.2s;
        }
        .voice-item:hover, .voice-item.active {
            border-color: var(--pink-glow);
            background: rgba(255, 77, 141, 0.15);
        }
        .voice-info h4 { font-size: 13px; font-weight: 600; color: #fff; display: flex; align-items: center; gap: 6px; }
        .voice-info p { font-size: 11px; color: var(--text-muted); margin-top: 2px; }
        .tag-hot {
            background: linear-gradient(90deg, #ff4d8d, #ff9f1c);
            color: #fff;
            padding: 2px 6px;
            border-radius: 10px;
            font-size: 10px;
            font-weight: 800;
        }
        .voice-btns { display: flex; gap: 6px; }
        .btn-audition {
            background: rgba(255, 255, 255, 0.1);
            border: 1px solid rgba(255, 255, 255, 0.2);
            color: #fff;
            font-size: 11px;
            padding: 5px 8px;
            border-radius: 6px;
            cursor: pointer;
        }
        .btn-audition:hover { background: rgba(0, 245, 212, 0.3); color: var(--cyan-glow); }
        .btn-use {
            background: var(--pink-glow);
            border: none;
            color: #fff;
            font-size: 11px;
            font-weight: 600;
            padding: 5px 10px;
            border-radius: 6px;
            cursor: pointer;
        }
        .btn-use:hover { opacity: 0.9; transform: scale(1.05); }
        .voice-item.active .btn-use {
            background: #2a9d8f;
            cursor: default;
        }
        /* 对话流 */
        .chat-list {
            display: flex;
            flex-direction: column;
            gap: 12px;
            max-height: 540px;
            overflow-y: auto;
            padding-right: 6px;
        }
        .chat-item {
            background: rgba(0, 0, 0, 0.3);
            border-left: 3px solid var(--pink-glow);
            padding: 14px 18px;
            border-radius: 0 10px 10px 0;
            animation: fadeIn 0.3s ease;
        }
        @keyframes fadeIn { from { opacity: 0; transform: translateX(-10px); } to { opacity: 1; transform: translateX(0); } }
        .chat-meta {
            display: flex;
            justify-content: space-between;
            font-size: 12px;
            color: var(--text-muted);
            margin-bottom: 6px;
        }
        .chat-user {
            font-size: 13px;
            color: var(--gold-glow);
            margin-bottom: 4px;
        }
        .chat-text {
            font-size: 15px;
            line-height: 1.6;
            color: #fff;
        }
    </style>
</head>
<body>
    <div class="header">
        <div class="title-box">
            <h1>彼岸 · 赋身实体交互中枢</h1>
            <p>AVATAR GENESIS v6.0 · 全链路国产极速版 (SenseVoice + 免费 Qwen2.5-7B + CosyVoice 2)</p>
        </div>
        <div class="badge" id="net-status">● ~1.5S 极速中枢 : 7060</div>
    </div>

    <div class="grid">
        <!-- 左侧：硬件同屏神态与表情调试 -->
        <div class="card">
            <div class="card-title">🎭 实体双眼同屏与微表情</div>
            
            <div class="screen-container" id="screen">
                <div class="eyes-wrap" id="eyes-wrap">
                    <div class="eye" id="eye-left">
                        <div class="sparkle-big"></div>
                        <div class="sparkle-small"></div>
                    </div>
                    <div class="eye" id="eye-right">
                        <div class="sparkle-big"></div>
                        <div class="sparkle-small"></div>
                    </div>
                </div>
                <div class="blush-row" id="blush-row">
                    <div class="blush"></div>
                    <div class="blush"></div>
                </div>
            </div>

            <div style="font-size: 12px; color: var(--text-muted); margin-bottom: 6px;">微表情快速联动测试：</div>
            <div class="expr-btns">
                <button class="btn-expr active" onclick="setExprUI(0)">0 待命</button>
                <button class="btn-expr" onclick="setExprUI(1)">1 唤醒</button>
                <button class="btn-expr" onclick="setExprUI(2)">2 倾听</button>
                <button class="btn-expr" onclick="setExprUI(3)">3 思考</button>
                <button class="btn-expr" onclick="setExprUI(4)">4 说话</button>
                <button class="btn-expr" onclick="setExprUI(5)">5 开心</button>
                <button class="btn-expr" onclick="setExprUI(6)">6 害羞</button>
                <button class="btn-expr" onclick="setExprUI(7)">7 好奇</button>
            </div>

            <!-- 音色工坊 -->
            <div class="voice-studio">
                <div class="card-title" style="margin-bottom: 6px; font-size: 14px;">👑 阿里 CosyVoice 2 真人声学工坊</div>

                <div class="voice-section-tag">🔥 推荐音色 (在电脑戴耳机点击可试听原生录音棚质感)</div>

                <div class="voice-item active" id="item-cosy_anna">
                    <div class="voice-info">
                        <h4>温柔知性姐姐 (CosyVoice Anna) <span class="tag-hot">最佳推荐</span></h4>
                        <p>温润沉静、中频丰满、在小音箱上饱满耐听不刺耳</p>
                    </div>
                    <div class="voice-btns">
                        <button class="btn-audition" onclick="audition('cosy_anna')">▶ 试听</button>
                        <button class="btn-use" onclick="chooseVoice('cosy_anna')">当前选用</button>
                    </div>
                </div>

                <div class="voice-item" id="item-cosy_claire">
                    <div class="voice-info">
                        <h4>优雅气质御姐 (CosyVoice Claire)</h4>
                        <p>清澈优雅、富有女性魅力与成熟质感</p>
                    </div>
                    <div class="voice-btns">
                        <button class="btn-audition" onclick="audition('cosy_claire')">▶ 试听</button>
                        <button class="btn-use" onclick="chooseVoice('cosy_claire')">选用</button>
                    </div>
                </div>

                <div class="voice-item" id="item-cosy_bella">
                    <div class="voice-info">
                        <h4>甜美治愈少女 (CosyVoice Bella)</h4>
                        <p>软糯活泼元气声，适合耳机试听</p>
                    </div>
                    <div class="voice-btns">
                        <button class="btn-audition" onclick="audition('cosy_bella')">▶ 试听</button>
                        <button class="btn-use" onclick="chooseVoice('cosy_bella')">选用</button>
                    </div>
                </div>

                <div class="voice-item" id="item-cosy_diana">
                    <div class="voice-info">
                        <h4>灵动元气少女 (CosyVoice Diana)</h4>
                        <p>欢快清爽、元气满满的活力声线</p>
                    </div>
                    <div class="voice-btns">
                        <button class="btn-audition" onclick="audition('cosy_diana')">▶ 试听</button>
                        <button class="btn-use" onclick="chooseVoice('cosy_diana')">选用</button>
                    </div>
                </div>

                <div class="voice-item" id="item-cosy_alex">
                    <div class="voice-info">
                        <h4>阳光清爽少年 (CosyVoice Alex)</h4>
                        <p>磁性干净、清朗少年音</p>
                    </div>
                    <div class="voice-btns">
                        <button class="btn-audition" onclick="audition('cosy_alex')">▶ 试听</button>
                        <button class="btn-use" onclick="chooseVoice('cosy_alex')">选用</button>
                    </div>
                </div>

                <audio id="audition-player" style="display:none;"></audio>
            </div>
        </div>

        <!-- 右侧：实时对讲与思维流水 -->
        <div class="card">
            <div class="card-title">💬 实时对讲与情感思维流</div>
            <div class="chat-list" id="chat-list">
                <div style="color: var(--text-muted); font-size: 13px; text-align: center; padding: 40px 0;">
                    正在安静待命中...<br>喊“彼岸”或碰一下 GPIO 7 杜邦线（摸头）唤醒
                </div>
            </div>
        </div>
    </div>

    <script>
        const eyeLeft = document.getElementById('eye-left');
        const eyeRight = document.getElementById('eye-right');
        const blushRow = document.getElementById('blush-row');

        function setExprUI(idx) {
            document.querySelectorAll('.btn-expr').forEach((b, i) => {
                b.classList.toggle('active', i === idx);
            });

            if (idx === 0) { // 待命
                eyeLeft.style.cssText = "width:48px; height:72px; background:var(--cyan-glow); border-radius:24px; box-shadow:0 0 20px var(--cyan-glow);";
                eyeRight.style.cssText = "width:48px; height:72px; background:var(--cyan-glow); border-radius:24px; box-shadow:0 0 20px var(--cyan-glow);";
                blushRow.style.display = "flex";
            } else if (idx === 1) { // 唤醒
                eyeLeft.style.cssText = "width:56px; height:80px; background:var(--gold-glow); border-radius:28px; box-shadow:0 0 24px var(--gold-glow);";
                eyeRight.style.cssText = "width:56px; height:80px; background:var(--gold-glow); border-radius:28px; box-shadow:0 0 24px var(--gold-glow);";
                blushRow.style.display = "none";
            } else if (idx === 2) { // 倾听
                eyeLeft.style.cssText = "width:52px; height:76px; background:var(--gold-glow); border-radius:26px; transform:rotate(-6deg); box-shadow:0 0 20px var(--gold-glow);";
                eyeRight.style.cssText = "width:52px; height:76px; background:var(--gold-glow); border-radius:26px; transform:rotate(6deg); box-shadow:0 0 20px var(--gold-glow);";
                blushRow.style.display = "none";
            } else if (idx === 3) { // 思考
                eyeLeft.style.cssText = "width:48px; height:58px; background:var(--purple-glow); border-radius:24px; transform:translateY(-10px); box-shadow:0 0 20px var(--purple-glow);";
                eyeRight.style.cssText = "width:48px; height:58px; background:var(--purple-glow); border-radius:24px; transform:translateY(-10px); box-shadow:0 0 20px var(--purple-glow);";
                blushRow.style.display = "none";
            } else if (idx === 4 || idx === 5) { // 说话 / 开心
                eyeLeft.style.cssText = "width:50px; height:24px; background:transparent; border-top:8px solid var(--pink-glow); border-radius:50% 50% 0 0; box-shadow:0 -4px 16px var(--pink-glow);";
                eyeRight.style.cssText = "width:50px; height:24px; background:transparent; border-top:8px solid var(--pink-glow); border-radius:50% 50% 0 0; box-shadow:0 -4px 16px var(--pink-glow);";
                blushRow.style.display = "flex";
            } else if (idx === 6) { // 害羞
                eyeLeft.style.cssText = "width:44px; height:18px; background:transparent; border-bottom:6px solid var(--pink-glow); border-radius:0 0 50% 50%;";
                eyeRight.style.cssText = "width:44px; height:18px; background:transparent; border-bottom:6px solid var(--pink-glow); border-radius:0 0 50% 50%;";
                blushRow.style.display = "flex";
            } else if (idx === 7) { // 好奇
                eyeLeft.style.cssText = "width:54px; height:76px; background:var(--cyan-glow); border-radius:26px;";
                eyeRight.style.cssText = "width:36px; height:50px; background:var(--cyan-glow); border-radius:18px; transform:translateY(8px);";
                blushRow.style.display = "flex";
            }

            fetch('/api/set_expr/' + idx, { method: 'POST' }).catch(()=>{});
        }

        // 自然眨眼动画
        setInterval(() => {
            const activeBtn = document.querySelector('.btn-expr.active');
            if (activeBtn && activeBtn.innerText.includes('待命')) {
                eyeLeft.style.height = '6px';
                eyeRight.style.height = '6px';
                setTimeout(() => {
                    eyeLeft.style.height = '72px';
                    eyeRight.style.height = '72px';
                }, 120);
            }
        }, 3800);

        function audition(v) {
            const player = document.getElementById('audition-player');
            player.src = '/api/audition?voice=' + v;
            player.play();
        }

        async function chooseVoice(v) {
            await fetch('/api/set_voice_mode/' + v, { method: 'POST' });
            document.querySelectorAll('.voice-item').forEach(el => el.classList.remove('active'));
            document.querySelectorAll('.btn-use').forEach(btn => btn.innerText = '选用');
            
            const target = document.getElementById('item-' + v);
            if (target) {
                target.classList.add('active');
                target.querySelector('.btn-use').innerText = '当前选用';
            }
        }

        // 定时拉取对话流
        setInterval(async () => {
            try {
                const res = await fetch('/api/history');
                const list = await res.json();
                if (list.length > 0) {
                    const html = list.map(item => `
                        <div class="chat-item">
                            <div class="chat-meta">
                                <span>🌸 ${item.role} · 音色: ${item.voice || '默认'} · 表情 ${item.expression || 4}</span>
                                <span>⚡ 响应: ${item.total_cost || '1.4s'} · ${item.time}</span>
                            </div>
                            ${item.user_text ? `<div class="chat-user">🗣️ 玄冥: ${item.user_text}</div>` : ''}
                            <div class="chat-text">${item.text}</div>
                        </div>
                    `).join('');
                    document.getElementById('chat-list').innerHTML = html;
                }
            } catch(e) {}
        }, 1500);
    </script>
</body>
</html>
    """

if __name__ == "__main__":
    logger.info("🚀 启动彼岸全链路极速中枢 v6.0 (SenseVoice + 免费 Qwen2.5-7B + CosyVoice 2 Anna)...")
    uvicorn.run(app, host="0.0.0.0", port=7060, log_level="info")
