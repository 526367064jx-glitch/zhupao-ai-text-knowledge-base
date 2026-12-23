# -*- coding: utf-8 -*-
"""把 app\ engines\ 与初始知识库打成 payload.zip（zip64, 不压缩）

目录约定（整理后的布局）：
  项目根\助跑AI 文本知识库.exe            成品，唯一发行物
  项目根\源码与构建记录\app\               源码（打进 zip 的 app/...）
  项目根\engines\                          内置运行环境（需自行放回，不打进源码目录）
  项目根\data\knowledge.sqlite             初始知识库（可选，作为 seed/...）
  项目根\源码与构建记录\build\             构建中间产物
"""
import os, time, zipfile

# 本脚本位于 <项目根>\源码与构建记录\tools\
SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # 源码与构建记录
ROOT = os.path.dirname(SRC)                                        # 项目根
APP = os.path.join(SRC, "app")
ENG = os.environ.get("ZP_ENGINES_DIR") or os.path.join(ROOT, "engines")
if not os.path.isdir(ENG):
    ENG = os.path.join(SRC, "engines")
SEED = os.environ.get("ZP_SEED_DB") or os.path.join(ROOT, "data", "knowledge.sqlite")
OUT = os.path.join(SRC, "build", "payload.zip")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

SKIP_DIRS = {"__pycache__", ".git"}
n = 0
t0 = time.time()
if os.path.exists(OUT):
    os.remove(OUT)
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
    for arc, base in (("app", APP), ("engines", ENG), ("wv2", os.path.join(SRC, "wv2"))):
        if not os.path.isdir(base):
            print("skip missing", base)
            continue
        for dp, dns, fns in os.walk(base):
            dns[:] = [d for d in dns if d not in SKIP_DIRS]
            for fn in fns:
                p = os.path.join(dp, fn)
                # zip 内路径必须是 app/... 与 engines/...（启动器按此解压）
                rel = arc + "/" + os.path.relpath(p, base).replace("\\", "/")
                z.write(p, rel)
                n += 1
                if n % 5000 == 0:
                    print(n, "%.0fs" % (time.time() - t0), flush=True)
    if os.path.exists(SEED):
        z.write(SEED, "seed/knowledge.sqlite")
        print("seed added", os.path.getsize(SEED))
print("files", n, "size", os.path.getsize(OUT), "sec", int(time.time() - t0))
