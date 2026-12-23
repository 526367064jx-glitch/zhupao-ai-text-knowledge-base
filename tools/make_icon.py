# -*- coding: utf-8 -*-
"""给图标加圆角方底（应用图标观感）：从 app/web/logo.png 重新生成 app.ico / favicon.ico 等"""
import os
from PIL import Image, ImageDraw

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # 源码与构建记录
WEB = os.path.join(SRC, "app", "web")

base = Image.open(os.path.join(WEB, "logo.png")).convert("RGBA")

def rounded(img, size, radius_ratio=0.22, pad=0.97):
    s = max(1, int(size * pad))
    c = img.copy()
    c.thumbnail((s, s), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1],
                                           radius=int(size * radius_ratio), fill=255)
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    layer.paste(c, ((size - c.width) // 2, (size - c.height) // 2), c)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(layer, (0, 0), mask)
    return out

sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
imgs = [rounded(base, s) for s in sizes]
imgs[-1].save(os.path.join(SRC, "app.ico"), format="ICO", sizes=[(s, s) for s in sizes])
rounded(base, 256, pad=1.0).save(os.path.join(WEB, "logo.png"))
rounded(base, 192, pad=1.0).save(os.path.join(WEB, "logo-96.png"))
rounded(base, 64, pad=1.0).save(os.path.join(WEB, "favicon.ico"), format="ICO",
                                sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
rounded(base, 256, pad=1.0).save(os.path.join(SRC, "icon-256.png"))
print("ok", os.path.getsize(os.path.join(SRC, "app.ico")))
