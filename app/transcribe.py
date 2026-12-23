#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Whisper 转写 sidecar（由 app/speech/python.exe 调用）。

逐行输出 JSON：
  {"type":"progress","value":0.42}
  {"type":"segment","start":1.2,"end":3.4,"text":"..."}
  {"type":"done","language":"zh","duration":888.0}
  {"type":"error","message":"..."}
用法：
  transcribe.py AUDIO --model small --models-dir DIR [--language zh]
  transcribe.py --download --model small --models-dir DIR
"""
import argparse
import json
import os
import sys
import traceback

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
MODEL_FILES = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def av_compat():
    try:
        import av
        if int(av.__version__.split(".")[0]) >= 19:
            orig = av.open
            def open_(*a, **k):
                k.pop("metadata_errors", None)
                return orig(*a, **k)
            av.open = open_
    except Exception:  # noqa: BLE001
        pass


def download(model, models_dir):
    from huggingface_hub import snapshot_download
    from faster_whisper.utils import _MODELS
    repo = model if "/" in model else _MODELS.get(model, model)
    snapshot_download(repo, allow_patterns=MODEL_FILES, cache_dir=models_dir)
    emit({"type": "progress", "value": 1.0})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio", nargs="?")
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--model", default="small")
    ap.add_argument("--language", default=None)
    ap.add_argument("--device", default="auto")
    ap.add_argument("--compute-type", default="default")
    ap.add_argument("--models-dir", default=None)
    a = ap.parse_args()
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        emit({"type": "error", "code": "MISSING_FASTER_WHISPER",
              "message": "缺少 faster-whisper，请用 app\\speech\\python.exe 运行"})
        return 2
    try:
        if a.download:
            download(a.model, a.models_dir)
            emit({"type": "done"})
            return 0
        av_compat()
        def _load(device, ctype):
            return WhisperModel(a.model, device=device, compute_type=ctype, download_root=a.models_dir)
        dev = (a.device or "auto").strip().lower()
        if dev in ("", "auto"):
            dev = "cpu"
        try:
            model = _load(dev, a.compute_type)
        except Exception:
            if dev == "cpu":
                raise
            # 显卡驱动 / CUDA 库缺失时自动回退 CPU
            model = _load("cpu", "default")
        segments, info = model.transcribe(a.audio, language=a.language, vad_filter=True, beam_size=5)
        total = info.duration or 0
        for s in segments:
            emit({"type": "segment", "start": s.start, "end": s.end, "text": s.text.strip()})
            if total:
                emit({"type": "progress", "value": min(1.0, s.end / total)})
        emit({"type": "done", "language": info.language, "duration": total})
        return 0
    except Exception as e:  # noqa: BLE001
        emit({"type": "error", "message": f"{type(e).__name__}: {e}",
              "diagnostic": "".join(traceback.format_exception(type(e), e, e.__traceback__, limit=6))[-3000:]})
        return 1


if __name__ == "__main__":
    sys.exit(main())
