#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多类型文档读取：Word / PDF / 图片 OCR / Excel / PPT / 网页 / 常见文本。

全部基于随程序打包的 Python 环境（Pillow、PyMuPDF、python-docx、openpyxl、python-pptx），
图片 OCR 使用 Windows 系统自带的 Windows.Media.Ocr（无需额外安装，离线可用）。
"""
import os
import re
import io
import json
import base64
import zipfile
import tempfile
import subprocess
from html.parser import HTMLParser
from html import unescape

APP_DIR = os.path.dirname(os.path.abspath(__file__))
OCR_SCRIPT = os.path.join(APP_DIR, "ocr.ps1")
MAX_TEXT = 400000

TEXT_EXTS = {".txt", ".md", ".markdown", ".mdown", ".srt", ".vtt", ".ass",
             ".ssa", ".lrc", ".log", ".csv", ".json", ".yaml", ".yml",
             ".html", ".htm", ".xml", ".rtf"}
DOC_EXTS = {".docx", ".pdf", ".xlsx", ".pptx"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
ALL_EXTS = TEXT_EXTS | DOC_EXTS | IMAGE_EXTS | {".doc", ".ppt", ".xls"}


def _decode(raw):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def kind_of(name):
    ext = os.path.splitext(name or "")[1].lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext == ".pdf":
        return "pdf"
    if ext in (".docx", ".doc"):
        return "word"
    if ext in (".xlsx", ".xls"):
        return "excel"
    if ext in (".pptx", ".ppt"):
        return "ppt"
    if ext in (".md", ".markdown", ".mdown"):
        return "markdown"
    return "text"


# ---------------------------------------------------------------- 网页
class _PageText(HTMLParser):
    _SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form", "iframe"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.title = ""
        self.in_title = False
        self.parts = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg", "iframe"):
            self.skip += 1
        if tag == "title":
            self.in_title = True
        if tag in ("p", "div", "section", "article", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg", "iframe") and self.skip:
            self.skip -= 1
        if tag == "title":
            self.in_title = False
        if tag in ("p", "div", "section", "article", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr"):
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.skip:
            return
        t = data.strip()
        if t:
            self.parts.append(t + ("\n" if len(t) > 24 else " "))


def html_to_text(html, title=""):
    p = _PageText()
    try:
        p.feed(html or "")
    except Exception:
        pass
    text = "".join(p.parts)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return (p.title.strip() or title), text[:MAX_TEXT]


def fetch_web(url):
    """抓取网页正文。返回 {url,title,text}。"""
    import urllib.request
    u = (url or "").strip()
    if not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    req = urllib.request.Request(u, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read(6 * 1024 * 1024)
        header_enc = r.headers.get_content_charset()
    html = None
    if header_enc:
        try:
            html = raw.decode(header_enc, errors="replace")
        except Exception:
            html = None
    if html is None:
        html = _decode(raw)
    m = re.search(r'charset=["\']?\s*([\w-]+)', html[:4000], re.I)
    if m and header_enc is None:
        try:
            html = raw.decode(m.group(1), errors="replace")
        except Exception:
            pass
    title, text = html_to_text(html)
    if len(text) < 40:
        # 有些站点正文在 JSON / 脚本里，退化为压缩脚本里的中文
        text2 = re.sub(r"<[^>]+>", " ", html)
        text2 = re.sub(r"\s+", " ", unescape(text2)).strip()
        if len(text2) > len(text):
            text = text2[:MAX_TEXT]
    if len(text) < 20:
        raise ValueError("网页正文过短或需要登录，无法抓取（可用浏览器另存为后再导入）")
    return {"url": u, "title": (title or u)[:120], "text": text}


# ---------------------------------------------------------------- 图片 OCR
def _clean_ocr(t):
    t = t or ""
    # Windows OCR 会在汉字之间插空格，去掉
    t = re.sub(r"(?<=[\u4e00-\u9fff\uff00-\uffef])\s+(?=[\u4e00-\u9fff\uff00-\uffef])", "", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[A-Za-z0-9])", "", t)
    t = re.sub(r"(?<=[A-Za-z0-9])\s+(?=[\u4e00-\u9fff])", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = t.replace("\r", "")
    return t.strip()


def ocr_image(path):
    """Windows 自带 OCR；返回识别的文字（可能为空）。"""
    if not os.path.isfile(OCR_SCRIPT):
        return ""
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", OCR_SCRIPT, "-Path", path],
            capture_output=True, timeout=120)
        out = proc.stdout.decode("utf-8", errors="replace") or proc.stdout.decode("gb18030", errors="replace")
        if "__NO_ENGINE__" in out:
            return ""
        return _clean_ocr(out)
    except Exception as e:  # noqa: BLE001
        print("[ocr] 失败:", e)
        return ""


def _ocr_pdf_page(page, idx):
    try:
        import fitz  # PyMuPDF
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        fd, tmp = tempfile.mkstemp(suffix=".png", prefix="zpocr_")
        os.close(fd)
        try:
            pix.save(tmp)
            return ocr_image(tmp)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    except Exception as e:  # noqa: BLE001
        print("[ocr] pdf 页失败:", idx, e)
        return ""


# ---------------------------------------------------------------- 各类文档
def _docx(data_or_path):
    import zipfile
    import xml.etree.ElementTree as ET
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    if isinstance(data_or_path, (bytes, bytearray)):
        z = zipfile.ZipFile(io.BytesIO(data_or_path))
    else:
        z = zipfile.ZipFile(data_or_path)
    with z:
        xml = z.read("word/document.xml")
    root = ET.fromstring(xml)
    body = root.find(W + "body") or root
    lines = []
    for p in body.iter(W + "p"):
        buf = []
        for node in p.iter():
            if node.tag == W + "t" and node.text:
                buf.append(node.text)
            elif node.tag == W + "tab":
                buf.append("\t")
            elif node.tag in (W + "br", W + "cr"):
                buf.append("\n")
        line = "".join(buf).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _pdf_bytes(data=None, path=None):
    import fitz
    doc = fitz.open(path) if path else fitz.open(stream=data, filetype="pdf")
    parts = []
    try:
        for i, page in enumerate(doc):
            if i >= 400:
                break
            t = page.get_text("text") or ""
            if len(t.strip()) < 15 and i < 40:
                t = _ocr_pdf_page(page, i)
            parts.append(t.strip())
    finally:
        doc.close()
    return "\n\n".join(p for p in parts if p)


def _xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    try:
        for ws in wb.worksheets:
            out.append("## " + ws.title)
            for row in ws.iter_rows(values_only=True):
                cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if cells:
                    out.append(" | ".join(cells))
    finally:
        wb.close()
    return "\n".join(out)


def _pptx(path):
    from pptx import Presentation
    prs = Presentation(path)
    out = []
    for i, slide in enumerate(prs.slides, 1):
        out.append("## 第%d页" % i)
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = "\n".join(p.text for p in shape.text_frame.paragraphs if p.text.strip())
                if t.strip():
                    out.append(t.strip())
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    out.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(out)


def _rtf_strip(t):
    t = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes.fromhex(m.group(1)).decode("gb18030", "ignore"), t)
    t = re.sub(r"\\[A-Za-z]+-?\d* ?", "\n", t)
    t = re.sub(r"[{}]", "", t)
    return re.sub(r"\n{3,}", "\n\n", t)


def extract_bytes(name, data):
    """从文件名字 + 字节读出纯文字。返回 {text, kind, pages?, images?} 或抛 ValueError。"""
    ext = os.path.splitext(name or "")[1].lower()
    if not data:
        raise ValueError("文件为空")
    if ext in (".txt", ".md", ".markdown", ".mdown", ".srt", ".vtt", ".ass",
               ".ssa", ".lrc", ".log", ".csv", ".json", ".yaml", ".yml", ".xml"):
        return {"text": _decode(data)[:MAX_TEXT], "kind": "text"}
    if ext in (".html", ".htm"):
        title, text = html_to_text(_decode(data))
        return {"text": text, "kind": "web", "title": title}
    if ext == ".rtf":
        return {"text": _rtf_strip(_decode(data))[:MAX_TEXT], "kind": "text"}
    if ext == ".docx":
        return {"text": _docx(data)[:MAX_TEXT], "kind": "word"}
    if ext == ".pdf":
        return {"text": _pdf_bytes(data=data)[:MAX_TEXT], "kind": "pdf"}
    if ext in (".xlsx", ".xls"):
        fd, tmp = tempfile.mkstemp(suffix=ext)
        os.close(fd)
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            return {"text": _xlsx(tmp)[:MAX_TEXT], "kind": "excel"}
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    if ext == ".pptx":
        fd, tmp = tempfile.mkstemp(suffix=".pptx")
        os.close(fd)
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            return {"text": _pptx(tmp)[:MAX_TEXT], "kind": "ppt"}
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    if ext in IMAGE_EXTS:
        fd, tmp = tempfile.mkstemp(suffix=ext)
        os.close(fd)
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            text = ocr_image(tmp)
            return {"text": text[:MAX_TEXT], "kind": "image", "ocr": True}
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    raise ValueError("暂不支持的文件类型：%s" % (ext or "无扩展名"))


def extract_path(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".docx", ".pdf", ".xlsx", ".pptx"):
        if ext == ".pdf":
            return {"text": _pdf_bytes(path=path)[:MAX_TEXT], "kind": "pdf"}
        if ext == ".docx":
            return {"text": _docx(path)[:MAX_TEXT], "kind": "word"}
        if ext == ".xlsx":
            return {"text": _xlsx(path)[:MAX_TEXT], "kind": "excel"}
        return {"text": _pptx(path)[:MAX_TEXT], "kind": "ppt"}
    if ext in IMAGE_EXTS:
        return {"text": ocr_image(path)[:MAX_TEXT], "kind": "image", "ocr": True}
    if ext in (".html", ".htm"):
        with open(path, "rb") as f:
            title, text = html_to_text(_decode(f.read()))
        return {"text": text, "kind": "web", "title": title}
    if ext == ".rtf":
        with open(path, "rb") as f:
            return {"text": _rtf_strip(_decode(f.read()))[:MAX_TEXT], "kind": "text"}
    with open(path, "rb") as f:
        return {"text": _decode(f.read())[:MAX_TEXT], "kind": kind_of(path)}


# 兼容 scanner.py 的 read_content(path) 约定
def read_content(path):
    r = extract_path(path)
    return r.get("text", ""), None
