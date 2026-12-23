# -*- coding: utf-8 -*-
"""导出：把选中的条目导出成 docx / md / txt / html 单个文件。

docx 用 python-docx（本机已装），其余纯标准库。
"""
import os
import re
import html as htmllib

try:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    HAS_DOCX = True
except Exception:  # noqa: BLE001
    HAS_DOCX = False

DARK = RGBColor(0x22, 0x22, 0x22)
BLUE = RGBColor(0x2E, 0x75, 0xB6)
GRAY = RGBColor(0x66, 0x66, 0x66)
LGRAY = RGBColor(0x99, 0x99, 0x99)
FONT = "微软雅黑"


def _set_font(run, size=10.5, bold=False, color=DARK):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)


def _border(par, color="2E75B6", size=8):
    from docx.oxml import OxmlElement
    pPr = par._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), color)
    borders.append(bottom)
    pPr.append(borders)


def _md_lines(text):
    """把 markdown 粗略切成 (kind, text) 序列。"""
    out = []
    for raw in (text or "").replace("\r", "").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            out.append(("blank", ""))
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            out.append(("h%d" % len(m.group(1)), m.group(2).strip()))
            continue
        m = re.match(r"^\s*([-*])\s+(.*)$", line)
        if m:
            out.append(("li", m.group(2).strip()))
            continue
        m = re.match(r"^\s*(\d+)[.)]\s+(.*)$", line)
        if m:
            out.append(("li", "%s. %s" % (m.group(1), m.group(2).strip())))
            continue
        m = re.match(r"^>\s?(.*)$", line)
        if m:
            out.append(("quote", m.group(1).strip()))
            continue
        out.append(("p", line.strip()))
    return out


def _spk_list(e):
    out = []
    for s in e.get("speakers") or []:
        if isinstance(s, dict) and s.get("name"):
            nm = s["name"] + ("（%s）" % s["role"] if s.get("role") else "")
            out.append(nm)
        elif isinstance(s, str) and s.strip():
            out.append(s.strip())
    return out


def _attr_text(e):
    """说话人 + 归属的文字版，导出时写进元信息。"""
    spk = _spk_list(e)
    attr = (e.get("attribution") or "").strip()
    bits = []
    if spk:
        bits.append("说话人/观点来源：" + "、".join(spk))
    if attr:
        bits.append(attr)
    return "　".join(bits)


def to_docx(entries, path, title="文本导出合集"):
    if not HAS_DOCX:
        raise ValueError("未安装 python-docx，无法导出 Word")
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = FONT
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.4)
    sec.top_margin, sec.bottom_margin = Cm(2.5), Cm(2.2)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(title)
    _set_font(r, 24, True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("共 %d 篇 · %s" % (len(entries), "文本数据库导出"))
    _set_font(r, 10, False, GRAY)

    for i, e in enumerate(entries, 1):
        p = doc.add_paragraph()
        p.paragraph_format.page_break_before = True
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run("PART %02d" % i)
        _set_font(r, 9, True, BLUE)

        h = doc.add_heading(e.get("title") or "未命名", level=1)
        h.paragraph_format.space_before = Pt(2)
        for run in h.runs:
            run.font.name = FONT
            run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

        info = "日期 %s　·　来源 %s　·　%s 字" % (
            (e.get("created_at") or "")[:10], e.get("platform") or e.get("source_type") or "本地",
            e.get("word_count") or 0)
        p = doc.add_paragraph()
        r = p.add_run(info)
        _set_font(r, 8.5, False, LGRAY)
        _border(p, "D9E2F3", 6)

        at = _attr_text(e)
        if at:
            p = doc.add_paragraph()
            r = p.add_run(at)
            _set_font(r, 9, False, BLUE)

        for kind, text in _md_lines(e.get("content") or ""):
            if kind == "blank":
                continue
            if kind.startswith("h"):
                lv = min(int(kind[1]) + 1, 5)
                hh = doc.add_heading(text, level=lv)
                for run in hh.runs:
                    run.font.name = FONT
                    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
                continue
            par = doc.add_paragraph()
            if kind == "li":
                par.paragraph_format.left_indent = Cm(0.7)
                par.paragraph_format.first_line_indent = Cm(-0.35)
            elif kind == "quote":
                par.paragraph_format.left_indent = Cm(0.8)
            else:
                par.paragraph_format.first_line_indent = Pt(21)
            r = par.add_run(("· " if kind == "li" else "") + text)
            _set_font(r, 10.5, False, GRAY if kind == "quote" else DARK)

    doc.core_properties.title = title
    doc.save(path)
    return path


def to_md(entries, path, title="文本导出合集"):
    with open(path, "w", encoding="utf-8") as f:
        f.write("# %s\n\n" % title)
        f.write("> 共 %d 篇 · 文本数据库导出\n\n" % len(entries))
        for e in entries:
            f.write("## %s\n\n" % (e.get("title") or "未命名"))
            f.write("> %s · %s · %s 字\n\n" % (
                (e.get("created_at") or "")[:10],
                e.get("platform") or e.get("source_type") or "本地",
                e.get("word_count") or 0))
            at = _attr_text(e)
            if at:
                f.write("> %s\n\n" % at)
            f.write((e.get("content") or "") + "\n\n---\n\n")
    return path


def to_txt(entries, path, title="文本导出合集"):
    with open(path, "w", encoding="utf-8") as f:
        f.write(title + "\n" + "=" * 40 + "\n\n")
        for i, e in enumerate(entries, 1):
            f.write("\n【%02d】%s\n%s\n\n" % (i, e.get("title") or "未命名", "-" * 30))
            at = _attr_text(e)
            if at:
                f.write(at + "\n\n")
            f.write((e.get("content") or "") + "\n")
    return path


_CSS = """
:root{--ink:#1f2328;--muted:#6b7684;--line:#e3e8ee;--accent:#2e75b6}
*{box-sizing:border-box}
body{margin:0;background:#f6f8fa;color:var(--ink);
 font-family:"Segoe UI","Microsoft YaHei","PingFang SC",system-ui,sans-serif;line-height:1.85}
.wrap{max-width:820px;margin:0 auto;padding:56px 28px 90px}
.cover{border-bottom:3px solid var(--accent);padding-bottom:22px;margin-bottom:38px}
.cover h1{margin:0;font-size:34px;letter-spacing:.5px}
.cover p{margin:8px 0 0;color:var(--muted);font-size:13px}
article{background:#fff;border:1px solid var(--line);border-radius:14px;padding:34px 38px 40px;
 margin:0 0 26px;box-shadow:0 1px 2px rgba(27,31,36,.04)}
article h2{margin:0 0 8px;font-size:23px}
.meta{color:var(--muted);font-size:12.5px;border-bottom:1px solid var(--line);padding-bottom:12px;margin-bottom:20px}
.body h3{font-size:17px;margin:26px 0 10px}
.body h4,.body h5{font-size:15px;margin:20px 0 8px;color:#3a4552}
.body p{margin:0 0 15px;text-indent:2em}
.body li{margin:0 0 7px}
.body blockquote{margin:16px 0;padding:10px 16px;background:#f3f7fb;border-left:3px solid var(--accent);color:#41505f}
.body ul,.body ol{padding-left:26px;margin:0 0 16px}
"""


def to_html(entries, path, title="文本导出合集"):
    def inline(s):
        e = htmllib.escape(s)
        e = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", e)
        e = re.sub(r"`(.+?)`", r"<code>\1</code>", e)
        return e

    def body(text):
        out, lst = [], None
        for kind, t in _md_lines(text):
            if kind == "blank":
                if lst:
                    out.append("</%s>" % lst)
                    lst = None
                continue
            if kind.startswith("h"):
                if lst:
                    out.append("</%s>" % lst)
                    lst = None
                lv = min(int(kind[1]) + 2, 5)
                out.append("<h%d>%s</h%d>" % (lv, inline(t), lv))
            elif kind == "li":
                if lst != "ul":
                    if lst:
                        out.append("</%s>" % lst)
                    out.append("<ul>")
                    lst = "ul"
                out.append("<li>%s</li>" % inline(t))
            elif kind == "quote":
                if lst:
                    out.append("</%s>" % lst)
                    lst = None
                out.append("<blockquote>%s</blockquote>" % inline(t))
            else:
                if lst:
                    out.append("</%s>" % lst)
                    lst = None
                out.append("<p>%s</p>" % inline(t))
        if lst:
            out.append("</%s>" % lst)
        return "\n".join(out)

    parts = [
        "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
        "<title>%s</title><style>%s</style></head><body><div class=\"wrap\">" % (
            htmllib.escape(title), _CSS),
        "<div class=\"cover\"><h1>%s</h1><p>共 %d 篇 · 文本数据库导出 · %s</p></div>" % (
            htmllib.escape(title), len(entries), "合集"),
    ]
    for e in entries:
        parts.append("<article><h2>%s</h2>" % htmllib.escape(e.get("title") or "未命名"))
        parts.append("<div class=\"meta\">%s　·　%s　·　%s 字</div>" % (
            (e.get("created_at") or "")[:10],
            htmllib.escape(e.get("platform") or e.get("source_type") or "本地"),
            e.get("word_count") or 0))
        at = _attr_text(e)
        if at:
            parts.append("<div class=\"meta\" style=\"border:0;color:#2e75b6;padding-bottom:0;margin-bottom:14px\">%s</div>" % htmllib.escape(at))
        parts.append("<div class=\"body\">%s</div></article>" % body(e.get("content") or ""))
    parts.append("</div></body></html>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    return path


def export_entries(entries, out_dir, base_name, fmt="docx", title=None):
    os.makedirs(out_dir, exist_ok=True)
    title = title or base_name
    safe = re.sub(r'[\\/:*?"<>|]+', "_", base_name)[:60]
    if fmt == "docx":
        path = os.path.join(out_dir, safe + ".docx")
        return to_docx(entries, path, title)
    if fmt == "md":
        path = os.path.join(out_dir, safe + ".md")
        return to_md(entries, path, title)
    if fmt == "txt":
        path = os.path.join(out_dir, safe + ".txt")
        return to_txt(entries, path, title)
    if fmt == "html":
        path = os.path.join(out_dir, safe + ".html")
        return to_html(entries, path, title)
    raise ValueError("不支持的导出格式：" + str(fmt))
