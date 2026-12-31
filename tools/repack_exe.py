# -*- coding: utf-8 -*-
"""从现有 exe 外科手术式重打包：仅替换 payload.zip 里的 app/*，其余(engines/wv2/seed)原样流式复制，
stub 直接取原 exe 前 start 字节，最后拼新 exe。无需 engines 目录，无需重解压 3GB。"""
import os, sys, struct, shutil, zipfile, time

ROOT = r"D:\01\文本数据库"
SRC = os.path.join(ROOT, "源码与构建记录")
APP = os.path.join(SRC, "app")
BUILD = os.path.join(SRC, "build")
EXE = os.path.join(ROOT, "助跑AI 文本知识库.exe")

os.makedirs(BUILD, exist_ok=True)
t0 = time.time()

# 1) 读 footer
size = os.path.getsize(EXE)
with open(EXE, "rb") as f:
    f.seek(-16, 2)
    start, magic = struct.unpack("<q8s", f.read(16))
assert magic == b"ZPAIZIP1", magic
payload_len = size - 16 - start
print("exe size", size, "start", start, "payload", payload_len, flush=True)

# 2) stub：默认沿用现有 exe 的外壳；外壳改过时用 ZP_STUB 指向新编译的 stub.exe
stub_path = os.path.join(BUILD, "stub.exe")
src_stub = os.environ.get("ZP_STUB")
if src_stub and os.path.isfile(src_stub):
    shutil.copyfile(src_stub, stub_path)
    print("stub from ZP_STUB", os.path.getsize(stub_path), flush=True)
else:
    with open(EXE, "rb") as f, open(stub_path, "wb") as o:
        left = start
        while left > 0:
            chunk = f.read(min(1 << 20, left))
            if not chunk: break
            o.write(chunk); left -= len(chunk)
    print("stub written", os.path.getsize(stub_path), flush=True)

# 3) 提取 payload.zip 到独立文件
old_pay = os.path.join(BUILD, "payload_old.zip")
with open(EXE, "rb") as f, open(old_pay, "wb") as o:
    f.seek(start)
    left = payload_len
    while left > 0:
        chunk = f.read(min(4 << 20, left))
        if not chunk: break
        o.write(chunk); left -= len(chunk)
print("payload_old written", os.path.getsize(old_pay), flush=True)

# 4) 新建 payload：复制除 app/ 外的所有条目，再写新 app/*
new_pay = os.path.join(BUILD, "payload.zip")
if os.path.exists(new_pay): os.remove(new_pay)
SKIP = {"__pycache__", ".git"}
n_copy = 0
with zipfile.ZipFile(old_pay, "r") as zin, zipfile.ZipFile(new_pay, "w", zipfile.ZIP_STORED, allowZip64=True) as zout:
    for info in zin.infolist():
        name = info.filename
        if name == "app/" or name.startswith("app/"):
            continue
        with zin.open(info, "r") as src, zout.open(info, "w") as dst:
            shutil.copyfileobj(src, dst, 4 << 20)
        n_copy += 1
        if n_copy % 3000 == 0:
            print("copied", n_copy, "%.0fs" % (time.time() - t0), flush=True)
    print("kept entries", n_copy, flush=True)
    # 解析 engine 版本参考: 保持 app 新源码
    n_app = 0
    for dp, dns, fns in os.walk(APP):
        dns[:] = [d for d in dns if d not in SKIP]
        for fn in fns:
            p = os.path.join(dp, fn)
            rel = "app/" + os.path.relpath(p, APP).replace("\\", "/")
            zout.write(p, rel, compress_type=zipfile.ZIP_STORED)
            n_app += 1
    print("app files", n_app, flush=True)
print("payload.zip", os.path.getsize(new_pay), "%.0fs" % (time.time() - t0), flush=True)

# 5) 拼新 exe 到 build
out = os.path.join(BUILD, "助跑AI 文本知识库.exe")
if os.path.exists(out): os.remove(out)
with open(out, "wb") as o:
    with open(stub_path, "rb") as f:
        shutil.copyfileobj(f, o, 1 << 20)
    start_new = o.tell()
    with open(new_pay, "rb") as f:
        shutil.copyfileobj(f, o, 4 << 20)
    o.write(struct.pack("<q8s", start_new, b"ZPAIZIP1"))
print("NEW EXE", out, os.path.getsize(out), "start", start_new, "%.0fs" % (time.time() - t0), flush=True)
