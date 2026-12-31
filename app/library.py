#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文本数据库 · 文件库（产出库）+ 整库备份 / 恢复。

文件库放在程序目录旁边（与 文本数据库.exe 同级）：<程序目录>\\文件库\\

- 所有导出产出一律按类型落到对应子目录，不再散落在 data\\exports；
- 07_备份 存放整库 zip（数据库 + Obsidian 库 + 配置 + 可选媒体），可直接还原；
- 08_导入 用于放置外部素材，随后在「文件工作台」里扫描导入。
"""
import datetime
import json
import os
import shutil
import sqlite3
import zipfile

import db

LIB_NAME = "文件库"
APP_NAME = "助跑AI 文本知识库"


def _app_version():
    """版本号统一从 config.json 读取，避免各处写死后与主版本漂移。"""
    try:
        return db.load_config().get("version") or "1.0.0"
    except Exception:  # noqa: BLE001
        return "1.0.0"

# (目录名, 说明)
SUBDIRS = [
    ("01_文本导出", "单篇 / 多篇导出：docx、pdf、md、txt、html"),
    ("02_知识架构", "Obsidian 库、思维导图、节点导出"),
    ("03_组合工坊", "2~4 篇组合成稿"),
    ("04_思维风暴", "风暴拓展稿与角度笔记"),
    ("05_平台脚本", "小红书 / 抖音 / B站 / YouTube / 推特"),
    ("06_转写文稿", "视频转写与清洗后文稿"),
    ("07_备份", "整库备份 zip，可原地还原"),
    ("08_导入", "待导入素材：把文件放这里再去扫描"),
    ("09_自由模板", "自由模板 / 自定义技能整理出的成品"),
]

DEFAULT_DIR = SUBDIRS[0][0]

KIND_DIRS = {
    "text": "01_文本导出", "export": "01_文本导出", "文本导出": "01_文本导出",
    "knowledge": "02_知识架构", "vault": "02_知识架构", "知识架构": "02_知识架构",
    "mindmap": "02_知识架构", "导图": "02_知识架构",
    "combine": "03_组合工坊", "组合工坊": "03_组合工坊", "组合": "03_组合工坊",
    "storm": "04_思维风暴", "思维风暴": "04_思维风暴", "风暴": "04_思维风暴",
    "platform": "05_平台脚本", "平台脚本": "05_平台脚本", "平台": "05_平台脚本",
    "transcribe": "06_转写文稿", "转写文稿": "06_转写文稿", "转写": "06_转写文稿",
    "backup": "07_备份", "备份": "07_备份",
    "import": "08_导入", "导入": "08_导入",
    "skill": "09_自由模板", "skills": "09_自由模板", "自由模板": "09_自由模板",
}

TEXT_EXT = {".md", ".txt", ".json", ".csv", ".html"}


def _cfg():
    try:
        return db.load_config()
    except Exception:
        return {}


def root():
    """文件库根目录（可在 config.json 的 library.dir 改到别处）。"""
    p = ((_cfg().get("library") or {}).get("dir") or "").strip()
    p = p or os.environ.get("ZP_LIB_DIR") or os.path.join(db.BASE_DIR, LIB_NAME)
    return os.path.abspath(p)


def ensure():
    r = root()
    os.makedirs(r, exist_ok=True)
    for name, _desc in SUBDIRS:
        os.makedirs(os.path.join(r, name), exist_ok=True)
    return r


def vault_dir():
    """Obsidian 兼容库（知识架构的镜像产物）所在目录。"""
    d = os.path.join(ensure(), "02_知识架构", "Obsidian库")
    os.makedirs(d, exist_ok=True)
    return d


def dir_for(kind):
    r = ensure()
    name = KIND_DIRS.get(str(kind or "").strip(), DEFAULT_DIR)
    d = os.path.join(r, name)
    os.makedirs(d, exist_ok=True)
    return d


def _stamp(sep="_"):
    return datetime.datetime.now().strftime("%Y-%m-%d" + sep + "%H%M%S")


def _unique(path):
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    i = 2
    while os.path.exists("%s-%d%s" % (stem, i, ext)):
        i += 1
    return "%s-%d%s" % (stem, i, ext)


def save_bytes(kind, filename, data):
    d = dir_for(kind)
    name = os.path.basename(str(filename or "").strip()) or ("导出_" + _stamp() + ".md")
    path = _unique(os.path.join(d, name))
    with open(path, "wb") as f:
        f.write(data)
    return {"path": path, "name": os.path.basename(path), "dir": d, "size": len(data)}


def save_text(kind, filename, text):
    return save_bytes(kind, filename, (text or "").encode("utf-8"))


def resolve(rel):
    """把文件库内的相对路径解析为绝对路径（越界一律拒绝）。"""
    r = root()
    p = os.path.abspath(os.path.join(r, str(rel or "").replace("/", os.sep)))
    if p != r and not p.startswith(r + os.sep):
        raise ValueError("路径不在文件库内")
    return p


def _file_row(path, base):
    st = os.stat(path)
    return {
        "name": os.path.basename(path),
        "rel": os.path.relpath(path, base).replace(os.sep, "/"),
        "size": st.st_size,
        "mtime": int(st.st_mtime),
        "ext": os.path.splitext(path)[1].lower(),
        "previewable": os.path.splitext(path)[1].lower() in TEXT_EXT,
    }


def info():
    r = ensure()
    folders = []
    total_files = 0
    total_size = 0
    for name, desc in SUBDIRS:
        d = os.path.join(r, name)
        files = []
        for base, _dirs, names in os.walk(d):
            for fn in names:
                files.append(_file_row(os.path.join(base, fn), r))
        files.sort(key=lambda f: f["mtime"], reverse=True)
        size = sum(f["size"] for f in files)
        total_files += len(files)
        total_size += size
        folders.append({"name": name, "desc": desc, "path": d, "count": len(files),
                        "size": size, "files": files})
    return {"root": r, "app": APP_NAME, "version": _app_version(),
            "folders": folders, "files": total_files, "size": total_size,
            "backups": list_backups()}


# ---------------------------------------------------------------- 备份 / 恢复
def list_backups():
    d = os.path.join(ensure(), "07_备份")
    out = []
    for entry in os.listdir(d):
        if not entry.lower().endswith(".zip"):
            continue
        p = os.path.join(d, entry)
        st = os.stat(p)
        out.append({"name": entry, "path": p, "size": st.st_size, "mtime": int(st.st_mtime)})
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out


def _db_snapshot(dest):
    """用 SQLite 在线备份复制出一致性快照（不打断正在运行的服务）。"""
    src = sqlite3.connect(db.DB_PATH)
    try:
        src.execute("PRAGMA wal_checkpoint(FULL)")
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return dest


def _add_tree(zf, src_dir, arc_prefix):
    n = 0
    for base, _dirs, files in os.walk(src_dir):
        for fn in files:
            p = os.path.join(base, fn)
            rel = os.path.relpath(p, src_dir).replace(os.sep, "/")
            zf.write(p, arc_prefix.rstrip("/") + "/" + rel, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
            n += 1
    return n


def backup(include_media=False, note=""):
    """整库备份成一个 zip，落到 文件库\\07_备份。返回备份信息。"""
    r = ensure()
    d = os.path.join(r, "07_备份")
    os.makedirs(d, exist_ok=True)
    name = "文本数据库备份_%s.zip" % _stamp()
    path = _unique(os.path.join(d, name))
    tmp = os.path.join(db.DATA_DIR, "_backup_snapshot.sqlite")
    if os.path.exists(tmp):
        os.remove(tmp)
    try:
        _db_snapshot(tmp)
        counts = {}
        c = sqlite3.connect(tmp)
        c.row_factory = sqlite3.Row
        try:
            for t in ("entries", "entry_versions", "categories", "kn_nodes", "kn_links", "media_jobs"):
                try:
                    counts[t] = c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
                except sqlite3.Error:
                    counts[t] = 0
            total_chars = 0
            try:
                total_chars = c.execute("SELECT COALESCE(SUM(word_count),0) FROM entries").fetchone()[0]
            except sqlite3.Error:
                pass
        finally:
            c.close()

        manifest = {
            "app": APP_NAME, "version": _app_version(),
            "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "counts": counts, "words": total_chars,
            "include_media": bool(include_media), "note": note or "",
        }
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
            zf.write(tmp, "data/knowledge.sqlite", compress_type=zipfile.ZIP_DEFLATED, compresslevel=1)
            cfg = os.path.join(db.APP_DIR, "config.json")
            if os.path.exists(cfg):
                zf.write(cfg, "app/config.json")
            for label, vault in (("vault", vault_dir()), ("legacy_vault", os.path.join(db.DATA_DIR, "vault"))):
                if os.path.isdir(vault) and os.listdir(vault):
                    manifest[label + "_files"] = _add_tree(zf, vault, "assets/" + label)
            if include_media:
                for sub in ("media", "transcripts"):
                    p = os.path.join(db.DATA_DIR, sub)
                    if os.path.isdir(p):
                        manifest["%s_files" % sub] = _add_tree(zf, p, "data/" + sub)
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    st = os.stat(path)
    return {"path": path, "name": os.path.basename(path), "size": st.st_size,
            "counts": counts, "words": total_chars, "include_media": bool(include_media)}


def restore(zip_path, restore_vault=True):
    """从备份 zip 原地还原数据库（先自动留一份恢复前快照）。"""
    path = str(zip_path or "").strip()
    if not path or not os.path.isfile(path):
        raise ValueError("备份文件不存在：%s" % path)
    if not zipfile.is_zipfile(path):
        raise ValueError("不是有效的备份 zip")

    tmp_dir = os.path.join(db.DATA_DIR, "_restore_tmp")
    if os.path.isdir(tmp_dir):
        shutil.rmtree(tmp_dir, ignore_errors=True)
    os.makedirs(tmp_dir, exist_ok=True)
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            if "data/knowledge.sqlite" not in names:
                raise ValueError("备份里没有 data/knowledge.sqlite，无法恢复")
            manifest = {}
            if "manifest.json" in names:
                try:
                    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                except Exception:
                    manifest = {}
            zf.extract("data/knowledge.sqlite", tmp_dir)
            new_db = os.path.join(tmp_dir, "data", "knowledge.sqlite")
            if not os.path.isfile(new_db) or os.path.getsize(new_db) == 0:
                raise ValueError("备份内的数据库为空")

            # 1) 恢复前快照
            safety_dir = os.path.join(ensure(), "07_备份")
            safety = _unique(os.path.join(safety_dir, "自动备份_恢复前_%s.zip" % _stamp()))
            _db_snapshot(os.path.join(db.DATA_DIR, "_safety.sqlite"))
            # 安全备份用不压缩存储：快、且只是临时保险，用户可在 07_备份 里自行转换
            with zipfile.ZipFile(safety, "w", zipfile.ZIP_STORED) as zf2:
                zf2.write(os.path.join(db.DATA_DIR, "_safety.sqlite"), "data/knowledge.sqlite")
            os.remove(os.path.join(db.DATA_DIR, "_safety.sqlite"))

            # 2) 用 SQLite 在线备份把新库覆盖进当前库（不替换文件，避让 WAL 占用）
            src = sqlite3.connect(new_db)
            try:
                dst = db.get_conn()
                try:
                    src.backup(dst)
                    dst.commit()
                    dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                finally:
                    dst.close()
            finally:
                src.close()

            # 3) 可选还原 Obsidian 库（知识架构镜像）
            vault_files = 0
            src = None
            dst = None
            if restore_vault and any(n.startswith("assets/vault/") for n in names):
                zf.extractall(tmp_dir, members=[n for n in names if n.startswith("assets/vault/")])
                src = os.path.join(tmp_dir, "assets", "vault")
                dst = vault_dir()
            elif restore_vault and "data/vault/README.md" in names:
                zf.extractall(tmp_dir, members=[n for n in names if n.startswith("data/vault/")])
                src = os.path.join(tmp_dir, "data", "vault")
                dst = os.path.join(db.DATA_DIR, "vault")
            if src and os.path.isdir(src):
                shutil.rmtree(dst, ignore_errors=True)
                shutil.copytree(src, dst)
                vault_files = sum(len(fs) for _b, _d, fs in os.walk(dst))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    db.init_db()
    c = db.get_conn()
    try:
        stats = {
            "entries": c.execute("SELECT COUNT(*) FROM entries").fetchone()[0],
            "categories": c.execute("SELECT COUNT(*) FROM categories").fetchone()[0],
            "kn_nodes": c.execute("SELECT COUNT(*) FROM kn_nodes").fetchone()[0],
        }
    finally:
        c.close()
    return {"ok": True, "from": path, "safety": safety, "stats": stats,
            "vault_files": vault_files, "manifest": manifest}
