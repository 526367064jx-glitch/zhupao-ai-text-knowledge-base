# -*- coding: utf-8 -*-
"""stub.exe + payload.zip + 16 字节尾标记 = 成品 exe（写到项目根）"""
import struct, os, shutil

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # 源码与构建记录
ROOT = os.path.dirname(SRC)                                        # 项目根
stub = os.path.join(SRC, "build", "stub.exe")
pay = os.path.join(SRC, "build", "payload.zip")
out = os.path.join(ROOT, "助跑AI 文本知识库.exe")
if os.path.exists(out):
    os.remove(out)
with open(out, "wb") as o:
    with open(stub, "rb") as f:
        shutil.copyfileobj(f, o)
    start = o.tell()
    with open(pay, "rb") as f:
        shutil.copyfileobj(f, o, 1 << 20)
    o.write(struct.pack("<q8s", start, b"ZPAIZIP1"))
print("out", out, os.path.getsize(out), "start", start)
