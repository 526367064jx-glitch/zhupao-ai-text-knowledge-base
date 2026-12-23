#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文本 → 知识图（思维导图 / 逻辑图 / 结构图 / 知识图谱 / 思考路径），
用 Pillow 直接绘制成高清 PNG / JPG / PDF，不依赖浏览器或额外图形软件。

输入统一为树：
{"title": "中心主题", "children": [{"title": "分支", "children": [...], "note": "可选"}...]}
"""
import os
import re
import math
from PIL import Image, ImageDraw, ImageFont, ImageFilter

APP_DIR = os.path.dirname(os.path.abspath(__file__))
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"

KIND_LABEL = {
    "mindmap": "思维导图",
    "logic": "逻辑图",
    "structure": "知识结构图",
    "graph": "知识图谱",
    "path": "思考路径图",
}

PALETTE = ["#0071E3", "#5E5CEE", "#30B0C7", "#34C759", "#FF9500",
           "#FF375F", "#AF52DE", "#32ADE6", "#FF6482", "#A2845E"]

BG = "#F5F6FA"
CARD = "#FFFFFF"
INK = "#1D1D1F"
MUTED = "#6E6E73"
LINE = "#B9C0CE"


def _font(size, bold=False):
    path = FONT_BOLD if bold else FONT_REG
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


_font_cache = {}


def font(size, bold=False):
    key = (size, bold)
    if key not in _font_cache:
        _font_cache[key] = _font(size, bold)
    return _font_cache[key]


# ---------------------------------------------------------------- 文本处理
def _wrap(draw, text, fnt, max_w, max_lines=6):
    text = re.sub(r"\s+", " ", str(text or "").strip()) or "（无标题）"
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if draw.textlength(cur + ch, font=fnt) <= max_w:
            cur += ch
        else:
            if cur:
                lines.append(cur)
            cur = ch
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines:
        rest = "".join(lines[-1:])
        # 末行省略
        last = lines[-1]
        while last and draw.textlength(last + "…", font=fnt) > max_w:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines or ["（无标题）"]


def _norm(node):
    """把各种来源（AI 树、kn 节点、条目结构）统一成 {title, note, children}。"""
    if not node:
        return None
    if isinstance(node, str):
        return {"title": node[:80], "note": "", "children": []}
    if not isinstance(node, dict):
        return None
    title = node.get("title") or node.get("name") or node.get("label") or "未命名"
    note = node.get("note") or node.get("summary") or node.get("desc") or ""
    kids = node.get("children") or node.get("kids") or []
    out = {"title": str(title)[:120], "note": str(note)[:240], "children": []}
    for k in kids:
        n = _norm(k)
        if n:
            out["children"].append(n)
    return out


def normalize(tree, max_children=9, max_depth=4):
    root = _norm(tree)
    if not root:
        root = {"title": "未命名", "note": "", "children": []}

    def trim(n, d):
        if d >= max_depth:
            n["children"] = []
        n["children"] = n["children"][:max_children]
        for k in n["children"]:
            trim(k, d + 1)
    trim(root, 0)
    return root


# ---------------------------------------------------------------- 布局度量
class Box:
    __slots__ = ("title", "note", "children", "depth", "w", "h", "x", "y", "lines",
                 "note_lines", "color", "parent")

    def __init__(self, title, note, depth, color):
        self.title = title
        self.note = note
        self.children = []
        self.depth = depth
        self.w = self.h = 0
        self.x = self.y = 0
        self.lines = []
        self.note_lines = []
        self.color = color
        self.parent = None


def _build(node, depth=0, color=None):
    color = color or PALETTE[depth % len(PALETTE)]
    b = Box(node["title"], node.get("note") or "", depth, color)
    for i, k in enumerate(node["children"]):
        kid = _build(k, depth + 1, PALETTE[i % len(PALETTE)] if depth == 0 else color)
        kid.parent = b
        b.children.append(kid)
    return b


def _measure(b, kind):
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    if kind == "structure":
        fs = 20 if b.depth == 0 else (15 if b.depth == 1 else 13)
        fnt = font(fs, b.depth <= 1)
        b.lines = _wrap(draw, b.title, fnt, 240, 4)
        lh = int(fs * 1.5)
        b.w = 250
        b.h = max(1, len(b.lines)) * lh + (b.depth == 0 and 8 or 0)
    elif kind == "path":
        fs = 18 if b.depth == 0 else 14
        fnt = font(fs, b.depth <= 1)
        b.lines = _wrap(draw, b.title, fnt, 190, 5)
        lh = int(fs * 1.5)
        b.w = 210
        b.h = max(1, len(b.lines)) * lh + 28
    else:
        if kind == "graph":
            fs = 19 if b.depth == 0 else (14 if b.depth == 1 else 12)
            fnt = font(fs, b.depth == 0)
            maxw = 210 if b.depth == 0 else (170 if b.depth == 1 else 140)
            b.lines = _wrap(draw, b.title, fnt, maxw - 20, 3)
            lh = int(fs * 1.42)
            b.w = maxw
            b.h = max(40, len(b.lines) * lh + (22 if b.depth == 0 else 16))
        else:
            fs = 20 if b.depth == 0 else (15 if b.depth == 1 else 13)
            fnt = font(fs, b.depth <= 1)
            maxw = 230 if b.depth == 0 else (190 if b.depth == 1 else 170)
            b.lines = _wrap(draw, b.title, fnt, maxw - 28, 4)
            lh = int(fs * 1.5)
            nh = 0
            if b.note and b.depth == 0:
                nf = font(12)
                b.note_lines = _wrap(draw, b.note, nf, maxw - 28, 2)
                nh = len(b.note_lines) * 18 + 4
            b.w = maxw
            b.h = len(b.lines) * lh + nh + (26 if b.depth == 0 else 18)
    for k in b.children:
        _measure(k, kind)


# ---------------------------------------------------------------- 绘制辅助
def _rr(draw, box, fill, outline=None, radius=13, width=1, shadow=True):
    x0, y0, x1, y1 = box
    if shadow:
        draw.rounded_rectangle((x0 + 2, y0 + 4, x1 + 2, y1 + 4), radius=radius,
                               fill=(24, 36, 70, 20))
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _tint(hexcolor, k=0.92):
    hexcolor = hexcolor.lstrip("#")
    r, g, b = int(hexcolor[0:2], 16), int(hexcolor[2:4], 16), int(hexcolor[4:6], 16)
    r = int(r + (255 - r) * k)
    g = int(g + (255 - g) * k)
    b = int(b + (255 - b) * k)
    return (r, g, b)


def _draw_text_lines(draw, box, lines, fnt, color, lh, center=True, x_off=14, top=0):
    x0, y0, x1, y1 = box
    total = len(lines) * lh
    cy = y0 + (y1 - y0 - total) / 2 + top
    for i, ln in enumerate(lines):
        y = cy + i * lh
        if center:
            w = draw.textlength(ln, font=fnt)
            x = (x0 + x1 - w) / 2
        else:
            x = x0 + x_off
        draw.text((x, y), ln, font=fnt, fill=color)


def _curve(draw, p0, p1, p2, p3, fill, width=2, steps=28):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1 - t
        x = mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t ** 3 * p3[0]
        y = mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t ** 3 * p3[1]
        pts.append((x, y))
    draw.line(pts, fill=fill, width=width, joint="curve")


def _header(draw, W, title, subtitle, kind):
    draw.rounded_rectangle((36, 30, 44, 74), radius=4, fill="#0071E3")
    draw.text((60, 28), _clip(draw, title or "知识图", font(26, True), W - 120), font=font(26, True), fill=INK)
    sub = f"{KIND_LABEL.get(kind, kind)} · {subtitle}" if subtitle else KIND_LABEL.get(kind, kind)
    draw.text((62, 66), _clip(draw, sub, font(13), W - 120), font=font(13), fill=MUTED)


def _clip(draw, text, fnt, max_w):
    t = str(text or "")
    if draw.textlength(t, font=fnt) <= max_w:
        return t
    while t and draw.textlength(t + "…", font=fnt) > max_w:
        t = t[:-1]
    return t + "…"


def _footer(draw, W, H):
    draw.text((40, H - 34), "助跑AI 文本知识库 · 知识图", font=font(11), fill="#9AA0AD")
    stamp = time_stamp()
    tw = draw.textlength(stamp, font=font(11))
    draw.text((W - 40 - tw, H - 34), stamp, font=font(11), fill="#9AA0AD")


def time_stamp():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- 布局：横向树（思维导图 / 结构图）
def _layout_h(root, hgap=54, vgap=18, margin=(60, 120, 60, 70)):
    cols = {}

    def walk(b):
        cols.setdefault(b.depth, []).append(b)
        for k in b.children:
            walk(k)
    walk(root)
    col_w = {d: max(x.w for x in bs) for d, bs in cols.items()}
    x_pos = {}
    cur = margin[1]
    for d in sorted(col_w):
        x_pos[d] = cur
        cur += col_w[d] + (hgap if d < max(col_w) else 0)

    y_cur = [margin[0]]

    def place(b):
        if not b.children:
            b.x = x_pos[b.depth]
            b.y = y_cur[0]
            y_cur[0] += b.h + vgap
            return b.y + b.h / 2
        centers = [place(k) for k in b.children]
        cy = (centers[0] + centers[-1]) / 2
        b.x = x_pos[b.depth]
        b.y = cy - b.h / 2
        return cy
    place(root)
    total_h = y_cur[0] - vgap + margin[2] + 50
    max_d = max(x_pos)
    total_w = x_pos[max_d] + col_w[max_d] + margin[2] + 10
    return total_w, total_h


def _draw_mindmap(root, title, subtitle, kind="mindmap"):
    W, H = _layout_h(root)
    W = int(max(W, 1200)); H = int(max(H, 760))
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img, "RGBA")
    _header(d, W, title, subtitle, kind)
    allb = []

    def collect(b):
        allb.append(b)
        for k in b.children:
            collect(k)
    collect(root)
    # 连线
    for b in allb:
        for k in b.children:
            if kind == "structure":
                p1 = (b.x + b.w + 6, b.y + b.h / 2)
                p2 = (k.x - 10, k.y + k.h / 2)
                midx = b.x + b.w + 28
                d.line([p1, (midx, p1[1]), (midx, p2[1]), p2], fill="#C3C9D6", width=2, joint="curve")
                d.ellipse((p2[0] - 3, p2[1] - 3, p2[0] + 3, p2[1] + 3), fill=k.color)
            else:
                p1 = (b.x + b.w, b.y + b.h / 2)
                p3 = (k.x, k.y + k.h / 2)
                dx = max(30, (p3[0] - p1[0]) * 0.5)
                _curve(d, p1, (p1[0] + dx, p1[1]), (p3[0] - dx, p3[1]), p3,
                       _hex(k.color), width=2)
    for b in allb:
        box = (b.x, b.y, b.x + b.w, b.y + b.h)
        if kind == "structure":
            if b.depth == 0:
                _rr(d, box, "#1D1D1F", radius=16)
                _draw_text_lines(d, box, b.lines, font(20, True), "#FFFFFF", 30)
            elif b.depth == 1:
                d.text((b.x, b.y), "", font=font(1))
                _draw_text_lines(d, box, b.lines, font(15, True), _hex(b.color), 23, center=False, x_off=6)
                d.line([(b.x + 2, b.y + b.h - 5), (b.x + min(b.w - 60, 190), b.y + b.h - 5)],
                       fill=_tint_hex(b.color, 0.55), width=2)
            else:
                _draw_text_lines(d, box, b.lines, font(13), "#3A3A3C", 20, center=False, x_off=8)
        else:
            if b.depth == 0:
                _rr(d, box, "#1D1D1F", radius=18)
                _draw_text_lines(d, box, b.lines, font(20, True), "#FFFFFF", 30, top=-6)
                if b.note_lines:
                    cx = (box[0] + box[2]) / 2
                    nf = font(12)
                    for i, ln in enumerate(b.note_lines):
                        w = d.textlength(ln, font=nf)
                        d.text((cx - w / 2, box[3] - 30 + i * 17), ln, font=nf, fill="#BFC3CC")
            elif b.depth == 1:
                _rr(d, box, _tint(b.color, 0.86), outline=_tint_hex(b.color, 0.35), radius=13)
                _draw_text_lines(d, box, b.lines, font(15, True), _hex(b.color), 23)
            else:
                _rr(d, box, CARD, outline="#E3E6EE", radius=12)
                _draw_text_lines(d, box, b.lines, font(13), "#333336", 20)
    _footer(d, W, H)
    return img


# ---------------------------------------------------------------- 布局：纵向逻辑图
def _layout_v(root, hgap=26, vgap=46, margin=(110, 50, 40, 80)):
    levels = {}

    def walk(b):
        levels.setdefault(b.depth, []).append(b)
        for k in b.children:
            walk(k)
    walk(root)
    row_h = {d: max(x.h for x in bs) for d, bs in levels.items()}
    y_pos = {}
    cur = margin[0]
    for d in sorted(row_h):
        y_pos[d] = cur
        cur += row_h[d] + vgap
    x_cur = [margin[1]]

    def place(b):
        if not b.children:
            b.x = x_cur[0]
            b.y = y_pos[b.depth]
            x_cur[0] += b.w + hgap
            return b.x + b.w / 2
        centers = [place(k) for k in b.children]
        cx = (centers[0] + centers[-1]) / 2
        b.x = cx - b.w / 2
        b.y = y_pos[b.depth]
        return cx
    place(root)
    total_w = x_cur[0] - hgap + margin[2] + 10
    total_h = cur - vgap + margin[3] + 40
    return total_w, total_h


def _draw_logic(root, title, subtitle):
    W, H = _layout_v(root)
    W = int(max(W, 1000)); H = int(max(H, 700))
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img, "RGBA")
    _header(d, W, title, subtitle, "logic")
    allb = []

    def collect(b):
        allb.append(b)
        for k in b.children:
            collect(k)
    collect(root)
    for b in allb:
        for k in b.children:
            x1 = b.x + b.w / 2
            y1 = b.y + b.h
            x2 = k.x + k.w / 2
            y2 = k.y
            midy = (y1 + y2) / 2
            d.line([(x1, y1), (x1, midy), (x2, midy), (x2, y2)], fill="#C3C9D6", width=2, joint="curve")
            d.ellipse((x2 - 3, y2 - 4, x2 + 3, y2 + 2), fill=_hex(k.color))
    for b in allb:
        box = (b.x, b.y, b.x + b.w, b.y + b.h)
        if b.depth == 0:
            _rr(d, box, "#1D1D1F", radius=16)
            _draw_text_lines(d, box, b.lines, font(20, True), "#FFFFFF", 30, top=-4)
        elif b.depth == 1:
            _rr(d, box, _tint(b.color, 0.86), outline=_tint_hex(b.color, 0.4), radius=12)
            _draw_text_lines(d, box, b.lines, font(15, True), _hex(b.color), 23)
        else:
            _rr(d, box, CARD, outline="#E3E6EE", radius=12)
            _draw_text_lines(d, box, b.lines, font(13), "#333336", 20)
    _footer(d, W, H)
    return img


# ---------------------------------------------------------------- 思考路径图
def _draw_path(root, title, subtitle):
    steps = root.children[:12]
    W = 1600
    cols = 4 if len(steps) > 6 else max(1, len(steps))
    rows = max(1, math.ceil(len(steps) / cols))
    card_w, card_h = 330, 190
    gap_x, gap_y = 40, 70
    H = 150 + rows * (card_h + gap_y) + 80
    W = max(1100, 120 + cols * (card_w + gap_x))
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img, "RGBA")
    _header(d, W, title, subtitle, "path")
    # 根标题卡片
    rb = (60, 110, W - 60, 190)
    _rr(d, rb, "#1D1D1F", radius=18)
    d.text((88, 122), _clip(d, root.title, font(20, True), W - 200), font=font(20, True), fill="#FFFFFF")
    d.text((88, 158), _clip(d, root.note or "思考路径", font(13), W - 200), font=font(13), fill="#C7CBD4")
    y0 = 250
    boxes = []
    for i, s in enumerate(steps):
        r, c = divmod(i, cols)
        x = 60 + c * (card_w + gap_x)
        y = y0 + r * (card_h + gap_y)
        boxes.append((x, y, x + card_w, y + card_h, s, i))
    for idx, (x0, y0c, x1, y1, s, i) in enumerate(boxes):
        col = _hex(PALETTE[i % len(PALETTE)])
        _rr(d, (x0, y0c, x1, y1), CARD, outline="#E3E6EE", radius=16)
        d.rounded_rectangle((x0, y0c, x0 + 8, y1), radius=4, fill=col)
        d.text((x0 + 24, y0c + 18), "%02d" % (i + 1), font=font(13, True), fill=col)
        fnt = font(15, True)
        lines = _wrap(d, s.title, fnt, card_w - 48, 3)
        for j, ln in enumerate(lines):
            d.text((x0 + 24, y0c + 44 + j * 23), ln, font=fnt, fill=INK)
        kids = " → ".join(k.title for k in s.children[:4])
        if kids:
            sub = _wrap(d, kids, font(12), card_w - 48, 2)
            for j, ln in enumerate(sub):
                d.text((x0 + 24, y0c + 44 + len(lines) * 23 + 10 + j * 19), ln, font=font(12), fill=MUTED)
    # 箭头
    for i in range(len(boxes) - 1):
        x0, y0c, x1, y1, s, _ = boxes[i]
        nx0, ny0, nx1, ny1, _, _ = boxes[i + 1]
        if abs(ny0 - y0c) < 5:
            ax, ay = x1, (y0c + y1) / 2
            bx, by = nx0, (ny0 + ny1) / 2
            d.line([(ax, ay), (bx - 6, by)], fill="#9AA3B5", width=2)
            d.polygon([(bx, by), (bx - 10, by - 5), (bx - 10, by + 5)], fill="#9AA3B5")
        else:
            ax, ay = (x0 + x1) / 2, y1
            bx, by = (nx0 + nx1) / 2, ny0
            d.line([(ax, ay), (ax, (ay + by) / 2), (bx, (ay + by) / 2), (bx, by - 6)], fill="#9AA3B5", width=2)
            d.polygon([(bx, by), (bx - 5, by - 10), (bx + 5, by - 10)], fill="#9AA3B5")
    _footer(d, W, H)
    return img


# ---------------------------------------------------------------- 知识图谱（径向）
def _draw_graph(root, title, subtitle):
    # 收集节点（限制 70 个，避免过于拥挤）
    nodes = []

    def collect(b, parent):
        if len(nodes) >= 70:
            return
        nodes.append((b, parent))
        for k in b.children:
            collect(k, len(nodes) - 1)
    collect(root, None)
    n = len(nodes)
    W = 1900
    H = 1500
    cx, cy = W / 2, 800
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img, "RGBA")
    _header(d, W, title, subtitle, "graph")
    # 同心圆装饰
    for r in (260, 430, 600, 710):
        d.ellipse((cx - r, cy - r * 0.82, cx + r, cy + r * 0.82), outline="#E3E7F0", width=1)
    groups = [k for k in nodes[0][0].children] or [nodes[0][0]]
    pos = {0: (cx, cy)}
    leaves = nodes[0][0].children
    # 第 1 层放在内环
    for gi, g in enumerate(leaves):
        idx = next((i for i, (b, p) in enumerate(nodes) if b is g), None)
        if idx is None:
            continue
        ang = -math.pi / 2 + 2 * math.pi * gi / max(1, len(leaves))
        rad = 260 if len(leaves) <= 4 else 320
        pos[idx] = (cx + rad * math.cos(ang), cy + rad * 0.82 * math.sin(ang))
    # 更深节点：按父角度向外展开
    for i, (b, p) in enumerate(nodes):
        if i == 0 or i in pos:
            continue
        if p is None or p not in pos:
            pos[i] = (cx, cy)
            continue
        px, py = pos[p]
        ang = math.atan2(py - cy, px - cx)
        sibs = [j for j, (bb, pp) in enumerate(nodes) if pp == p]
        k = sibs.index(i) if i in sibs else 0
        spread = (k - (len(sibs) - 1) / 2) * 0.26
        rad = 500 if b.depth == 2 else 660
        ang2 = ang + spread
        pos[i] = (cx + rad * math.cos(ang2), cy + rad * 0.82 * math.sin(ang2))
        if not (120 < pos[i][0] < W - 120 and 170 < pos[i][1] < H - 90):
            pos[i] = (cx + (rad - 60) * math.cos(ang2), cy + (rad - 60) * 0.82 * math.sin(ang2))
    # 边
    for i, (b, p) in enumerate(nodes):
        if p is not None:
            x1, y1 = pos[p]
            x2, y2 = pos[i]
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            d.line([(x1, y1), (mx, my), (x2, y2)], fill="#C9CFDC", width=2, joint="curve")
    # 节点
    for i, (b, p) in enumerate(nodes):
        x, y = pos[i]
        if i == 0:
            w, h = 250, 84
            _rr(d, (x - w / 2, y - h / 2, x + w / 2, y + h / 2), "#1D1D1F", radius=42)
            _draw_text_lines(d, (x - w / 2, y - h / 2, x + w / 2, y + h / 2),
                             _wrap(d, b.title, font(18, True), w - 36, 2), font(18, True), "#FFFFFF", 26)
        else:
            fnt = font(14 if b.depth == 1 else 12, b.depth == 1)
            lines = _wrap(d, b.title, fnt, 180, 3)
            tw = max(d.textlength(l, font=fnt) for l in lines)
            w = min(210, tw + 34)
            h = len(lines) * 21 + 20
            fill = _tint(b.color, 0.88) if b.depth == 1 else "#FFFFFF"
            _rr(d, (x - w / 2, y - h / 2, x + w / 2, y + h / 2), fill,
                outline=_tint_hex(b.color, 0.45), radius=h / 2 if len(lines) == 1 else 14, shadow=b.depth == 1)
            _draw_text_lines(d, (x - w / 2, y - h / 2, x + w / 2, y + h / 2), lines, fnt,
                             _hex(b.color) if b.depth == 1 else "#333336", 21)
    # 图例
    lx, ly = 130, H - 100
    for i, g in enumerate(nodes[0][0].children[:6]):
        col = _hex(g.color if False else PALETTE[i % len(PALETTE)])
        d.ellipse((lx + i * 150, ly, lx + i * 150 + 10, ly + 10), fill=col)
        d.text((lx + i * 150 + 16, ly - 4), _clip(d, g.title, font(12), 120), font=font(12), fill=MUTED)
    _footer(d, W, H)
    return img


def _hex(c):
    if isinstance(c, tuple):
        return c
    c = (c or "#0071E3").lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _tint_hex(c, k=0.9):
    r, g, b = _hex(c)
    return (int(r + (255 - r) * k), int(g + (255 - g) * k), int(b + (255 - b) * k))


# ---------------------------------------------------------------- 对外
def render(tree, kind="mindmap", title="", subtitle=""):
    """返回 PIL.Image（RGB）。"""
    import time as _t
    t0 = _t.time()
    kind = kind if kind in KIND_LABEL else "mindmap"
    root_node = normalize(tree)
    title = title or root_node.get("title") or "知识图"
    root = _build(root_node)
    _measure(root, kind)
    if kind == "mindmap":
        img = _draw_mindmap(root, title, subtitle, "mindmap")
    elif kind == "structure":
        img = _draw_mindmap(root, title, subtitle, "structure")
    elif kind == "logic":
        img = _draw_logic(root, title, subtitle)
    elif kind == "path":
        img = _draw_path(root, title, subtitle)
    elif kind == "graph":
        img = _draw_graph(root, title, subtitle)
    else:
        img = _draw_mindmap(root, title, subtitle, "mindmap")
    print("[diagram] %s %.1fs %s" % (kind, _t.time() - t0, img.size))
    return img


def save(img, out_dir, base_name, formats=("png",), dpi=150):
    os.makedirs(out_dir, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|\r\n]+', " ", base_name or "知识图").strip()[:60] or "知识图"
    import time as _t
    stamp = _t.strftime("%Y%m%d_%H%M%S")
    paths = []
    for fmt in formats:
        fmt = (fmt or "png").lower()
        path = os.path.join(out_dir, f"{safe}_{stamp}.{fmt}")
        i = 2
        while os.path.exists(path):
            path = os.path.join(out_dir, f"{safe}_{stamp}_{i}.{fmt}")
            i += 1
        if fmt in ("jpg", "jpeg"):
            img.convert("RGB").save(path, "JPEG", quality=93, optimize=True)
        elif fmt == "pdf":
            img.convert("RGB").save(path, "PDF", resolution=dpi)
        elif fmt == "webp":
            img.save(path, "WEBP", quality=92)
        else:
            img.save(path, "PNG")
        paths.append(path)
    return paths
