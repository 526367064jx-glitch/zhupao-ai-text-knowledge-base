#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""视频/音频 → 文本 流水线：yt-dlp 取 MP3（或 360p）→ faster-whisper 转写。

复用 Captae 自带引擎：app/speech/python.exe（含 faster-whisper）、ffmpeg、yt-dlp。
路径优先取 config.json，缺失时自动回退探测。
"""
import os
import sys
import json
import subprocess
import threading

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(APP_DIR)
DATA_DIR = os.environ.get("ZP_DATA_DIR") or os.path.join(BASE_DIR, "data")
MEDIA_DIR = os.path.join(DATA_DIR, "media")
LOG_DIR = os.path.join(DATA_DIR, "logs")
REF_BASE = r"D:\01\转移\下载exe"
ENGINES_DIR = os.path.join(BASE_DIR, "engines")


def _first_exist(paths):
    for p in paths:
        if p and os.path.exists(p):
            return p
    return None


def _cp(v):
    if not v:
        return None
    return v if os.path.isabs(v) else os.path.join(BASE_DIR, v)


def resolve_engines(cfg):
    e = (cfg or {}).get("engines", {}) or {}
    python = _first_exist([
        _cp(e.get("python")),
        os.path.join(ENGINES_DIR, r"python\python.exe"),
        os.path.join(REF_BASE, r"app\speech\python.exe"),
    ]) or sys.executable
    ffmpeg = _first_exist([
        _cp(e.get("ffmpeg")),
        os.path.join(ENGINES_DIR, r"bin\ffmpeg.exe"),
        os.path.join(REF_BASE, r"app\ffmpeg.exe"),
    ])
    ffprobe = _first_exist([
        _cp(e.get("ffprobe")),
        os.path.join(ENGINES_DIR, r"bin\ffprobe.exe"),
        os.path.join(REF_BASE, r"app\ffprobe.exe"),
    ])
    ytdlp = _first_exist([
        _cp(e.get("ytdlp")),
        os.path.join(ENGINES_DIR, r"bin\yt-dlp\yt-dlp.exe"),
        os.path.join(REF_BASE, r"app\yt-dlp\yt-dlp.exe"),
    ])
    models = _first_exist([
        _cp(e.get("models_dir")),
        os.path.join(ENGINES_DIR, "models"),
        os.path.join(REF_BASE, r"workspace\data\models"),
    ]) or os.path.join(DATA_DIR, "models")
    return {
        "python": python,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "ytdlp": ytdlp,
        "models_dir": models,
        "model": e.get("whisper_model", "small"),
        "device": ("cpu" if str(e.get("whisper_device", "auto") or "auto").lower() in ("", "auto") else e.get("whisper_device")),
        "compute_type": e.get("whisper_compute_type", "default"),
    }


def engines_status(cfg):
    e = resolve_engines(cfg)
    out = {}
    for k in ("python", "ffmpeg", "ffprobe", "ytdlp", "models_dir"):
        p = e.get(k) or ""
        out[k] = {"path": p, "ok": bool(p) and os.path.exists(p),
                  "bundled": bool(p) and os.path.abspath(p).lower().startswith(ENGINES_DIR.lower())}
    out["model"] = {"path": e.get("model", ""), "ok": True, "bundled": True}
    return out


def _base_env():
    env = os.environ.copy()
    # 让 yt-dlp 能找到同目录的 deno / ffmpeg
    env["PATH"] = (os.path.join(ENGINES_DIR, "bin") + os.pathsep +
                   os.path.join(REF_BASE, "app") + os.pathsep + env.get("PATH", ""))
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def download(url, mode, cfg, on_progress=None):
    """下载音频(MP3)或 360p 视频。返回本地文件路径。"""
    e = resolve_engines(cfg)
    os.makedirs(MEDIA_DIR, exist_ok=True)
    dcfg = (cfg or {}).get("download", {}) or {}
    outtmpl = os.path.join(MEDIA_DIR, "%(title).100B-%(id)s.%(ext)s")
    cmd = [e["ytdlp"], "--newline", "--no-playlist", "--no-warnings",
           "--restrict-filenames", "--print", "after_move:filepath", "-o", outtmpl]
    if e["ffmpeg"]:
        cmd += ["--ffmpeg-location", e["ffmpeg"]]
    if mode == "video360":
        h = int(dcfg.get("video_height", 360))
        cmd += ["-f", f"bv*[height<={h}]+ba/b[height<={h}]/b", "--merge-output-format", "mp4"]
    else:
        cmd += ["-x", "--audio-format", dcfg.get("audio_format", "mp3"), "--audio-quality", "0"]
    cmd.append(url)

    if on_progress:
        on_progress(0.02, "准备下载", "解析链接中…")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", env=_base_env())
    filepath = ""
    percent = 0.0
    log = []
    for line in proc.stdout:
        line = line.rstrip("\n")
        log.append(line)
        low = line.lower()
        if "[download]" in low:
            import re
            m = re.search(r"(\d{1,3}(?:\.\d+)?)%", line)
            if m:
                percent = float(m.group(1))
                if on_progress:
                    on_progress(min(0.95, percent / 100.0 * 0.9 + 0.02), "下载中", f"{percent:.1f}%")
        elif "destination" in low or "merging" in low or "extractaudio" in low:
            if on_progress:
                on_progress(min(0.95, 0.9), "处理中", line[-60:])
        # after_move:filepath 会打印最终路径（以 / 或盘符开头且存在）
        if os.path.exists(line.strip()) and os.path.isfile(line.strip()):
            filepath = line.strip()
    proc.wait()
    if proc.returncode != 0 and not filepath:
        raise RuntimeError("下载失败：\n" + "\n".join(log[-15:]))
    if not filepath:
        # 回退：找 media 目录里最新文件
        files = [os.path.join(MEDIA_DIR, f) for f in os.listdir(MEDIA_DIR)]
        files = [f for f in files if os.path.isfile(f)]
        if files:
            filepath = max(files, key=os.path.getmtime)
    if not filepath or not os.path.exists(filepath):
        raise RuntimeError("下载完成但未找到文件。")
    if on_progress:
        on_progress(0.95, "下载完成", os.path.basename(filepath))
    return filepath


def transcribe(media_path, cfg, on_progress=None, on_segment=None):
    """调用 faster-whisper 转写。返回 {text, segments, language, duration}。"""
    e = resolve_engines(cfg)
    script = os.path.join(APP_DIR, "transcribe.py")
    os.makedirs(LOG_DIR, exist_ok=True)
    logf = open(os.path.join(LOG_DIR, "transcribe.log"), "a", encoding="utf-8")
    cmd = [e["python"], script, media_path, "--model", str(e["model"]),
           "--models-dir", e["models_dir"], "--device", str(e["device"]),
           "--compute-type", str(e["compute_type"])]
    if on_progress:
        on_progress(0.0, "加载模型", "首次加载 small 模型约 10~30 秒…")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=logf,
                            text=True, encoding="utf-8", errors="replace", env=_base_env())
    segments = []
    language = ""
    duration = 0.0
    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        t = obj.get("type")
        if t == "progress" and on_progress:
            on_progress(obj.get("value", 0) * 0.98, "转写中", f"{int(obj.get('value',0)*100)}%")
        elif t == "segment":
            segments.append({"start": obj["start"], "end": obj["end"], "text": obj["text"]})
            if on_segment:
                on_segment(obj)
        elif t == "done":
            language = obj.get("language", "")
            duration = obj.get("duration", 0) or 0
        elif t == "error":
            logf.close()
            raise RuntimeError(obj.get("message", "转写失败"))
    proc.wait()
    logf.close()
    if proc.returncode != 0 and not segments:
        raise RuntimeError("转写失败，详见 data/logs/transcribe.log")
    text = "".join(s["text"] for s in segments)
    if on_progress:
        on_progress(1.0, "转写完成", f"{len(segments)} 段")
    return {"text": text, "segments": segments, "language": language, "duration": duration}
