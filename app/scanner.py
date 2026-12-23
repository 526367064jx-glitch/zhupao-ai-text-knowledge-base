# -*- coding: utf-8 -*-
"""文件穿透扫描：递归扫描任意文件夹里的文本类文件，导入为条目。

支持：txt / md / markdown / 各类字幕(srt vtt ass ssa lrc) /
docx(纯文本提取) / log / csv / json / yaml / html。
不依赖第三方库，docx 用 zipfile + xml 直接解析。
"""
import os
import re
import zipfile
import hashlib
import xml.etree.ElementTree as ET

TEXT_EXTS = {".txt", ".md", ".markdown", ".mdown", ".srt", ".vtt", ".ass",
             ".ssa", ".lrc", ".log", ".csv", ".json", ".yaml", ".yml",
             ".html", ".htm", ".rtf"}
DOCX_EXTS = {".docx"}
EXTRA_EXTS = {".pdf", ".xlsx", ".pptx", ".png", ".jpg", ".jpeg",
              ".bmp", ".webp", ".tif", ".tiff"}
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "$RECYCLE.BIN",
             "System Volume Information", "edge-profile", ".venv", "venv",
             "AppData", "site-packages", "models"}
MAX_SIZE = 30 * 1024 * 1024  # 30MB 上限


def file_kind(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in DOCX_EXTS:
        return "docx"
    if ext == ".pdf":
        return "pdf"
    if ext in {".xlsx", ".xls"}:
        return "excel"
    if ext in {".pptx", ".ppt"}:
        return "ppt"
    if ext in {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}:
        return "image"
    if ext == ".doc":
        return "word"
    if ext in {".srt", ".vtt", ".ass", ".ssa", ".lrc"}:
        return "subtitle"
    if ext in {".md", ".markdown", ".mdown"}:
        return "markdown"
    return "text"


def scan_folder(root, max_files=2000):
    """递归扫描，返回文件信息列表（不读内容）。"""
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise ValueError("文件夹不存在：" + root)
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            path = os.path.join(dirpath, name)
            ext = os.path.splitext(name)[1].lower()
            if ext not in TEXT_EXTS and ext not in DOCX_EXTS and ext not in EXTRA_EXTS:
                continue
            try:
                st = os.stat(path)
            except OSError:
                continue
            if st.st_size > MAX_SIZE or st.st_size == 0:
                continue
            out.append({
                "path": path,
                "name": name,
                "folder": os.path.relpath(dirpath, root) if dirpath != root else "",
                "ext": ext,
                "kind": file_kind(path),
                "size": st.st_size,
                "mtime": int(st.st_mtime),
            })
            if len(out) >= max_files:
                return out
    return out


def _decode(raw):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", errors="replace")


_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_content(path):
    """提取 docx 正文段落与图片清单。返回 (text, images)。images=[{name,size}]"""
    imgs = []
    text_parts = []
    try:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.startswith("word/media/"):
                    imgs.append({"name": os.path.basename(n),
                                 "size": z.getinfo(n).file_size})
            xml = z.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile, OSError) as e:
        raise ValueError("无法读取 docx：%s" % e)
    root = ET.fromstring(xml)
    body = root.find(_W_NS + "body")
    if body is None:
        body = root
    for p in body.iter(_W_NS + "p"):
        buf = []
        for node in p.iter():
            if node.tag == _W_NS + "t" and node.text:
                buf.append(node.text)
            elif node.tag == _W_NS + "tab":
                buf.append("\t")
            elif node.tag in (_W_NS + "br", _W_NS + "cr"):
                buf.append("\n")
        line = "".join(buf).strip()
        text_parts.append(line)
    return "\n".join(text_parts), imgs


def docx_image_bytes(path, name):
    with zipfile.ZipFile(path) as z:
        return z.read("word/media/" + name)


def read_content(path):
    """统一读取：返回 (text, images|None)。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in DOCX_EXTS:
        text, imgs = docx_content(path)
        return text, imgs
    if ext in EXTRA_EXTS:
        try:
            import documents
            res = documents.extract_path(path)
            return (res.get("text") or ""), None
        except Exception as e:  # noqa: BLE001
            raise ValueError("%s（%s）" % (e, os.path.basename(path)))
    with open(path, "rb") as f:
        return _decode(f.read()), None


def text_hash(text):
    norm = re.sub(r"\s+", "", text or "")
    return hashlib.md5(norm.encode("utf-8")).hexdigest()


def guess_entry_title(path, text):
    base = os.path.splitext(os.path.basename(path))[0]
    if file_kind(path) == "markdown":
        m = re.search(r"(?m)^#\s+(.{1,60})\s*$", text)
        if m:
            return m.group(1).strip()
    m = re.search(r"^(.{4,60})[，。！？\n]", text.strip())
    if m and not base.strip("_-0123456789"):
        return m.group(1).strip()
    return base
