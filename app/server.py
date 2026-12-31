#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文本数据库 · 后端服务（纯标准库，无第三方依赖）。

启动： app/speech/python.exe app/server.py   （或由 启动文本数据库.bat 调起）
默认 http://127.0.0.1:8765
"""
import os
import sys
import json
import re
import time
import base64
import datetime
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(APP_DIR)
WEB_DIR = os.path.join(APP_DIR, "web")
sys.path.insert(0, APP_DIR)

import db  # noqa: E402
import textlib  # noqa: E402
import llm  # noqa: E402
import media  # noqa: E402
import scanner  # noqa: E402
import exporter  # noqa: E402
import attrib  # noqa: E402
import mas  # noqa: E402
import kn  # noqa: E402
import graph  # noqa: E402
import library  # noqa: E402
import documents  # noqa: E402
import diagram  # noqa: E402
import aikb  # noqa: E402
import assetpack  # noqa: E402
import knowtree  # noqa: E402
import aiagent  # noqa: E402
import synthesizer  # noqa: E402
import categorizer  # noqa: E402
import dedup_text  # noqa: E402

HOST = "127.0.0.1"
PORT = 8765

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".m4a": "audio/mp4",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}


DOWNLOAD_TYPES = {
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".zip": "application/zip",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def conn():
    return db.get_conn()


# ---------------------------------------------------------------- helpers
def _pick(d, *keys, default=None):
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def build_orgchart(c):
    tree = db.category_tree(c)
    entries = db.list_entries(c, limit=5000, brief=True)
    by_cat = {}
    for e in entries:
        by_cat.setdefault(e["category_id"], []).append(e)
    uncat = by_cat.pop(None, [])

    def cat_node(node):
        kids = [cat_node(ch) for ch in node["children"]]
        for e in sorted(by_cat.get(node["id"], []), key=lambda x: x["created_at"]):
            kids.append({
                "type": "entry", "id": e["id"], "name": e["title"],
                "created_at": e["created_at"], "word_count": e["word_count"],
                "source_type": e["source_type"], "is_derived": e["is_derived"],
                "children": [],
            })
        return {
            "type": "category", "id": node["id"], "name": node["name"],
            "description": node.get("description", ""), "count": node.get("count", 0),
            "children": kids,
        }

    roots = [cat_node(n) for n in tree]
    if uncat:
        roots.append({
            "type": "category", "id": None, "name": "未分类", "count": len(uncat),
            "children": [{"type": "entry", "id": e["id"], "name": e["title"],
                          "created_at": e["created_at"], "word_count": e["word_count"],
                          "source_type": e["source_type"], "is_derived": e["is_derived"],
                          "children": []} for e in sorted(uncat, key=lambda x: x["created_at"])],
        })
    total = len(entries)
    return {"type": "root", "name": f"文本知识库（{total} 篇）", "count": total, "children": roots}


# ---------------------------------------------------------------- API handlers
def api_health(c, body, q):
    cfg = db.get_settings(c)
    return {
        "ok": True, "app": cfg.get("app_name", "助跑AI 文本知识库"), "version": cfg.get("version", "1.0.0"),
        "fts": bool(db._FTS_OK), "llm": {"configured": llm.is_configured(cfg)},
        "engines": media.engines_status(cfg), "time": db.now_iso(),
    }


def api_stats(c, body, q):
    return db.stats(c)


def api_entries_list(c, body, q):
    brief = str(q.get("brief", [""])[0]).lower() in ("1", "true", "yes", "on")
    cat = q.get("category_id", [None])[0]
    uncategorized = cat == "none"
    if cat is not None and not uncategorized:
        try:
            cat = int(cat)
        except Exception:
            cat = None
    src = q.get("source_type", [None])[0]
    qtext = q.get("q", [None])[0]
    try:
        limit = int(q.get("limit", ["500"])[0])
    except (TypeError, ValueError):
        limit = 500
    limit = max(1, min(limit, 20000))
    return {"entries": db.list_entries(c, category_id=cat, q=qtext, source_type=src,
                                       limit=limit, uncategorized=uncategorized, brief=brief)}


def _media_public(rows):
    """给媒体行补上可直接访问的地址（/media/...）。"""
    root = os.path.normpath(os.path.join(db.DATA_DIR, "media"))
    out = []
    for r in rows or []:
        p = r.get("local_path") or ""
        ok = bool(p and os.path.isfile(p))
        fp = os.path.normpath(p) if p else ""
        rel = ""
        inside = bool(ok and (fp == root or fp.startswith(root + os.sep)))
        if inside:
            rel = "/media/" + os.path.relpath(fp, root).replace(os.sep, "/")
        r["exists"] = inside
        r["url_local"] = rel
        out.append(r)
    return out


def api_entry_get(c, body, q, entry_id):
    e = db.get_entry(c, entry_id)
    if not e:
        return None
    e["media"] = _media_public(e.get("media"))
    st = db.latest_structure(c, entry_id)
    e["mindmap"] = st["data"] if st else None
    e["speakers_table"] = db.entry_speakers(c, entry_id)
    return e


def api_entry_speakers(c, body, q, entry_id):
    """人工核对说话人：body {speakers:[{name,role}], attribution, manual:bool}"""
    e = db.get_entry(c, entry_id)
    if not e:
        return None
    if body.get("redetect"):
        cfg = db.get_settings(c)
        at = _attrib_for(e.get("content", ""), e.get("title", ""), cfg,
                         use_ai=bool(_pick(body, "use_ai", default=True)))
        prev = e.get("speakers") or []
        kept = [dict(s, manual=True) for s in prev if s.get("manual")]
        has_manual = bool(kept)
        attr = e.get("attribution", "") if has_manual else at.get("attribution", "")
        # 人工核对过的人优先保留，其余用新识别结果补上
        by = {s["name"]: dict(s) for s in kept}
        for s in at.get("speakers", []):
            if s.get("name") and s["name"] not in by:
                by[s["name"]] = dict(s)
        merged = list(by.values())
        db.update_entry(c, entry_id, attribution=attr, speakers=merged, note="重新识别说话人")
        db.set_speakers(c, entry_id, merged, attr, source="auto", keep_manual=False)
        return {"speakers": db.entry_speakers(c, entry_id),
                "attribution": attr, "mode": at.get("mode", "rules")}
    manual = _pick(body, "speakers", default=None)
    attribution = _pick(body, "attribution", default=None)
    if manual is not None or attribution is not None:
        merged = attrib.merge_manual(e.get("speakers") or [], manual or [])
        attr = e.get("attribution", "") if attribution is None else attribution
        db.update_entry(c, entry_id, attribution=attr, speakers=merged, note="核对说话人")
        db.set_speakers(c, entry_id, merged, attr, keep_manual=False)
    return {"speakers": db.entry_speakers(c, entry_id),
            "attribution": db.get_entry(c, entry_id).get("attribution", "")}


def api_speakers_list(c, body, q):
    kw = q.get("q", [None])[0]
    return {"speakers": db.list_speakers(c, kw, int(q.get("limit", ["200"])[0]))}


def api_speaker_entries(c, body, q):
    name = q.get("name", [""])[0] or _pick(body, "name", default="")
    if not name:
        raise ValueError("请提供人物名")
    return {"name": name, "entries": db.entries_by_speaker(c, name)}


def _attrib_for(text, title, cfg=None, use_ai=True):
    """识别说话人，失败返回空结构，从不阻断导入流程。"""
    try:
        cfg = cfg if cfg is not None else {}
        return attrib.detect(text, title, cfg, use_ai=use_ai and bool(cfg))
    except Exception as e:  # noqa: BLE001
        print("[attrib] 识别失败:", e)
        return {"speakers": [], "attribution": "", "mode": "rules"}


def api_entry_create(c, body, q):
    title = _pick(body, "title", default="")
    content = _pick(body, "content", default="")
    raw = _pick(body, "raw_content", default=content)
    if body.get("auto_clean") is not None and content:
        content_clean = textlib.clean_text(content)
    else:
        content_clean = content
    if not title:
        title = textlib.guess_title(content_clean or raw)
    summary = _pick(body, "summary", default="") or textlib.summarize(content_clean, 2)
    cfg = db.get_settings(c)
    at = _attrib_for(content_clean, title, cfg, use_ai=bool(_pick(body, "detect_speakers", default=True)))
    eid = db.create_entry(
        c, title=title, content=content_clean, raw_content=raw, summary=summary,
        source_type=_pick(body, "source_type", default="paste"),
        source_url=_pick(body, "source_url", default=""),
        author=_pick(body, "author", default=""),
        platform=_pick(body, "platform", default=""),
        category_id=_pick(body, "category_id", default=None),
        tags=_pick(body, "tags", default=[]),
        created_at=_pick(body, "created_at", default=None),
        attribution=at.get("attribution", ""),
        speakers=at.get("speakers", []),
    )
    try:
        db.set_speakers(c, eid, at.get("speakers", []), at.get("attribution", ""))
    except Exception:
        pass
    # 自动生成并保存一份思维导图
    try:
        tree = textlib.build_mindmap(content_clean, title)
        db.save_structure(c, eid, "entry", "mindmap", tree)
    except Exception:
        pass
    return db.get_entry(c, eid)


def api_entry_update(c, body, q, entry_id):
    ver = db.update_entry(
        c, entry_id,
        title=body.get("title"), content=body.get("content"), summary=body.get("summary"),
        note=_pick(body, "note", default="编辑"),
        category_id=body.get("category_id", "__keep__"),
        tags=body.get("tags"),
    )
    if ver is None:
        return None
    return db.get_entry(c, entry_id)


def api_entry_delete(c, body, q, entry_id):
    db.delete_entry(c, entry_id)
    return {"deleted": entry_id}


def api_entry_versions(c, body, q, entry_id):
    rows = [dict(r) for r in c.execute(
        "SELECT version,title,content,summary,note,created_at FROM entry_versions WHERE entry_id=? ORDER BY version DESC",
        (entry_id,))]
    return {"versions": rows}


def api_entry_restore(c, body, q, entry_id):
    v = int(body.get("version"))
    db.restore_version(c, entry_id, v)
    return db.get_entry(c, entry_id)


def api_categories(c, body, q):
    flat = db.list_categories(c)
    # 未分类是真实存在的一堆内容，必须可见可筛，否则「全部内容」计数和列表对不上
    flat.append({"id": "none", "name": "未分类", "parent_id": None, "color": "#66788c",
                 "sort": 9999, "description": "还没有归类的条目", "count": db.uncategorized_count(c)})
    return {"tree": db.category_tree(c), "flat": flat}


def api_category_create(c, body, q):
    cid = db.create_category(c, _pick(body, "name", default="新分类"),
                             _pick(body, "parent_id", default=None),
                             _pick(body, "description", default=""),
                             _pick(body, "color", default=""))
    return {"id": cid}


def api_category_update(c, body, q, cid):
    ok = db.update_category(c, cid, name=body.get("name"),
                            parent_id=body.get("parent_id", "__keep__"),
                            description=body.get("description"),
                            color=body.get("color"), sort=body.get("sort"))
    return {"ok": ok}


def api_category_delete(c, body, q, cid):
    row = c.execute("SELECT id,parent_id FROM categories WHERE id=?", (cid,)).fetchone()
    if not row:
        raise ValueError("分类不存在")
    parent = row["parent_id"]
    moved_entries = c.execute("SELECT COUNT(*) FROM entries WHERE category_id=?", (cid,)).fetchone()[0]
    moved_cats = c.execute("SELECT COUNT(*) FROM categories WHERE parent_id=?", (cid,)).fetchone()[0]
    c.execute("UPDATE entries SET category_id=? WHERE category_id=?", (parent, cid))
    c.execute("UPDATE categories SET parent_id=? WHERE parent_id=?", (parent, cid))
    c.commit()
    db.delete_category(c, cid)
    return {"deleted": cid, "moved_entries": moved_entries, "moved_categories": moved_cats}


def api_tags(c, body, q):
    rows = [dict(r) for r in c.execute(
        "SELECT t.name, COUNT(et.entry_id) c FROM tags t LEFT JOIN entry_tags et ON et.tag_id=t.id GROUP BY t.id ORDER BY c DESC, t.name")]
    return {"tags": rows}


def api_orgchart(c, body, q):
    return build_orgchart(c)


def api_clean(c, body, q):
    text = _pick(body, "text", default="")
    mode = _pick(body, "mode", default="detalk")
    if mode == "legacy":
        cleaned = textlib.clean_text(text)
        return {"cleaned": cleaned, "before": db.count_words(text), "after": db.count_words(cleaned),
                "keywords": textlib.extract_keywords(cleaned, 12), "removed": {}, "structure": "text",
                "changed": cleaned.strip() != (text or "").strip()}
    r = textlib.detalk(text)
    return {"cleaned": r["cleaned"], "before": r["before_chars"], "after": r["after_chars"],
            "keywords": textlib.extract_keywords(r["cleaned"], 12), "removed": r["removed"],
            "structure": r["structure"], "changed": r["changed"]}


def api_mindmap(c, body, q):
    cfg = db.get_settings(c)
    entry = None
    if body.get("entry_id"):
        entry = db.get_entry(c, int(body["entry_id"]))
    text = _pick(body, "text", default=(entry or {}).get("content", ""))
    title = _pick(body, "title", default=(entry or {}).get("title", "") or textlib.guess_title(text))
    tree = None
    mode = "offline"
    if llm.is_configured(cfg):
        tree = llm.mindmap(cfg, text, title)
        if tree:
            mode = "ai"
    if not tree:
        tree = textlib.build_mindmap(text, title)
    md = textlib.reconstruct_from_mindmap(tree)
    if body.get("save") and entry:
        db.save_structure(c, entry["id"], "entry", "mindmap", tree)
    return {"tree": tree, "markdown": md, "stats": textlib.mindmap_stats(tree), "mode": mode}


def _chunks(seq, n=4):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _stitch(title, chunks, entries, style, platform):
    """分组合并：每组各自成稿，再收束成一篇——篇数不设上限。"""
    all_text = "\n".join(e.get("content", "") for e in entries)
    kws = textlib.extract_keywords(all_text, 12)
    topic = "、".join(kws[:5]) or "这些内容"
    out = ["# %s" % title, "", "> %s · %s · 由 %d 篇内容分 %d 组整合而成" % (style, platform, len(entries), len(chunks)),
           "", "## 一句话结论", "",
           "把这 %d 篇放在一起看，主线指向「%s」；真正稀缺的不是知道，而是把它排成可执行的顺序。" % (len(entries), topic), ""]
    for i, ch in enumerate(chunks, 1):
        lines = []
        for line in ch.splitlines():
            s = line.strip()
            if not s or s.startswith("> 说明") or s.startswith("# （") or s.startswith("# 组合"):
                continue
            if s.startswith("## "):
                lines.append("### " + s[3:])
            else:
                lines.append(line)
        out.append("## 第 %d 组" % i)
        out.append("")
        out.extend(lines)
        out.append("")
    out.append("## 收束：它们其实是同一个问题")
    out.append("")
    out.append("- **现象**：" + "；".join((e.get("title") or "")[:18] for e in entries[:4]) + " 各自讲了一个侧面。")
    out.append("- **机制**：决定结果的不是投入总量，而是对「%s」的理解深度与执行顺序。" % topic)
    out.append("- **动作**：先定标准，再选路径，最后用最小成本验证。")
    out.append("")
    out.append("## 可以马上做的三件事")
    out.append("1. 用一句自己的话把「%s」写成判断。" % topic)
    out.append("2. 找到这句判断能落地的第一个场景。")
    out.append("3. 一周只验证这一件事，别贪多。")
    out.append("")
    out.append("> 说明：离线整合稿，配置 AI 后会按你的口吻重写。")
    return "\n".join(out)


def api_combine(c, body, q):
    cfg = db.get_settings(c)
    ids = [int(x) for x in _pick(body, "entry_ids", default=[])][:200]
    if len(ids) < 2:
        raise ValueError("请至少选择 2 篇内容")
    entries = []
    for i in ids:
        e = db.get_entry(c, i)
        if e:
            entries.append(e)
    style = _pick(body, "style", default="深度长文")
    platform = _pick(body, "platform", default="通用")
    out = None
    mode = "offline"
    chunks = []
    if len(entries) > 4:
        for part in _chunks(entries, 4):
            piece = None
            if llm.is_configured(cfg):
                piece = llm.combine(cfg, part, style, platform)
            chunks.append(piece or textlib.combine_offline(part, style, platform))
        out = _stitch(_pick(body, "title", default="") or ("组合 %d 篇：%s" % (len(entries), entries[0]["title"][:16])),
                      chunks, entries, style, platform)
        mode = "ai" if all(x and llm.is_configured(cfg) for x in chunks) else "offline"
    else:
        if llm.is_configured(cfg):
            out = llm.combine(cfg, entries, style, platform)
            if out:
                mode = "ai"
        if not out:
            out = textlib.combine_offline(entries, style, platform)
    title = _pick(body, "title", default="") or ("组合：" + " × ".join(e["title"][:14] for e in entries[:3]))
    result = {"content": out, "mode": mode, "title": title, "sources": [
        {"id": e["id"], "title": e["title"]} for e in entries]}
    if body.get("save"):
        eid = db.create_entry(c, title=title, content=out, raw_content=out,
                              summary=textlib.summarize(out, 2), source_type="combine",
                              is_derived=1, origin="组合自：" + "；".join(e["title"] for e in entries),
                              category_id=_pick(body, "category_id", default=None),
                              tags=[f"组合{len(entries)}篇"])
        for e in entries:
            db.add_relation(c, e["id"], eid, "combine", {"style": style, "platform": platform})
        try:
            db.save_structure(c, eid, "entry", "mindmap", textlib.build_mindmap(out, title))
        except Exception:
            pass
        result["entry_id"] = eid
        result["entry"] = db.get_entry(c, eid)
    return result


def api_brainstorm(c, body, q):
    cfg = db.get_settings(c)
    entry = None
    if body.get("entry_id"):
        entry = db.get_entry(c, int(body["entry_id"]))
    ids = body.get("entry_ids") or []
    if ids and not entry and not (body.get("text") or "").strip():
        rows = [db.get_entry(c, int(i)) for i in ids]
        rows = [r for r in rows if r]
        if rows:
            body = dict(body,
                        text="\n\n".join("《%s》\n%s" % (r.get("title", ""), r.get("content", "")) for r in rows),
                        title=(body.get("title") or rows[0].get("title", "")))
    text = _pick(body, "text", default=(entry or {}).get("content", ""))
    title = _pick(body, "title", default=(entry or {}).get("title", "") or textlib.guess_title(text))
    base = entry or {"title": title, "content": text}
    offline = textlib.storm(base)
    result = {k: offline[k] for k in ("core", "topic", "keywords", "theses", "evidences",
                                      "boundaries", "actions", "quotes", "expand", "thin")}
    result["angles"] = offline["angles"]
    result["draft"] = offline["draft"]
    result["title"] = offline["title"]
    result["mode"] = "offline"
    if llm.is_configured(cfg):
        ai = llm.brainstorm(cfg, base)
        if ai:
            result["draft"] = ai
            result["mode"] = "ai"
    if body.get("save"):
        eid = db.create_entry(c, title="风暴：" + title, content=result["draft"], raw_content=result["draft"],
                              summary=textlib.summarize(result["draft"], 2), source_type="brainstorm",
                              is_derived=1, origin="思维风暴自：" + title,
                              category_id=_pick(body, "category_id", default=None),
                              tags=["思维风暴"])
        if entry:
            db.add_relation(c, entry["id"], eid, "brainstorm", {})
        result["entry_id"] = eid
    return result


def api_platform(c, body, q):
    cfg = db.get_settings(c)
    entry = None
    if body.get("entry_id"):
        entry = db.get_entry(c, int(body["entry_id"]))
    text = _pick(body, "text", default=(entry or {}).get("content", ""))
    title = _pick(body, "title", default=(entry or {}).get("title", "") or textlib.guess_title(text))
    platforms = _pick(body, "platforms", default=["小红书"])
    base = entry or {"title": title, "content": text}
    scripts = {}
    mode = "offline"
    for p in platforms:
        out = None
        if llm.is_configured(cfg):
            out = llm.platform_script(cfg, base, p)
            if out:
                mode = "ai"
        scripts[p] = out or textlib.platform_script_offline(base, p)
    return {"scripts": scripts, "mode": mode}


DEFAULT_FEATURES = {
    "combine_max": 24,
    "storm_deep": True,
    "autobuild_limit": 80,
    "autobuild_on_import": False,
    "open_browser": True,
    "graph_limit": 180,
    "auto_penetrate": True,
}
DEFAULT_EXPORTS = {
    "dir": "01_文本导出",
    "format": "md",
    "include_meta": True,
    "split_by_category": False,
    "graph_on_export": True,
}
DEFAULT_READER = {
    "theme": "day",
    "size": 17,
    "font": "system",
    "bg": "",
    "fg": "",
    "width": 760,
    "lineHeight": 1.9,
}
SETTINGS_SECTIONS = ("engines", "download", "features", "exports", "reader", "workspace")


def _with_defaults(cfg):
    cfg.setdefault("features", {})
    cfg.setdefault("exports", {})
    cfg.setdefault("workspace", {})
    cfg.setdefault("reader", {})
    for k, v in DEFAULT_FEATURES.items():
        cfg["features"].setdefault(k, v)
    for k, v in DEFAULT_EXPORTS.items():
        cfg["exports"].setdefault(k, v)
    for k, v in DEFAULT_READER.items():
        cfg["reader"].setdefault(k, v)
    return cfg


def api_settings_get(c, body, q):
    cfg = _with_defaults(db.get_settings(c))
    safe = json.loads(json.dumps(cfg))
    if safe.get("llm", {}).get("api_key"):
        k = safe["llm"]["api_key"]
        safe["llm"]["api_key_masked"] = k[:3] + "***" + k[-2:] if len(k) > 6 else "***"
        safe["llm"]["api_key"] = ""
    safe["llm_configured"] = llm.is_configured(cfg)
    safe["workspace"]["output_dir_effective"] = aikb.out_dir()
    return safe


def _apply_workspace(cfg=None):
    """把「存储位置」写进运行期：产出根目录留空则用软件目录下的 助跑AI_产出。"""
    cfg = cfg if cfg is not None else db.load_config()
    out = str((cfg.get("workspace") or {}).get("output_dir") or "").strip()
    try:
        aikb.set_out_dir(out or None)
    except Exception:
        pass


def api_settings_set(c, body, q):
    cfg = _with_defaults(db.load_config())
    if "llm" in body:
        llm_in = body["llm"] or {}
        for k in ("base_url", "model", "temperature"):
            if k in llm_in:
                cfg["llm"][k] = llm_in[k]
        if llm_in.get("api_key"):
            cfg["llm"]["api_key"] = llm_in["api_key"]
    for sec in SETTINGS_SECTIONS:
        if sec in body and isinstance(body[sec], dict):
            cfg.setdefault(sec, {})
            for k, v in body[sec].items():
                cfg[sec][k] = v
    db.save_config(cfg)
    _apply_workspace(cfg)
    return {"ok": True, "llm_configured": llm.is_configured(cfg),
            "engines": media.engines_status(cfg),
            "output_dir": aikb.out_dir()}


def api_engines(c, body, q):
    cfg = _with_defaults(db.get_settings(c))
    return {"engines": media.engines_status(cfg), "raw": cfg.get("engines", {}),
            "bundled": media.ENGINES_DIR}


def api_settings_test(c, body, q):
    cfg = db.get_settings(c)
    if not llm.is_configured(cfg):
        return {"ok": False, "message": "未配置 base_url 与 model"}
    out = llm.test(cfg)
    return {"ok": bool(out), "message": out or "调用失败（检查地址/密钥/模型名）"}


# -------- transcription jobs --------
_job_lock = threading.Lock()


def _run_job(job_id):
    c = conn()
    try:
        job = c.execute("SELECT * FROM media_jobs WHERE id=?", (job_id,)).fetchone()
        job = dict(job)
        cfg = db.get_settings(c)

        def upd(**kw):
            sets = ", ".join(f"{k}=?" for k in kw)
            vals = list(kw.values()) + [db.now_iso(), job_id]
            c.execute(f"UPDATE media_jobs SET {sets}, updated_at=? WHERE id=?", vals)
            c.commit()

        def on_dl_progress(frac, stage, msg):
            upd(status="downloading", progress=round(min(0.45, frac * 0.45), 3), stage=stage, message=msg)

        media_path = job.get("media_path") or ""
        try:
            if media_path and os.path.isfile(media_path):
                upd(status="transcribing", progress=0.48, stage="转写中",
                    message="本地文件就绪，开始转写…")
            else:
                media_path = media.download(job["url"], job["mode"], cfg, on_dl_progress)
                upd(status="transcribing", progress=0.48, stage="转写中", media_path=media_path,
                    message="音频就绪，开始转写…")

            def on_tr_progress(frac, stage, msg):
                upd(status="transcribing", progress=round(0.5 + frac * 0.5, 3), stage=stage, message=msg)

            r = media.transcribe(media_path, cfg, on_tr_progress)
            text = textlib.detalk(r["text"])["cleaned"] or textlib.clean_text(r["text"])
            upd(status="done", progress=1.0, stage="完成", transcript_text=text,
                language=r["language"], duration=r["duration"],
                message=f"共 {len(r['segments'])} 段，{db.count_words(text)} 字")
        except Exception as e:  # noqa: BLE001
            upd(status="error", stage="出错", message=f"{type(e).__name__}: {e}")
            print("[job]", job_id, "error", traceback.format_exc())
    finally:
        c.close()


def api_transcribe_start(c, body, q):
    url = _pick(body, "url", default="").strip()
    name = _pick(body, "name", default="").strip()
    data = _pick(body, "data", default="")
    mode = _pick(body, "mode", default="audio")
    media_path = ""
    title = _pick(body, "title", default="")
    if data:
        try:
            raw = base64.b64decode(str(data).split(",", 1)[-1])
        except Exception:
            raise ValueError("上传文件解析失败，请重试")
        if not raw:
            raise ValueError("上传文件为空")
        if len(raw) > 800 * 1024 * 1024:
            raise ValueError("文件过大（超过 800MB），请压缩或分段后再试")
        safe = re.sub(r'[\\/:*?"<>|\r\n]+', "_", os.path.basename(name or "")) or (
            "upload_" + datetime.datetime.now().strftime("%H%M%S") + (".mp4" if mode == "video" else ".mp3"))
        updir = os.path.join(media.MEDIA_DIR, "uploads")
        os.makedirs(updir, exist_ok=True)
        media_path = os.path.join(updir, "%d_%s" % (int(time.time() * 1000), safe))
        with open(media_path, "wb") as f:
            f.write(raw)
        title = title or os.path.splitext(safe)[0]
        url = "本地文件：" + safe
    else:
        if not url:
            raise ValueError("请填写视频/音频链接，或选择一个本地文件")
    ts = db.now_iso()
    cur = c.execute(
        "INSERT INTO media_jobs(url,title,mode,status,progress,stage,message,media_path,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (url, title, mode, "pending", 0, "排队中", "已创建任务", media_path, ts, ts))
    c.commit()
    jid = cur.lastrowid
    t = threading.Thread(target=_run_job, args=(jid,), daemon=True)
    t.start()
    return {"job_id": jid}


def api_jobs_list(c, body, q):
    rows = [dict(r) for r in c.execute(
        "SELECT id,url,title,mode,status,progress,stage,message,media_path,language,duration,entry_id,created_at,updated_at "
        "FROM media_jobs ORDER BY id DESC LIMIT 100")]
    return {"jobs": rows}


def api_job_get(c, body, q, jid):
    r = c.execute("SELECT * FROM media_jobs WHERE id=?", (jid,)).fetchone()
    return dict(r) if r else None


def api_job_save(c, body, q, jid):
    j = c.execute("SELECT * FROM media_jobs WHERE id=?", (jid,)).fetchone()
    if not j:
        return None
    j = dict(j)
    text = j["transcript_text"]
    if not text:
        raise ValueError("该任务还没有转写文本")
    title = _pick(body, "title", default="") or j["title"] or textlib.guess_title(text)
    cfg = db.get_settings(c)
    at = _attrib_for(text, title, cfg)
    eid = db.create_entry(c, title=title, content=text, raw_content=text,
                          summary=textlib.summarize(text, 2), source_type="video",
                          source_url=j["url"], category_id=_pick(body, "category_id", default=None),
                          tags=_pick(body, "tags", default=["转写"]),
                          attribution=at.get("attribution", ""),
                          speakers=at.get("speakers", []))
    c.execute("UPDATE media_jobs SET entry_id=? WHERE id=?", (eid, jid))
    c.commit()
    try:
        db.set_speakers(c, eid, at.get("speakers", []), at.get("attribution", ""))
    except Exception:
        pass
    try:
        db.save_structure(c, eid, "entry", "mindmap", textlib.build_mindmap(text, title))
    except Exception:
        pass
    return db.get_entry(c, eid)


def api_job_delete(c, body, q, jid):
    c.execute("DELETE FROM media_jobs WHERE id=?", (jid,))
    c.commit()
    return {"deleted": jid}


def _folder_public(row):
    d = dict(row)
    try:
        d["tree"] = json.loads(d.get("tree") or "{}")
    except Exception:
        d["tree"] = {}
    d["exists"] = os.path.isdir(d.get("path") or "")
    d.pop("tree", None) if False else None
    return d


def _scan_folder_tree(c, root):
    files = scanner.scan_folder(root, max_files=5000)
    existing = {s["path"]: s for s in db.list_sources(c)}
    tree = {"name": os.path.basename(root.rstrip("\\/")) or root, "path": root,
            "dirs": {}, "files": [], "count": 0, "new": 0}
    for f in sorted(files, key=lambda x: x["path"]):
        rel = os.path.relpath(os.path.dirname(f["path"]), root)
        node = tree
        if rel not in (".", ""):
            for part in rel.split(os.sep):
                node = node["dirs"].setdefault(part, {
                    "name": part, "path": os.path.join(node["path"], part),
                    "dirs": {}, "files": [], "count": 0, "new": 0})
        old = existing.get(f["path"])
        node["files"].append({
            "name": f["name"], "path": f["path"], "ext": f["ext"], "kind": f["kind"],
            "size": f["size"], "mtime": f["mtime"], "imported": bool(old),
            "entry_id": old["entry_id"] if old else None,
            "changed": bool(old and old.get("mtime") != f["mtime"]),
        })

    def finalize(node):
        kids = []
        for sub in sorted(node["dirs"].values(), key=lambda x: x["name"]):
            finalize(sub)
            kids.append(sub)
        node["dirs"] = kids
        node["count"] = len(node["files"]) + sum(k["count"] for k in kids)
        node["new"] = sum(1 for x in node["files"] if not x["imported"]) + sum(k["new"] for k in kids)

    finalize(tree)
    return tree


def _read_files_concurrent(paths):
    """并发读取一批文件内容（默认 8 线程），返回 bulk_import 需要的 items。

    大目录首次导入时，读取/解析是主要耗时点；并发后体感「接近瞬间」。
    """
    from concurrent.futures import ThreadPoolExecutor

    def work(p):
        try:
            text, imgs = scanner.read_content(p)
        except Exception as e:  # noqa: BLE001
            return {"info": {"path": p, "name": os.path.basename(p)}, "text": "", "error": str(e)}
        try:
            st = os.stat(p)
            size, mtime = st.st_size, int(st.st_mtime)
        except OSError:
            size, mtime = 0, 0
        info = {"path": p, "name": os.path.basename(p), "folder": os.path.dirname(p),
                "ext": os.path.splitext(p)[1].lower(), "kind": scanner.file_kind(p),
                "size": size, "mtime": mtime}
        return {"info": info, "text": text, "images": imgs,
                "hash": scanner.text_hash(text), "title": scanner.guess_entry_title(p, text)}

    out = []
    if not paths:
        return out
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(paths)))) as ex:
        for r in ex.map(work, paths):
            out.append(r)
    return out


DUP_PREVIEW_CHARS = 700


def _dup_preview(text, limit=DUP_PREVIEW_CHARS):
    """查重对比用的文本节选：压缩空白，去掉大段空行，不含任何 HTML。"""
    s = text or ""
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n{2,}", "\n", s).strip()
    if len(s) > limit:
        s = s[:limit] + "…"
    return s


def _entry_dup_info(c, entry_id, fallback_title=""):
    """库内已有条目的对比信息（标题、来源路径、字数、正文节选）。"""
    row = c.execute("SELECT id, title, content, origin, source_url FROM entries WHERE id=?",
                    (entry_id,)).fetchone()
    if not row:
        return None
    src = c.execute("SELECT path FROM file_sources WHERE entry_id=? ORDER BY rowid LIMIT 1",
                    (entry_id,)).fetchone()
    content = row["content"] or ""
    return {"kind": "existing", "entry_id": row["id"],
            "title": row["title"] or fallback_title or "未命名",
            "path": (src["path"] if src else "") or (row["origin"] or row["source_url"] or ""),
            "chars": len(content), "preview": _dup_preview(content)}


def _find_import_duplicates(c, items, existing_by_path=None, threshold=6):
    """导入前强制查重（不写库、不改文件），返回 (新文件项, 重复项, 读取失败项)。

    重复判定与旧版一致，只是不再静默跳过：文件内容哈希完全相同（100%），或
    SimHash 汉明距离 ≤ threshold（默认 6/64，约 91% 相似）。候选来自「全库已有
    指纹」与「本批前面已确认不是重复的文件」。同路径改动的旧版本自身不参与比对，
    否则每次更新文件都会被误判成自己的重复。
    """
    ok = [i for i in items if not i.get("error")]
    errs = [i for i in items if i.get("error")]
    if not ok:
        return [], [], errs
    try:
        dedup_text.rebuild_missing(c)
        pool = dedup_text.load_fps(c)
    except Exception as e:  # noqa: BLE001 指纹池失败仍用文件哈希与本批指纹查重
        print("[dedupe] 指纹池载入失败（继续用文件哈希/本批指纹）:", e)
        try:
            pool = dedup_text.load_fps(c)
        except Exception:  # noqa: BLE001
            pool = []
    if existing_by_path is None:
        try:
            existing_by_path = {s["path"]: s for s in db.list_sources(c)}
        except Exception:  # noqa: BLE001
            existing_by_path = {}
    seen = []  # [(fp, path, title, item)]
    clean, duplicates = [], []
    for it in ok:
        info = it.get("info") or {}
        path = info.get("path") or ""
        text = (it.get("text") or "").strip()
        title = it.get("title") or info.get("name") or "未命名"
        own_eid = (existing_by_path.get(path) or {}).get("entry_id")
        hit = None
        hv = it.get("hash") or ""
        if hv:
            try:
                dup_src = db.source_by_hash(c, hv)
            except Exception:  # noqa: BLE001
                dup_src = None
            if dup_src and dup_src.get("entry_id") != own_eid:
                cand = _entry_dup_info(c, dup_src["entry_id"])
                if cand:
                    cand.update({"similarity": 100, "match": "exact"})
                    hit = cand
        fp = None
        if not hit:
            fp = dedup_text.simhash64(text)
            best = None  # (distance, kind, ref, title)
            if fp:
                for pfp, pid, ptitle in pool:
                    if own_eid is not None and pid == own_eid:
                        continue
                    d = dedup_text.hamming(fp, pfp)
                    if d <= threshold and (best is None or d < best[0]):
                        best = (d, "existing", pid, ptitle)
                for sfp, spath, stitle, sit in seen:
                    d = dedup_text.hamming(fp, sfp)
                    if d <= threshold and (best is None or d < best[0]):
                        best = (d, "batch", sit, stitle)
            if best:
                d, kind, ref, rtitle = best
                similarity = int(round((64 - d) / 64.0 * 100))
                if kind == "existing":
                    cand = _entry_dup_info(c, ref, rtitle)
                    if cand:
                        cand.update({"similarity": similarity, "match": "fingerprint"})
                        hit = cand
                else:
                    sinfo = ref.get("info") or {}
                    stext = (ref.get("text") or "").strip()
                    hit = {"kind": "batch", "entry_id": None, "title": rtitle,
                           "path": sinfo.get("path") or "", "chars": len(stext),
                           "preview": _dup_preview(stext), "similarity": similarity,
                           "match": "fingerprint"}
        if hit:
            duplicates.append({
                "path": path, "name": info.get("name") or os.path.basename(path),
                "title": title, "chars": len(text), "preview": _dup_preview(text),
                "similarity": hit.get("similarity", 0), "match": hit.get("match", ""),
                "candidate": {k: hit.get(k) for k in
                              ("kind", "entry_id", "title", "path", "chars", "preview")},
            })
            continue
        clean.append(it)
        if fp is None:
            fp = dedup_text.simhash64(text)
        if fp:
            seen.append((fp, path, title, it))
    return clean, duplicates, errs


def _import_review_payload(clean, duplicates, errs, pre_skipped=None):
    """第一阶段：有重复就先把对比信息交还前端，由用户逐项决定，不写库。"""
    return {
        "need_review": True,
        "review": {
            "total_read": len(clean) + len(duplicates) + len(errs),
            "new_count": len(clean),
            "duplicate_count": len(duplicates),
            "error_count": len(errs),
            "pre_skipped_count": len(pre_skipped or []),
            "duplicates": duplicates,
            "errors": [{"path": i["info"]["path"], "error": i["error"]} for i in errs],
        },
    }


def _split_import_decisions(duplicates, decisions):
    """第二阶段：解析用户决定。keep=保留并入库；其余（含缺省/未知值）一律不保留、不入库。"""
    decisions = decisions if isinstance(decisions, dict) else {}
    keep_paths, skip_list = [], []
    for d in duplicates:
        p = d["path"]
        choice = str(decisions.get(p, "skip")).strip().lower()
        if choice in ("keep", "both", "保留"):
            keep_paths.append(p)
        else:
            cand_title = (d.get("candidate") or {}).get("title") or ""
            skip_list.append({
                "path": p, "duplicate": True,
                "reason": "重复未保留：与《%s》相似 %s%%" % (cand_title, d.get("similarity", "")),
                "candidate_title": cand_title, "similarity": d.get("similarity", 0),
            })
    return keep_paths, skip_list


def _truthy(v):
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def api_folders_list(c, body, q):
    rows = []
    for r in c.execute("SELECT * FROM watch_folders ORDER BY id DESC"):
        d = _folder_public(r)
        t = d.get("tree") or {}
        d["count"] = t.get("count", d.get("file_count", 0))
        d["new"] = t.get("new", 0)
        rows.append(d)
    return {"folders": rows}


def api_folders_add(c, body, q):
    raw = _pick(body, "path", default="").strip().strip('"').strip("'")
    if not raw:
        raise ValueError("请填写或选择文件夹路径")
    root = os.path.abspath(os.path.expanduser(raw))
    if not os.path.isdir(root):
        raise ValueError("文件夹不存在：" + raw)
    ts = db.now_iso()
    row = c.execute("SELECT * FROM watch_folders WHERE path=?", (root,)).fetchone()
    tree = _scan_folder_tree(c, root)
    blob = json.dumps(tree, ensure_ascii=False)
    if row:
        fid = row["id"]
        c.execute("UPDATE watch_folders SET name=?, tree=?, file_count=?, scanned_at=? WHERE id=?",
                  (tree["name"], blob, tree["count"], ts, fid))
    else:
        cur = c.execute(
            "INSERT INTO watch_folders(path,name,tree,file_count,scanned_at,created_at) VALUES(?,?,?,?,?,?)",
            (root, tree["name"], blob, tree["count"], ts, ts))
        fid = cur.lastrowid
    c.commit()
    d = _folder_public(c.execute("SELECT * FROM watch_folders WHERE id=?", (fid,)).fetchone())
    d["count"] = tree["count"]
    d["new"] = tree["new"]
    return {"folder": d}


def api_folders_scan(c, body, q):
    fid = _pick(body, "id", default=None)
    if fid in (None, ""):
        rows = [dict(r) for r in c.execute("SELECT * FROM watch_folders ORDER BY id DESC")]
        out = []
        for r in rows:
            if not os.path.isdir(r["path"]):
                out.append(_folder_public(r))
                continue
            tree = _scan_folder_tree(c, r["path"])
            ts = db.now_iso()
            c.execute("UPDATE watch_folders SET tree=?, file_count=?, scanned_at=? WHERE id=?",
                      (json.dumps(tree, ensure_ascii=False), tree["count"], ts, r["id"]))
            c.commit()
            d = _folder_public(c.execute("SELECT * FROM watch_folders WHERE id=?", (r["id"],)).fetchone())
            d["count"] = tree["count"]
            d["new"] = tree["new"]
            out.append(d)
        return {"folders": out}
    row = c.execute("SELECT * FROM watch_folders WHERE id=?", (int(fid),)).fetchone()
    if not row:
        raise ValueError("没有这个文件夹记录")
    root = row["path"]
    if not os.path.isdir(root):
        raise ValueError("文件夹不存在或已移动：" + root)
    tree = _scan_folder_tree(c, root)
    ts = db.now_iso()
    c.execute("UPDATE watch_folders SET name=?, tree=?, file_count=?, scanned_at=? WHERE id=?",
              (tree["name"], json.dumps(tree, ensure_ascii=False), tree["count"], ts, row["id"]))
    c.commit()
    d = _folder_public(c.execute("SELECT * FROM watch_folders WHERE id=?", (row["id"],)).fetchone())
    d["count"] = tree["count"]
    d["new"] = tree["new"]
    return {"folder": d}


def api_folders_delete(c, body, q, fid):
    c.execute("DELETE FROM watch_folders WHERE id=?", (fid,))
    c.commit()
    return {"deleted": fid}


def api_folders_import(c, body, q):
    fid = _pick(body, "id", default=None)
    if fid in (None, ""):
        raise ValueError("请选择文件夹")
    row = c.execute("SELECT * FROM watch_folders WHERE id=?", (int(fid),)).fetchone()
    if not row:
        raise ValueError("没有这个文件夹记录")
    root = os.path.abspath(row["path"])
    if not os.path.isdir(root):
        raise ValueError("文件夹不存在或已移动：" + root)
    paths = _pick(body, "paths", default=[]) or []
    if _pick(body, "all", default=False) or not paths:
        paths = [f["path"] for f in scanner.scan_folder(root, max_files=5000)]
    expanded = []
    for p in paths:
        ap = os.path.abspath(p)
        try:
            if os.path.commonpath([root, ap]) != root:
                continue
        except ValueError:
            continue
        if os.path.isdir(ap):
            expanded.extend([f["path"] for f in scanner.scan_folder(ap, max_files=3000)])
        elif os.path.isfile(ap):
            expanded.append(ap)
    expanded = list(dict.fromkeys(expanded))
    if not expanded:
        raise ValueError("没有可导入的文件")
    # 增量 + 只读改动：先按「路径 + mtime」过滤掉已导入且未改动的文件，连内容都不读（瞬间完成）
    existing = {s["path"]: s for s in db.list_sources(c)}
    read_paths, pre_skip = [], []
    for p in expanded:
        old = existing.get(p)
        try:
            mt = int(os.stat(p).st_mtime) if os.path.isfile(p) else None
        except OSError:
            mt = None
        if old and old.get("mtime") == mt:
            pre_skip.append({"path": p, "reason": "已导入且未修改"})
            continue
        read_paths.append(p)
    if not read_paths:
        res = {"created": [], "skipped": pre_skip, "errors": []}
    else:
        items = _read_files_concurrent(read_paths)
        # 强制查重：无论前端传什么 dedupe 参数都先分析；有重复且未确认就只返回对比信息
        clean, dups, errs = _find_import_duplicates(c, items, existing_by_path=existing)
        confirm = _truthy(_pick(body, "confirm", default=False))
        if dups and not confirm:
            return _import_review_payload(clean, dups, errs, pre_skip)
        keep_paths, dup_skips = _split_import_decisions(
            dups, _pick(body, "decisions", default={})) if dups else ([], [])
        by_path = {(i.get("info") or {}).get("path"): i for i in items if not i.get("error")}
        to_import = clean + [by_path[p] for p in keep_paths if p in by_path]
        res = db.bulk_import(c, to_import, category_id=None,
                             tags=_pick(body, "tags", default=["待整理"]),
                             attrib_fn=_attrib_for,
                             allow_duplicates=set(keep_paths))
        res["skipped"] = pre_skip + dup_skips + res.get("skipped", [])
        res["errors"] = res.get("errors", []) + [{"path": i["info"]["path"], "error": i["error"]} for i in errs]
        res["duplicates_kept"] = len(keep_paths)
        res["duplicates_skipped"] = len(dup_skips)
    res["created_count"] = len(res.get("created", []))
    res["skipped_count"] = len(res.get("skipped", []))
    res["error_count"] = len(res.get("errors", []))
    res.setdefault("duplicates_kept", 0)
    res.setdefault("duplicates_skipped", 0)
    tree = _scan_folder_tree(c, root)
    ts = db.now_iso()
    c.execute("UPDATE watch_folders SET tree=?, file_count=?, scanned_at=? WHERE id=?",
              (json.dumps(tree, ensure_ascii=False), tree["count"], ts, row["id"]))
    c.commit()
    d = _folder_public(c.execute("SELECT * FROM watch_folders WHERE id=?", (row["id"],)).fetchone())
    d["count"] = tree["count"]
    d["new"] = tree["new"]
    return {"result": res, "folder": d}


def api_export(c, body, q):
    """导出全部条目为 Markdown，落到 文件库\\01_文本导出，返回路径。"""
    entries = db.list_entries(c, limit=100000)
    base = os.path.join(library.dir_for("text"), f"文本库导出_{db.today()}")
    fn = base + ".md"
    # 同一天多次导出不覆盖旧文件：追加 _2、_3 ……
    i = 2
    while os.path.exists(fn):
        fn = f"{base}_{i}.md"
        i += 1
    with open(fn, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(f"# {e['title']}\n\n> 日期：{e['created_at']}　来源：{e.get('platform') or e['source_type']}　"
                    f"作者：{e.get('author','')}\n\n{e['content']}\n\n---\n\n")
    return {"path": fn, "count": len(entries)}


# ---------------------------------------------------------------- 文件扫描与批量

def _export_dir():
    """产出默认落「文件库\\01_文本导出」（config.json 的 export.dir 可另指）。"""
    cfg = db.load_config()
    d = (cfg.get("export") or {}).get("dir")
    if d:
        os.makedirs(d, exist_ok=True)
        return d
    return library.dir_for("text")


def api_scan(c, body, q):
    """扫描文件夹，返回文件清单（不导入）。"""
    root = _pick(body, "root", default="").strip()
    if not root:
        raise ValueError("请先选择要扫描的文件夹")
    if not os.path.isdir(root):
        raise ValueError("文件夹不存在：" + root)
    files = scanner.scan_folder(root, max_files=int(_pick(body, "limit", default=3000)))
    existing = {s["path"]: s for s in db.list_sources(c)}
    for f in files:
        old = existing.get(f["path"])
        f["imported"] = bool(old)
        if old:
            f["entry_id"] = old["entry_id"]
            f["changed"] = old.get("mtime") != f["mtime"]
    return {
        "root": os.path.abspath(root),
        "files": files,
        "count": len(files),
        "new": sum(1 for f in files if not f["imported"]),
        "changed": sum(1 for f in files if f.get("changed")),
    }


def api_scan_folders(c, body, q):
    """列出已导入来源的文件夹分组。"""
    return {"folders": db.source_folders(c)}


def api_import_files(c, body, q):
    """批量导入扫描到的文件。body: {paths:[], category_id, tags:[], root}"""
    paths = _pick(body, "paths", default=[]) or []
    if not paths:
        raise ValueError("请先勾选要导入的文件")
    items = _read_files_concurrent(paths)
    # 强制查重：与 /api/folders/import 共用同一套分析；有重复先返回对比信息，不写库
    clean, dups, errs = _find_import_duplicates(c, items)
    confirm = _truthy(_pick(body, "confirm", default=False))
    if dups and not confirm:
        return _import_review_payload(clean, dups, errs)
    keep_paths, dup_skips = _split_import_decisions(
        dups, _pick(body, "decisions", default={})) if dups else ([], [])
    by_path = {(i.get("info") or {}).get("path"): i for i in items if not i.get("error")}
    to_import = clean + [by_path[p] for p in keep_paths if p in by_path]
    cfg = db.get_settings(c)
    use_ai = bool(_pick(body, "detect_speakers", default=True))
    res = db.bulk_import(c, to_import,
                         category_id=_pick(body, "category_id", default=None),
                         tags=_pick(body, "tags", default=None),
                         attrib_fn=lambda t, ti: _attrib_for(t, ti, cfg, use_ai=use_ai),
                         allow_duplicates=set(keep_paths))
    res["skipped"] = dup_skips + res.get("skipped", [])
    res["errors"] = res.get("errors", []) + [{"path": i["info"]["path"], "error": i["error"]} for i in errs]
    res["created_count"] = len(res.get("created", []))
    res["skipped_count"] = len(res.get("skipped", []))
    res["error_count"] = len(res.get("errors", []))
    res["duplicates_kept"] = len(keep_paths)
    res["duplicates_skipped"] = len(dup_skips)
    return res


def api_bulk_delete(c, body, q):
    ids = _pick(body, "entry_ids", default=[]) or []
    if not ids:
        raise ValueError("请先勾选要删除的条目")
    return db.bulk_delete(c, ids)


def api_bulk_update(c, body, q):
    """批量修改：分类 / 标签 / 追加前缀。"""
    ids = [int(i) for i in (_pick(body, "entry_ids", default=[]) or [])]
    if not ids:
        raise ValueError("请先勾选条目")
    cat = _pick(body, "category_id", default="__keep__")
    tags = _pick(body, "tags", default=None)
    prefix = _pick(body, "title_prefix", default="")
    n = 0
    for eid in ids:
        e = db.get_entry(c, eid)
        if not e:
            continue
        title = (prefix + e["title"]) if prefix else None
        if title or cat != "__keep__" or tags is not None:
            db.update_entry(c, eid, title=title, category_id=cat, tags=tags, note="批量修改")
            n += 1
    return {"updated": n}


def api_bulk_combine(c, body, q):
    """批量合并：把选中条目按顺序拼成一篇新稿（可选 AI 整合）。"""
    cfg = db.get_settings(c)
    ids = [int(i) for i in (_pick(body, "entry_ids", default=[]) or [])]
    if len(ids) < 2:
        raise ValueError("请至少勾选 2 篇")
    entries = [e for e in (db.get_entry(c, i) for i in ids) if e]
    style = _pick(body, "style", default="深度长文")
    platform = _pick(body, "platform", default="通用")
    use_ai = bool(_pick(body, "ai", default=False))
    mode = "offline"
    out = None
    if use_ai and llm.is_configured(cfg):
        out = llm.combine(cfg, entries, style, platform)
        if out:
            mode = "ai"
    if not out:
        out = textlib.combine_offline(entries, style, platform)
    title = _pick(body, "title", default="") or ("合并：" + " × ".join(e["title"][:12] for e in entries[:3]))
    eid = db.create_entry(c, title=title, content=out, raw_content=out,
                          summary=textlib.summarize(out, 2), source_type="combine",
                          is_derived=1, origin="合并自：" + "；".join(e["title"] for e in entries),
                          category_id=_pick(body, "category_id", default=None),
                          tags=["合并"])
    for e in entries:
        db.add_relation(c, e["id"], eid, "combine", {"style": style})
    result = {"entry_id": eid, "title": title, "mode": mode,
              "count": len(entries), "entry": db.get_entry(c, eid)}
    fmt = _pick(body, "export", default="")
    if fmt:
        path = exporter.export_entries([db.get_entry(c, eid)], _export_dir(),
                                       title, fmt, title=title)
        result["export_path"] = path
    return result


def api_export_entries(c, body, q):
    """把勾选条目导出为 docx/md/txt/html。"""
    ids = [int(i) for i in (_pick(body, "entry_ids", default=[]) or [])]
    fmt = _pick(body, "format", default="docx")
    if not ids:
        raise ValueError("请先勾选要导出的条目")
    entries = [e for e in (db.get_entry(c, i) for i in ids) if e]
    if not entries:
        raise ValueError("没有可导出的条目")
    name = _pick(body, "name", default="") or ("文本导出_" + db.today())
    title = _pick(body, "title", default="") or name
    path = exporter.export_entries(entries, _export_dir(), name, fmt, title=title)
    return {"path": path, "count": len(entries), "format": fmt}


def api_open_path(c, body, q):
    """在资源管理器中定位导出文件。"""
    path = _pick(body, "path", default="")
    if not path or not os.path.exists(path):
        raise ValueError("文件不存在")
    try:
        if os.name == "nt":
            os.startfile(os.path.dirname(path))  # noqa: S606
        return {"ok": True}
    except Exception as e:  # noqa: BLE001
        raise ValueError("打开失败：%s" % e)


def api_preview_file(c, body, q):
    """预览单个磁盘文件的文本内容（前 6000 字）。"""
    path = _pick(body, "path", default="")
    if not path or not os.path.isfile(path):
        raise ValueError("文件不存在：" + path)
    text, images = scanner.read_content(path)
    st = os.stat(path)
    return {
        "path": path,
        "name": os.path.basename(path),
        "size": st.st_size,
        "mtime": int(st.st_mtime),
        "chars": len(text),
        "text": text[:6000],
        "truncated": len(text) > 6000,
        "images": images or [],
        "kind": scanner.file_kind(path),
    }


def api_file_image(c, body, q):
    """取出 docx 内嵌图片，返回 data_url。"""
    path = _pick(body, "path", default="")
    name = _pick(body, "name", default="")
    if not path or not name:
        raise ValueError("缺少参数")
    raw = scanner.docx_image_bytes(path, name)
    import base64
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
            "gif": "image/gif", "bmp": "image/bmp"}.get(ext, "image/png")
    return {"data_url": "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii")),
            "name": name, "size": len(raw)}


def api_list_dirs(c, body, q):
    """列出某目录下的子文件夹（供文件夹选择器用）。"""
    path = _pick(body, "path", default="") or ""
    if not path:
        drives = []
        if os.name == "nt":
            for d in "CDEFGHIJ":
                p = d + ":\\"
                if os.path.exists(p):
                    drives.append({"path": p, "name": d + ":\\"})
        home = os.path.expanduser("~")
        quick = [{"path": home, "name": "用户目录"}]
        for k in ("Desktop", "Documents", "Downloads"):
            p = os.path.join(home, k)
            if os.path.isdir(p):
                quick.append({"path": p, "name": {"Desktop": "桌面", "Documents": "文档", "Downloads": "下载"}[k]})
        return {"path": "", "parent": "", "dirs": drives + quick, "roots": True}
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        raise ValueError("不是有效文件夹：" + path)
    dirs = []
    try:
        for name in sorted(os.listdir(path)):
            if name.startswith(".") or name in scanner.SKIP_DIRS:
                continue
            full = os.path.join(path, name)
            try:
                if os.path.isdir(full):
                    dirs.append({"path": full, "name": name})
            except OSError:
                continue
    except PermissionError:
        raise ValueError("没有权限访问该文件夹")
    parent = os.path.dirname(path)
    if parent == path:
        parent = ""
    return {"path": path, "parent": parent, "dirs": dirs}


# ---------------------------------------------------------------- 多 Agent 流水线

def _slug(q, body):
    return (_pick(body, "slug", default="") or (q.get("slug", [""])[0] or "")).strip()


def api_mas_projects(c, body, q):
    ct = mas.contract()
    return {
        "projects": mas.list_projects(),
        "domains": [
            {"id": "ai", "label": "AI 自媒体号", "template": "B",
             "persona": (mas.profile_of("ai") or {}).get("persona", "")},
            {"id": "beauty", "label": "美发", "template": "A",
             "persona": (mas.profile_of("beauty") or {}).get("persona", "")},
        ],
        "platforms": [{"key": p["key"], "label": p["label"], "speech": bool(p.get("speech")),
                       "sections": p["sections"], "meta": p["meta"]} for p in ct["platforms"]],
        "charsPerSecond": ct.get("charsPerSecond", 4.3),
        "gates": ["G0", "G1", "G2", "G3", "G4", "G5", "G6"],
    }


def api_mas_create(c, body, q):
    return mas.create(_pick(body, "title", default=""), _pick(body, "domain", default=""))


def api_mas_delete(c, body, q):
    return mas.delete(_slug(q, body))


def api_mas_state(c, body, q):
    return mas.state(_slug(q, body))


def api_mas_materials(c, body, q):
    return mas.add_materials(_slug(q, body),
                             cards=_pick(body, "cards", default=None),
                             entry_ids=_pick(body, "entry_ids", default=None), conn=c)


def api_mas_run(c, body, q):
    stage = _pick(body, "stage", default="all")
    only = _pick(body, "platforms", default=None) or None
    if not llm.is_configured(db.get_settings(c)):
        raise ValueError("未配置 AI：先到「设置」填 base_url / model / api_key（任意 OpenAI 兼容接口）")
    return mas.start_run(db.get_settings(c), _slug(q, body), stage, only)


def api_mas_progress(c, body, q):
    return mas.run_progress(_slug(q, body))


def api_mas_artifacts(c, body, q):
    return {"files": mas.artifacts(_slug(q, body))}


def api_mas_artifact(c, body, q):
    return mas.artifact(_slug(q, body), q.get("path", [""])[0])


# ---------------------------------------------------------------- 知识架构（组织架构树 / 思维逻辑图）
def _q1(q, k):
    v = q.get(k, [None])[0]
    return v if v not in (None, "") else None


def api_kn_tree(c, body, q):
    return kn.tree(c, domain=_q1(q, "domain"), status=_q1(q, "status"))


def api_kn_logs(c, body, q):
    nid = _q1(q, "node_id")
    return {"logs": kn.logs(c, int(nid) if nid else None, int(_q1(q, "limit") or 100))}


def api_kn_node_get(c, body, q, nid):
    return kn.get_node(c, nid)


def api_kn_node_create(c, body, q):
    return kn.create_node(c, body)


def api_kn_node_update(c, body, q, nid):
    return kn.update_node(c, nid, body)


def api_kn_node_delete(c, body, q, nid):
    return kn.delete_node(c, nid, bool(body.get("cascade")))


def api_kn_link_create(c, body, q):
    return kn.add_link(c, body)


def api_kn_link_delete(c, body, q, lid):
    return kn.delete_link(c, lid)


def api_kn_import(c, body, q):
    return kn.import_entry(c, body)


def api_kn_refine(c, body, q, nid):
    return kn.refine_node(c, nid, body)


def api_kn_merge(c, body, q):
    return kn.merge_nodes(c, body)


def api_kn_export(c, body, q):
    return kn.export_vault(c)


def api_kn_note(c, body, q):
    return kn.add_note(c, body)


# ---------------------------------------------------------------- 知识图谱
def api_kn_autobuild(c, body, q):
    """自动读文本库内容，按内容聚类成 主干/枝/细枝/叶/花/果。"""
    try:
        limit = int(_pick(body, "limit", default=0) or 0)
    except (TypeError, ValueError):
        limit = 0
    # limit <= 0 表示「有多少读多少」，不设上限
    limit = 0 if limit <= 0 else max(6, limit)
    mode = _pick(body, "mode", default="auto")
    replace = bool(_pick(body, "replace", default=False))
    preview = bool(_pick(body, "preview", default=False))
    if limit > 0:
        rows = c.execute("SELECT id,title,content,summary,source_type,word_count FROM entries "
                         "ORDER BY word_count DESC, id DESC LIMIT ?", (limit,)).fetchall()
    else:
        rows = c.execute("SELECT id,title,content,summary,source_type,word_count FROM entries "
                         "ORDER BY word_count DESC, id DESC").fetchall()
    entries = [dict(r) for r in rows]
    if not entries:
        raise ValueError("文本库里还没有内容，先导入一些文本")
    cfg = db.get_settings(c)
    plan = None
    if mode != "offline" and llm.is_configured(cfg):
        digest = []
        for e in entries[:60]:
            digest.append({"id": e["id"], "title": (e["title"] or "")[:40],
                           "keywords": textlib.extract_keywords(e["content"], 5),
                           "lead": (e["content"] or "")[:60]})
        plan = llm.taxonomy(cfg, digest)
    if not plan:
        plan = textlib.taxonomy_offline(entries)
    if preview:
        return {"ok": True, "preview": True, "mode": plan.get("mode"),
                "plan": plan, "entries": len(entries)}
    stat = kn.autobuild(c, entries, plan, replace=replace)
    return {"ok": True, "mode": plan.get("mode"), "stats": stat,
            "domains": [d.get("name") for d in (plan.get("domains") or [])],
            "entries": len(entries)}


# ---------------------------------------------------------------- 思想整理（口语 → 结构化表达）
def _safe_name(s, fallback="整理"):
    s = _re.sub(r'[\\/:*?"<>|\ufeff\r\n\t]+', "_", str(s or "")).strip(" ._")
    return (s[:60] or fallback)


def api_speakers_rebuild(c, body, q):
    """按严格人名规则重建人物库（清掉模型/源文件/口语噪声）。"""
    res = db.rebuild_speakers(c)
    res["ok"] = True
    return res


def api_executors(c, body, q):
    """执行官 × 视角 × 平台 配置。"""
    return {
        "executors": [{"key": k, "label": v["label"], "desc": v["desc"], "role": v["role"],
                       "tone": v["tone"], "angles": v["angles"], "cta": v["cta"]}
                      for k, v in textlib.EXECUTORS.items()],
        "perspectives": [{"key": k, "label": v["label"]} for k, v in textlib.PERSPECTIVES.items()],
        "platforms": [{"key": k, "role": v["role"], "forms": v["forms"], "title": v["title"],
                       "hook": v["hook"], "note": v["note"], "length": v["len"], "tags": v["tags"]}
                      for k, v in textlib.PLATFORMS.items()],
    }


def api_dispatch(c, body, q):
    """内容分发：执行官（AI/美发）× 视角 × 平台，一次产出各平台优化稿。"""
    persona = _pick(body, "persona", default="AI执行官") or "AI执行官"
    perspective = _pick(body, "perspective", default="first") or "first"
    platform = _pick(body, "platform", default="全部") or "全部"
    ids = body.get("entry_ids") or []
    text = (body.get("text") or "").strip()
    entries = []
    if ids:
        qs = ",".join("?" * len(ids))
        rows = c.execute("SELECT id,title,content FROM entries WHERE id IN (%s)" % qs,
                         [int(i) for i in ids]).fetchall()
        order = {int(i): k for k, i in enumerate(ids)}
        entries = sorted([dict(r) for r in rows], key=lambda x: order.get(x["id"], 0))
    elif text:
        entries = [{"id": None, "title": (body.get("title") or text[:24]), "content": text}]
    if not entries:
        raise ValueError("先选一篇或多篇素材，或粘贴一段文本")
    use_ai = bool(body.get("use_ai"))
    cfg = db.get_settings(c) if use_ai else {}
    ai_ready = use_ai and llm.is_configured(cfg)
    plats = list(textlib.PLATFORMS.keys()) if platform in ("", "全部", "all") else [platform]
    items = []
    for plat in plats:
        item = textlib.dispatch_offline(entries, persona=persona, perspective=perspective,
                                        platform=plat, title=body.get("title") or None)
        if ai_ready:
            try:
                ex = textlib.EXECUTORS.get(persona) or textlib.EXECUTORS["AI执行官"]
                pv = textlib.PERSPECTIVES.get(perspective) or textlib.PERSPECTIVES["first"]
                pl = textlib.PLATFORMS.get(plat) or {}
                prompt = (
                    "你是「%s」（%s），用「%s」的视角，按 %s 平台规范把下面这篇离线草稿改写成可直接发布的内容。\n"
                    "平台要求：%s\n标题公式：%s\n钩子：%s\n发布要点：%s\n角色口吻：%s\n"
                    "要求：只改表达不改判断；保留所有具体事实与数字，不编造案例；输出正文（含标题、钩子、结构、结尾CTA、标签），不要解释。\n\n【离线草稿】\n%s"
                    % (ex["label"], ex["desc"], pv["label"], plat, pl.get("note", ""), pl.get("title", ""),
                       pl.get("hook", ""), pl.get("note", ""), ex["tone"], item["draft"])
                )
                msgs = [
                    {"role": "system", "content": "你是资深内容编辑与平台运营，严格按平台规范改写，中文输出。"},
                    {"role": "user", "content": prompt},
                ]
                out = llm.chat(cfg, msgs, max_tokens=6000)
                if not out or len(out.strip()) <= 40:
                    # 推理模型会把 token 预算耗在思考上：预算翻倍再给一次机会
                    out = llm.chat(cfg, msgs, max_tokens=9000)
                if not out or len(out.strip()) <= 40:
                    item["ai_error"] = "AI 返回为空或过短，已回落离线版"
                if out and len(out.strip()) > 40:
                    item["body"] = out.strip()
                    item["mode"] = "ai"
                    item["chars"] = len(out.strip())
                    item["draft"] = "# " + item["title"] + "\n\n" + out.strip()
            except Exception as e:  # noqa: BLE001
                item["ai_error"] = str(e)[:120]
        items.append(item)
    res = {
        "ok": True, "persona": persona, "perspective": perspective, "platform": platform,
        "mode": "ai" if any(i.get("mode") == "ai" for i in items) else "offline", "ai_ready": ai_ready,
        "items": items, "chars": sum(i.get("chars", 0) for i in items),
    }
    if body.get("save"):
        saved = []
        for it in items:
            doc = it["draft"]
            title = ("[%s] %s" % (it["platform"], it["title"]))[:60]
            eid = db.create_entry(
                c, title=title, content=doc,
                summary=textlib.summarize(doc, 2),
                source_type="pipeline", is_derived=1,
                origin="%s · %s · 平台分发 · %s" % (persona, perspective, it["platform"]),
                tags=["平台分发", persona])
            try:
                library.save_output("05_平台脚本", ("%s_%s_%s" % (persona, it["platform"], it["title"]))[:70] + ".md", doc)
            except Exception:
                pass
            it["entry_id"] = eid.get("id") if isinstance(eid, dict) else eid
            saved.append(it["entry_id"])
        res["saved_entry_ids"] = saved
    return res


def api_pipeline(c, body, q):
    """内容流水线：单篇/多篇 → 按领域（AI自媒体/AI教育/美发）重写成一篇成稿。"""
    domain = _pick(body, "domain", default="通用") or "通用"
    platform = _pick(body, "platform", default="通用") or "通用"
    ids = body.get("entry_ids") or []
    text = (body.get("text") or "").strip()
    entries = []
    if ids:
        qs = ",".join("?" * len(ids))
        rows = c.execute("SELECT id,title,content FROM entries WHERE id IN (%s)" % qs,
                         [int(i) for i in ids]).fetchall()
        order = {int(i): k for k, i in enumerate(ids)}
        entries = sorted([dict(r) for r in rows], key=lambda x: order.get(x["id"], 0))
    elif text:
        entries = [{"id": None, "title": (body.get("title") or text[:24]), "content": text}]
    if not entries:
        raise ValueError("先选一篇或多篇内容，或粘贴一段文本")
    res = textlib.pipeline_doc(entries, domain=domain, platform=platform,
                               title=body.get("title") or None)
    save = bool(body.get("save"))
    if save:
        doc = res["draft"]
        ent = db.create_entry(c, {
            "title": res["title"][:60],
            "content": doc,
            "summary": (res["sections"][0]["points"][0] if res["sections"] else "")[:120],
            "source_type": "platform",
            "source_note": "内容流水线 · %s" % res["domain"],
        })
        res["entry_id"] = ent.get("id") if isinstance(ent, dict) else ent
        try:
            library.save_output("05_平台脚本", res["title"][:40] + ".md", doc)
        except Exception:
            pass
    return res


def api_restructure(c, body, q):
    """把口语 / 平铺叙事重排成「主张—逻辑链—方法—证据—边界—重写稿」。"""
    cfg = db.get_settings(c)
    entry = None
    if body.get("entry_id"):
        entry = db.get_entry(c, int(body["entry_id"]))
        if not entry:
            raise ValueError("找不到这篇内容")
    ids = body.get("entry_ids") or []
    if ids and not entry and not (body.get("text") or "").strip():
        rows = [db.get_entry(c, int(i)) for i in ids]
        rows = [r for r in rows if r]
        if rows:
            body = dict(body,
                        text="\n\n".join("《%s》\n%s" % (r.get("title", ""), r.get("content", "")) for r in rows),
                        title=(body.get("title") or rows[0].get("title", "")))
    text = (_pick(body, "text", default=(entry or {}).get("content", "")) or "").strip()
    if len(text) < 20:
        raise ValueError("内容太短了，至少 20 字才能整理")
    title = (_pick(body, "title", default="") or (entry or {}).get("title") or "").strip()
    mode = _pick(body, "mode", default="auto")
    offline = textlib.restructure(text, title or None)
    res = dict(offline)
    res["mode"] = "offline"
    if mode != "offline" and llm.is_configured(cfg):
        ai = llm.restructure(cfg, text, offline["title"])
        if ai:
            merged = dict(offline)
            for k in ("claim", "chain", "sections", "methods", "evidences",
                      "boundaries", "insights", "quotes", "draft"):
                if ai.get(k):
                    merged[k] = ai[k]
            merged["title"] = title or ai.get("title") or offline["title"]
            merged["mode"] = "ai"
            res = merged
    res["ok"] = True
    if body.get("save"):
        doc = res["draft"]
        eid = db.create_entry(
            c, title=("整理：" + res["title"][:40]), content=doc, raw_content=text,
            summary=textlib.summarize(doc, 2), source_type="restructure", is_derived=1,
            origin=("整理自 #%s《%s》" % (entry["id"], entry["title"]) if entry else "整理自粘贴文本"),
            tags=["思想整理"])
        saved = library.save_text("storm", _safe_name("整理_" + res["title"]) + ".md", doc)
        res["entry_id"] = eid
        res["saved"] = saved
    return res


def api_kn_outline(c, body, q):
    """把组织架构树导出成 Markdown 大纲，落到 文件库\\02_知识架构\\组织架构大纲.md。"""
    domain = _pick(body, "domain", default=None) or _q1(q, "domain") or None
    res = kn.outline(c, domain=domain)
    out = library.dir_for("knowledge")
    path = os.path.join(out, kn.OUTLINE_FILE)
    with open(path, "w", encoding="utf-8") as f:
        f.write(res["markdown"])
    res.update({"ok": True, "path": path, "saved": library.save_text(
        "knowledge", kn.OUTLINE_FILE, res["markdown"])})
    return res


def api_kn_domains(c, body, q):
    """领域清单 + 收敛建议（同义合并 / 过泛并入）。"""
    return kn.domain_audit(c)


def api_kn_domain_rename(c, body, q):
    """领域改名或合并到已有领域。"""
    old = (_pick(body, "old", default="") or "").strip()
    new = (_pick(body, "new", default="") or "").strip()
    if not new:
        raise ValueError("请填写新的领域名")
    canon, _generic = textlib.canon_domain(new)
    res = kn.rename_domain(c, old, canon or new, merge=bool(_pick(body, "merge", default=False)))
    res["ok"] = True
    return res


def api_kn_graph(c, body, q):
    """知识图谱数据：分类 / 来源目录 / 条目 / 知识节点 / 关键词 + 串联边。"""
    raw = _q1(q, "limit") or "320"
    try:
        limit = max(20, min(1200, int(raw)))
    except (TypeError, ValueError):
        limit = 320
    with_entries = (_q1(q, "entries") or "1") != "0"
    return graph.build(c, limit=limit, with_entries=with_entries)


def api_graph_export(c, body, q):
    """把图谱导出成自包含 HTML + JSON Canvas，落在 文件库\\02_知识架构。"""
    data = api_kn_graph(c, body, q)
    out = library.dir_for("knowledge")
    html_path = graph.write_html(data, os.path.join(out, "知识图谱.html"), title="知识图谱")
    canvas_path = os.path.join(out, "知识图谱.canvas")
    with open(canvas_path, "w", encoding="utf-8") as f:
        json.dump(graph.canvas_from(data), f, ensure_ascii=False, indent=1)
    return {"ok": True, "html": html_path, "canvas": canvas_path, "stats": data["stats"]}


# ---------------------------------------------------------------- 文件库 / 备份
def api_lib_info(c, body, q):
    """文件库总览：根目录 + 各产出子目录 + 备份清单。"""
    return library.info()


def api_lib_save(c, body, q):
    """把一段文本/产出存进文件库对应子目录。"""
    kind = _pick(body, "kind", default="text")
    name = (_pick(body, "name", default="") or "").strip()
    text = _pick(body, "text", default="") or ""
    if not name:
        raise ValueError("请填写文件名")
    if not text.strip():
        raise ValueError("没有可保存的内容")
    if "." not in os.path.basename(name):
        name += ".md"
    return library.save_text(kind, name, text)


def api_lib_open(c, body, q):
    """在资源管理器里打开文件库（或某个子目录 / 文件）。"""
    rel = (_pick(body, "rel", default="") or "").strip()
    target = library.resolve(rel) if rel else library.root()
    if os.path.isfile(target):
        target = os.path.dirname(target)
    if not os.path.isdir(target):
        raise ValueError("目录不存在")
    try:
        if os.name == "nt":
            os.startfile(target)  # noqa: S606
        return {"ok": True, "path": target}
    except Exception as e:  # noqa: BLE001
        raise ValueError("打开失败：%s" % e)


def api_backup_export(c, body, q):
    """整库备份：SQLite 快照 + 配置 + Obsidian 库（可选媒体）→ 文件库\\07_备份。"""
    include_media = bool(_pick(body, "include_media", default=False))
    return library.backup(include_media=include_media, note=_pick(body, "note", default=""))


def api_backup_import(c, body, q):
    """从备份 zip 还原整库（还原前自动留一份安全备份）。"""
    path = _pick(body, "path", default="")
    restore_vault = bool(_pick(body, "restore_vault", default=True))
    return library.restore(path, restore_vault=restore_vault)


# ---------------------------------------------------------------- AI 穿透 / 整理数据库 / 知识图 / 新会话
def _ai_out(c, entry_id=None, auto=True):
    """导入后按设置自动穿透，失败不影响导入本身。"""
    if not auto or not entry_id:
        return None
    try:
        return aikb.penetrate(c, int(entry_id), use_ai=True)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def api_ai_penetrate(c, body, q):
    entry_id = _pick(body, "entry_id", default=0)
    if not entry_id:
        raise ValueError("缺少 entry_id")
    deep = bool(_pick(body, "deep", default=False))
    ev = "deepen" if deep else str(_pick(body, "event", default="penetrate") or "penetrate")
    return aikb.penetrate(c, int(entry_id), use_ai=bool(_pick(body, "use_ai", default=True)),
                          event=ev,
                          extra_prompt=str(_pick(body, "extra_prompt", default="") or ""))


def api_ai_penetrate_batch(c, body, q):
    ids = _pick(body, "ids", default=None)
    limit = int(_pick(body, "limit", default=5) or 5)
    only_missing = bool(_pick(body, "only_missing", default=True))
    return aikb.penetrate_batch(c, ids=ids, limit=limit, only_missing=only_missing)


def api_ai_scan_plan(c, body, q):
    return aikb.scan_plan(c)


def api_ai_scan_all(c, body, q):
    scope = str(_pick(body, "scope", default="all") or "all")
    offset = int(_pick(body, "offset", default=0) or 0)
    limit = int(_pick(body, "limit", default=6) or 6)
    limit = max(1, min(limit, 40))
    full = bool(_pick(body, "full", default=False))
    use_ai = bool(_pick(body, "use_ai", default=True))
    return aikb.scan_entries(c, scope=scope, offset=offset, limit=limit, full=full, use_ai=use_ai)


def api_ai_ask(c, body, q):
    oid = _pick(body, "organize_id", default=None)
    eid = _pick(body, "entry_id", default=None)
    question = str(_pick(body, "question", default="") or "")
    history = _pick(body, "history", default=[]) or []
    return aikb.ask(c, organize_id=int(oid) if oid else None, entry_id=int(eid) if eid else None,
                    question=question, history=history)


def api_organize_list(c, body, q):
    return {"items": aikb.list_organize(c, q=_q1(q, "q"), kind=_q1(q, "kind"),
                                        limit=int(_q1(q, "limit") or 200))}


def api_organize_get(c, body, q, oid):
    d = aikb.get_organize(c, oid)
    if not d:
        return None
    rows = c.execute("SELECT id,title,kind,format,path,size,created_at FROM outputs WHERE organize_id=? ORDER BY id", (oid,)).fetchall()
    d["outputs"] = [dict(r, file_url="/api/outputs/%d/file" % r["id"]) for r in rows]
    return d


def api_organize_delete(c, body, q, oid):
    aikb.delete_organize(c, oid)
    return {"ok": True}


def api_outputs_list(c, body, q):
    items = aikb.list_outputs(c, limit=int(_q1(q, "limit") or 300))
    kind = _q1(q, "kind")
    if kind:
        items = [x for x in items if kind in (x.get("kind") or "") or kind == (x.get("format") or "")]
    return {"items": items, "dir": aikb.out_dir()}


def api_outputs_delete(c, body, q, oid):
    r = aikb.delete_output(c, oid)
    if r is None:
        return None
    return r


def api_outputs_open(c, body, q):
    target = aikb.out_dir()
    sub = str(_pick(body, "sub", default="") or "").strip()
    if sub and os.path.isdir(os.path.join(target, sub)):
        target = os.path.join(target, sub)
    try:
        if os.name == "nt":
            os.startfile(target)  # noqa: S606
        return {"ok": True, "path": target}
    except Exception as e:  # noqa: BLE001
        raise ValueError("打开失败：%s" % e)


def api_diagram_export(c, body, q):
    fmts = _pick(body, "formats", default=["png"]) or ["png"]
    if isinstance(fmts, str):
        fmts = [x.strip() for x in fmts.split(",") if x.strip()]
    tree = _pick(body, "tree", default=None)
    if isinstance(tree, str) and tree.strip():
        try:
            tree = json.loads(tree)
        except Exception:
            tree = None
    return aikb.export_diagram(
        c,
        entry_id=int(_pick(body, "entry_id", default=0) or 0) or None,
        organize_id=int(_pick(body, "organize_id", default=0) or 0) or None,
        text=str(_pick(body, "text", default="") or ""),
        title=str(_pick(body, "title", default="") or ""),
        tree=tree,
        kind=str(_pick(body, "kind", default="mindmap") or "mindmap"),
        formats=tuple(fmts),
        subtitle=str(_pick(body, "subtitle", default="") or ""),
    )


def api_agent_chat(c, body, q):
    fmts = _pick(body, "formats", default=["png"]) or ["png"]
    if isinstance(fmts, str):
        fmts = [x.strip() for x in fmts.split(",") if x.strip()]
    ids = _pick(body, "entry_ids", default=None) or None
    return aikb.agent_chat(c, str(_pick(body, "message", default="") or ""),
                           history=_pick(body, "history", default=[]) or [],
                           entry_ids=[int(x) for x in ids] if ids else None,
                           attach_text=str(_pick(body, "attach_text", default="") or ""),
                           diagram_kind=_pick(body, "diagram_kind", default=None),
                           formats=tuple(fmts))


def _decode_b64(data):
    import base64
    if not data:
        return b""
    if isinstance(data, str) and data.startswith("data:") and "," in data:
        data = data.split(",", 1)[1]
    return base64.b64decode(data)


def _smart_title(text, title="", fallback="未命名"):
    t = (title or "").strip()
    if t:
        return t[:80]
    for line in (text or "").splitlines():
        line = line.strip()
        if len(line) >= 4:
            return line[:40]
    return fallback


def api_upload(c, body, q):
    """上传单个文件（Word/PDF/图片/TXT/Excel/PPT/网页等）→ 提取文字 → 入库（可自动 AI 穿透）。"""
    name = str(_pick(body, "name", default="") or "未命名")
    try:
        data = _decode_b64(_pick(body, "data", default=""))
    except Exception:
        raise ValueError("文件数据解码失败")
    if not data:
        raise ValueError("文件内容为空")
    if len(data) > 120 * 1024 * 1024:
        raise ValueError("文件超过 120MB 限制")
    raw_dir = os.path.join(aikb.out_dir(), "导入文件")
    os.makedirs(raw_dir, exist_ok=True)
    raw_name = re.sub(r'[\\/:*?"<>|]+', "_", os.path.basename(name))[:80]
    raw_path = ""
    try:
        raw_path = os.path.join(raw_dir, raw_name)
        if os.path.exists(raw_path):
            raw_path = os.path.join(raw_dir, os.path.splitext(raw_name)[0] + "_" + str(int(time.time())) + os.path.splitext(raw_name)[1])
        with open(raw_path, "wb") as f:
            f.write(data)
    except Exception:
        raw_path = ""
    res = documents.extract_bytes(name, data)
    text = (res.get("text") or "").strip()
    if not text:
        raise ValueError("未能从该文件中提取到文字（可能需要 OCR 或文件损坏）")
    given = str(_pick(body, "title", default="") or "").strip()
    base = os.path.splitext(os.path.basename(name))[0].strip()
    title = _smart_title(text, given or (base if base and base not in ("image", "blob", "未命名") else ""), base or "未命名")
    source_type = {"image": "image", "pdf": "pdf", "word": "word", "excel": "excel", "ppt": "ppt",
                   "html": "web", "text": "file"}.get(res.get("kind"), "file")
    category_id = _pick(body, "category_id", default=None)
    eid = db.create_entry(c, title, text, raw_content="", summary="", source_type=source_type,
                          source_url="上传:" + os.path.basename(name), category_id=category_id,
                          tags=_pick(body, "tags", default=None), note="上传导入（%s）" % res.get("kind", "file"))
    out = {"ok": True, "entry_id": eid, "title": title, "kind": res.get("kind"), "chars": len(text),
           "text": text[:4000], "raw_path": raw_path, "pages": res.get("pages")}
    auto = _pick(body, "auto_ai", default=None)
    if auto is None:
        auto = db.get_settings(c).get("features", {}).get("auto_penetrate", True)
    ai = _ai_out(c, eid, auto=bool(auto))
    if ai is not None:
        out["ai"] = ai
    return out


def api_import_web(c, body, q):
    url = str(_pick(body, "url", default="") or "").strip()
    if not url:
        raise ValueError("请填写网页地址")
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    res = documents.fetch_web(url)
    text = (res.get("text") or "").strip()
    if not text:
        raise ValueError("网页没有抓取到正文")
    title = _smart_title(text, _pick(body, "title", default=""), res.get("title") or url[:40])
    eid = db.create_entry(c, title, text, raw_content="", summary="", source_type="web",
                          source_url=url, note="网页抓取导入")
    out = {"ok": True, "entry_id": eid, "title": title, "chars": len(text), "text": text[:4000], "url": url}
    auto = _pick(body, "auto_ai", default=None)
    if auto is None:
        auto = db.get_settings(c).get("features", {}).get("auto_penetrate", True)
    ai = _ai_out(c, eid, auto=bool(auto))
    if ai is not None:
        out["ai"] = ai
    return out


def api_voice_transcribe(c, body, q):
    """新会话语音输入：浏览器录音（webm/wav base64）→ faster-whisper 转写 → 返回文字。"""
    raw = _decode_b64(_pick(body, "data", default=""))
    if not raw:
        raise ValueError("没有收到录音数据")
    if len(raw) > 60 * 1024 * 1024:
        raise ValueError("录音过大")
    vdir = os.path.join(db.DATA_DIR, "voice")
    os.makedirs(vdir, exist_ok=True)
    ext = os.path.splitext(str(_pick(body, "name", default="") or ""))[1].lower() or ".webm"
    if ext not in (".webm", ".wav", ".mp3", ".m4a", ".ogg"):
        ext = ".webm"
    vp = os.path.join(vdir, "voice_%s%s" % (time.strftime("%Y%m%d_%H%M%S"), ext))
    with open(vp, "wb") as f:
        f.write(raw)
    cfg = db.get_settings(c)
    res = media.transcribe(vp, cfg)
    text = (res.get("text") or "").strip() if isinstance(res, dict) else str(res or "").strip()
    return {"ok": True, "text": text, "path": vp}


def _serve_output_file(self, oid):
    """GET /api/outputs/<id>/file：内联返回产出文件（图片直接预览，PDF 浏览器内打开）。"""
    c = conn()
    try:
        r = c.execute("SELECT * FROM outputs WHERE id=?", (int(oid),)).fetchone()
    finally:
        c.close()
    if not r:
        return self._json(404, {"error": "文件记录不存在"})
    fp = r["path"]
    root = os.path.abspath(aikb.out_dir()).lower() + os.sep
    if not fp or not os.path.abspath(fp).lower().startswith(root) or not os.path.isfile(fp):
        return self._json(404, {"error": "文件不存在"})
    ext = os.path.splitext(fp)[1].lower()
    ctype = DOWNLOAD_TYPES.get(ext, "application/octet-stream")
    with open(fp, "rb") as f:
        data = f.read()
    self.send_response(200)
    self.send_header("Content-Type", ctype)
    self.send_header("Content-Length", str(len(data)))
    self.send_header("Cache-Control", "no-store")
    self.end_headers()
    try:
        self.wfile.write(data)
    except (BrokenPipeError, ConnectionResetError):
        pass



# ================================================================ v1.9.0: 自由模板 / 图片OCR
SKILL_MAX = 8


def _skill_row(r):
    return {"id": r["id"], "name": r["name"], "icon": r["icon"] or "✨", "description": r["description"] or "",
            "prompt": r["prompt"] or "", "source": r["source"] or "user",
            "created_at": r["created_at"], "updated_at": r["updated_at"]}


def _skills_all(c):
    return [_skill_row(r) for r in c.execute("SELECT * FROM skills ORDER BY id").fetchall()]


def api_skills_list(c, body, q):
    return {"items": _skills_all(c), "max": SKILL_MAX}


def api_skill_save(c, body, q):
    sid = int(_pick(body, "id", default=0) or 0)
    name = str(_pick(body, "name", default="") or "").strip()[:60]
    icon = str(_pick(body, "icon", default="") or "✨").strip()[:4] or "✨"
    desc = str(_pick(body, "description", default="") or "").strip()[:300]
    prompt = str(_pick(body, "prompt", default="") or "").strip()
    if len(prompt) < 10:
        raise ValueError("方法与约束至少写 10 个字")
    if len(prompt) > 6000:
        raise ValueError("方法与约束太长（最多 6000 字）")
    if not name:
        name = "自由模板" + str(len(_skills_all(c)) + 1)
    now = db.now_iso()
    if sid:
        r = c.execute("SELECT id FROM skills WHERE id=?", (sid,)).fetchone()
        if not r:
            raise ValueError("模板不存在")
        c.execute("UPDATE skills SET name=?,icon=?,description=?,prompt=?,updated_at=? WHERE id=?",
                  (name, icon, desc, prompt, now, sid))
        c.commit()
        rid = sid
    else:
        n = c.execute("SELECT COUNT(*) n FROM skills").fetchone()["n"]
        if n >= SKILL_MAX:
            raise ValueError("自由模板最多 %d 个，请先删除一个再新建" % SKILL_MAX)
        cur = c.execute("INSERT INTO skills(name,icon,description,prompt,source,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                        (name, icon, desc, prompt, "user", now, now))
        c.commit()
        rid = cur.lastrowid
    r = c.execute("SELECT * FROM skills WHERE id=?", (rid,)).fetchone()
    return {"ok": True, "item": _skill_row(r), "max": SKILL_MAX}


def api_skill_delete(c, body, q, sid):
    c.execute("DELETE FROM skills WHERE id=?", (sid,))
    c.commit()
    return {"ok": True}


def _skill_offline(entry, skill):
    from textlib import extract_keywords
    content = (entry.get("content") or "").strip()
    title = entry.get("title") or "未命名"
    kws = extract_keywords(title + "\n" + content, topk=8)
    out = ["## " + title, "", "**技能：%s %s**" % (skill.get("icon") or "", skill.get("name") or ""), ""]
    if skill.get("description"):
        out += ["> " + skill["description"], ""]
    out += ["### 核心要点", ""]
    sents = [x.strip() for x in re.split(r"(?<=[。！？!?；;\n])", content) if len(x.strip()) >= 12]
    for x in sents[:8]:
        out.append("- " + x[:160])
    out += ["", "### 关键概念", "", "、".join(kws[:8]) if kws else "原文未提取到关键词", "",
            "### 原文依据", "", "> " + (sents[0][:200] if sents else "原文未提及"), ""]
    return "\n".join(out)


def api_skill_apply(c, body, q, sid):
    row = c.execute("SELECT * FROM skills WHERE id=?", (sid,)).fetchone()
    if not row:
        raise ValueError("模板不存在")
    skill = _skill_row(row)
    ids = _pick(body, "entry_ids", default=[]) or []
    if isinstance(ids, str):
        ids = [int(x) for x in ids.split(",") if x.strip().isdigit()]
    ids = [int(x) for x in ids if str(x).isdigit()][:12]
    if not ids:
        raise ValueError("请至少选择一篇文档")
    cfg = db.get_settings(c)
    use_ai = llm.is_configured(cfg)
    parts, mode = [], "offline"
    for eid in ids:
        entry = db.get_entry(c, eid)
        if not entry:
            continue
        content = (entry.get("content") or "").strip()
        title = entry.get("title") or "未命名"
        reply = ""
        if use_ai:
            sys = ("你是一个严格的文档整理引擎。必须严格按用户提供的「自由模板」方法与约束整理文档："
                   "完整执行其中的步骤、规则、输出格式与禁止事项；只依据原文事实，不得编造；"
                   "原文没有的信息明确写「原文未提及」。直接输出整理后的成品（Markdown），不要寒暄。")
            usr = ("【自由模板：%s】\n说明：%s\n\n方法与约束：\n%s\n\n【文档标题】%s\n【文档正文】\n%s\n\n"
                   "请按这套技能整理上面这篇文档，输出完整成品。" % (
                       skill["name"], skill["description"], skill["prompt"], title, content[:9000]))
            try:
                r = llm.chat(cfg, [{"role": "system", "content": sys}, {"role": "user", "content": usr}],
                             max_tokens=4000, temperature=0.4)
                if isinstance(r, dict):
                    r = r.get("content") or r.get("text") or ""
                reply = str(r or "").strip()
            except Exception as e:  # noqa: BLE001
                print("[skill] AI 失败:", e)
        if reply:
            mode = "ai"
        else:
            reply = _skill_offline(entry, skill)
        parts.append("---\n\n# 文档：%s\n\n%s" % (title, reply))
    if not parts:
        raise ValueError("没有找到可整理的文档")
    full = ("# 【%s】%s · 自由模板整理成品\n\n> 技能：%s ｜ 文档数：%d ｜ 模式：%s\n\n%s" % (
        skill["name"], skill["icon"], skill["name"], len(parts), "AI" if mode == "ai" else "离线引擎", "\n\n".join(parts)))
    out = {"ok": True, "title": "【%s】整理成品" % skill["name"], "content": full, "mode": mode,
           "organize_id": None, "entry_id": None, "path": ""}
    if _pick(body, "save", default=True):
        title = "【%s】整理成品_%s" % (skill["name"], time.strftime("%Y%m%d_%H%M%S"))
        eid = db.create_entry(c, title, full, raw_content=full, summary="",
                              source_type="skill", note="自由模板整理：" + skill["name"])
        out["entry_id"] = eid
        out["title"] = title
        try:
            fn = re.sub(r'[\\/:*?"<>|]+', "_", title)[:70] + ".md"
            saved = library.save_text("skill", fn, full)
            out["path"] = (saved.get("path") if isinstance(saved, dict) else saved) or ""
        except Exception as e:  # noqa: BLE001
            print("[skill] 保存文件失败:", e)
        try:
            org = aikb.penetrate(c, eid, use_ai=False, event="organize")
            out["organize_id"] = (org or {}).get("organize_id")
        except Exception as e:  # noqa: BLE001
            print("[skill] 归档整理数据库失败:", e)
        # 分发给前端后刷新侧栏
        out["skills"] = _skills_all(c)
    return out


def api_ocr(c, body, q):
    """图片转文本：base64 图片 → Windows OCR → 返回文字（不直接入库，由前端确认后保存）。"""
    name = str(_pick(body, "name", default="") or "image.png")
    try:
        data = _decode_b64(_pick(body, "data", default=""))
    except Exception:
        raise ValueError("图片数据解码失败")
    if not data:
        raise ValueError("图片内容为空")
    if len(data) > 30 * 1024 * 1024:
        raise ValueError("图片超过 30MB 限制")
    res = documents.extract_bytes(name, data)
    text = (res.get("text") or "").strip()
    if not text:
        raise ValueError("未能从图片中识别到文字（请尝试更清晰、文字更大的图片）")
    return {"ok": True, "text": text[:60000], "chars": len(text), "name": os.path.basename(name),
            "kind": res.get("kind")}


def api_assetpack(c, body, q):
    """产出资产包：把文本库 / 整理库 / 知识架构 / 图谱打成可分享、可导入的 zip。"""
    opts = body if isinstance(body, dict) else {}
    res = assetpack.build(c, opts)
    return res


# ---------------------------------------------------------------- router
# ---------------------------------------------------------------- 知识树 knowtree
def api_kt_tree(c, body, q):
    return knowtree.tree(c)


def api_kt_overview(c, body, q):
    return knowtree.stats(c)


def api_kt_domain(c, body, q):
    domain = (q.get("domain") or [""])[0]
    return knowtree.domain_detail(c, domain)


def api_kt_topic(c, body, q):
    domain = (q.get("domain") or [""])[0]
    topic = (q.get("topic") or [""])[0]
    return knowtree.topic_detail(c, domain, topic)


def api_kt_synth(c, body, q):
    domain = body.get("domain") or (q.get("domain") or [""])[0]
    topic = body.get("topic") or (q.get("topic") or [""])[0]
    return knowtree.synth_topic(c, domain, topic)


def api_kt_synth_batch(c, body, q):
    return knowtree.synth_batch_start(min_points=int(body.get("min_points") or 3),
                                      limit=(int(body["limit"]) if body.get("limit") else None),
                                      workers=int(body.get("workers") or 3),
                                      refresh=bool(body.get("refresh", False)))


def api_kt_synth_status(c, body, q):
    return knowtree.synth_status()


def api_kt_synth_stop(c, body, q):
    return knowtree.synth_stop()


def api_kt_synth_pending(c, body, q):
    min_points = int((q.get("min_points") or ["3"])[0])
    rows = knowtree.synth_pending(c, min_points)
    return {"count": len(rows), "topics": rows[:60]}


def api_kt_point(c, body, q, pid):
    return knowtree.point_detail(c, pid)


def api_kt_orbit(c, body, q):
    return knowtree.orbit_graph(c)


def api_kt_search(c, body, q):
    kw = body.get("q") or (q.get("q") or [""])[0] or body.get("kw") or ""
    domain = body.get("domain") or (q.get("domain") or [""])[0]
    topic = body.get("topic") or (q.get("topic") or [""])[0]
    limit = body.get("limit") or (q.get("limit") or [30])[0]
    offset = body.get("offset") or (q.get("offset") or [0])[0]
    return knowtree.search_points(c, kw, domain, topic, limit, offset)


def api_kt_branch_create(c, body, q):
    return knowtree.create_branch(c, body.get("domain") or "", body.get("topic") or "",
                                  body.get("color") or "")


def api_kt_branch_update(c, body, q):
    return knowtree.update_branch(c, body.get("domain") or "", body.get("topic") or "",
                                  body.get("new_topic"), body.get("color"))


def api_kt_branch_delete(c, body, q):
    return knowtree.delete_branch(c, body.get("domain") or "", body.get("topic") or "")


def api_kt_point_move(c, body, q):
    return knowtree.move_points(c, body.get("ids") or [], body.get("target_domain") or "",
                                body.get("target_topic") or "")


def api_kt_topic_move(c, body, q):
    return knowtree.move_topic(c, body.get("domain") or "", body.get("topic") or "",
                               body.get("target_domain") or "", body.get("target_topic") or "")


def api_kt_build(c, body, q):
    ids = body.get("ids")
    if ids:
        ids = [int(i) for i in ids]
    return knowtree.build_start(ids=ids, limit=int(body.get("limit") or 20),
                                only_missing=bool(body.get("only_missing", True)),
                                use_ai=bool(body.get("use_ai", True)))


def api_kt_status(c, body, q):
    return knowtree.build_status()


def api_kt_stop(c, body, q):
    return knowtree.build_stop()


def api_kt_docs(c, body, q):
    return {"docs": knowtree.docs_status(c)}


def api_kt_decompose(c, body, q, eid):
    e = db.get_entry(c, eid)
    if not e:
        return None
    n = knowtree.decompose_entry(c, e, force=bool((body or {}).get("force")))
    return {"ok": True, "points": n}


# ---------------------------------------------------------------- 知识库智能体（对话窗口 / MCP / API）
def api_ai_chat(c, body, q):
    msg = str(_pick(body, "message", default="") or "").strip()
    if not msg:
        raise ValueError("消息为空")
    return aiagent.chat(c, msg, history=_pick(body, "history", default=[]) or [])


def api_ai_answer(c, body, q):
    qq = str(_pick(body, "question", default="") or _q1(q, "q") or "").strip()
    if not qq:
        raise ValueError("问题为空")
    return aiagent.answer(c, qq, top_k=int(_pick(body, "top_k", default=8) or 8))


def api_ai_search(c, body, q):
    query = str(_pick(body, "query", default="") or _q1(q, "q") or "").strip()
    return knowtree.search(c, query, limit=int(_q1(q, "limit") or _pick(body, "limit", default=10) or 10))


def api_ai_kb_add(c, body, q):
    return knowtree.add_manual_point(
        c,
        title=str(_pick(body, "title", default="") or ""),
        thesis=str(_pick(body, "thesis", default="") or ""),
        body=str(_pick(body, "body", default="") or ""),
        domain=str(_pick(body, "domain", default="未分类") or "未分类"),
        topic=str(_pick(body, "topic", default="综合") or "综合"),
        tags=_pick(body, "tags", default=[]) or [],
        questions=_pick(body, "questions", default=[]) or [],
        importance=_pick(body, "importance", default=3) or 3,
        entry_id=int(_pick(body, "entry_id", default=0) or 0),
        force=bool(_pick(body, "force", default=False)),
    )


def api_ai_kb_tree(c, body, q):
    d = knowtree.tree(c)
    if isinstance(d, dict):
        d = dict(d)
        d["ok"] = True
        return d
    return {"ok": True, "domains": [], "stats": {}}


def api_ai_kb_point(c, body, q, pid):
    d = knowtree.point_detail(c, pid)
    if not d:
        return {"ok": False, "error": "知识点不存在"}
    return {"ok": True, "point": d}


def api_kt_reclassify(c, body, q):
    use_ai = bool(body.get("use_ai", True))
    refresh_weak = bool(body.get("refresh_weak", False))
    return knowtree.reclassify_unclassified(c, use_ai=use_ai, refresh_weak=refresh_weak)


def api_kt_doc_points(c, body, q, eid):
    return {"points": knowtree._doc_points_brief(c, int(eid))}


def api_syn_make(c, body, q):
    topic = str(_pick(body, "topic", default="") or _q1(q, "topic") or "").strip()
    if not topic:
        raise ValueError("主题为空")
    mode = str(_pick(body, "mode", default="auto") or "auto")
    save = bool(_pick(body, "save", default=True))
    max_sources = int(_pick(body, "max_sources", default=18) or 18)
    return synthesizer.synthesize(c, topic, mode=mode, save=save, max_sources=max_sources)


def api_syn_history(c, body, q):
    return {"history": synthesizer.list_history(c, limit=60)}


def api_syn_get(c, body, q, sid):
    d = synthesizer.get_syn(c, int(sid))
    if not d:
        return {"ok": False, "error": "不存在"}
    return d


def api_syn_save(c, body, q, sid):
    cat = _pick(body, "category_id", default=None)
    return synthesizer.save_as_entry(c, int(sid), category_id=cat)


def api_syn_suggest(c, body, q):
    theme = str(_pick(body, "theme", default="") or "")
    return {"suggestions": synthesizer.topic_suggestions(c, theme, limit=10)}


_CAT_JOB = {"running": False, "done": 0, "total": 0, "updated": 0, "error": "", "mode": ""}


def api_cat_status(c, body, q):
    d = dict(_CAT_JOB)
    d["left"] = c.execute(
        "SELECT COUNT(*) FROM entries WHERE status='active' AND is_derived=0 "
        "AND (category_id IS NULL OR category_id='')").fetchone()[0]
    return d


def api_cat_all(c, body, q):
    """把所有未归类的原文按内容归入分类。同步执行（批量 LLM，全库约几分钟）。"""
    use_ai = bool(_pick(body, "use_ai", default=True))
    limit = int(_pick(body, "limit", default=0) or 0)
    _CAT_JOB.update({"running": True, "done": 0, "total": 0, "updated": 0, "error": ""})
    try:
        def _pg(p):
            _CAT_JOB.update({"done": p.get("done", 0), "total": p.get("total", 0)})
        r = categorizer.classify_entries(c, batch_size=24, use_ai=use_ai, progress=_pg, limit=limit)
        _CAT_JOB.update({"running": False, "updated": r.get("updated", 0), "mode": r.get("mode", ""),
                         "done": r.get("total", 0), "total": r.get("total", 0)})
        return r
    except Exception as ex:  # noqa: BLE001
        _CAT_JOB.update({"running": False, "error": str(ex)})
        raise


def api_kt_duplicates(c, body, q):
    th = _q1(q, "threshold") or _pick(body, "threshold", default=0.85) or 0.85
    return knowtree.find_duplicates(c, threshold=th)


def api_kt_dedup_delete(c, body, q):
    ids = _pick(body, "ids", default=[]) or []
    if isinstance(ids, (int, str)):
        ids = [ids]
    return knowtree.delete_points(c, ids)


def api_kt_dedup_merge(c, body, q):
    keep = _pick(body, "keep", default=None)
    if keep is None:
        raise ValueError("缺少 keep（保留的知识点 id）")
    remove = _pick(body, "remove", default=[]) or []
    return knowtree.merge_points(c, keep, remove)


def api_ai_split(c, body, q):
    text = str(_pick(body, "text", default="") or "").strip()
    if not text:
        raise ValueError("文本为空")
    return knowtree.decompose_text(
        c, text,
        title=str(_pick(body, "title", default="") or ""),
        use_ai=bool(_pick(body, "use_ai", default=True)),
    )


# ---------------------------------------------------------------- 外部能力接入（v1.20）
def _integrations():
    import integrations
    integrations.ensure_dirs()
    return integrations


def api_int_capabilities(c, body, q):
    return _integrations().capabilities()


def api_int_md_convert(c, body, q):
    src = str(_pick(body, "source", default="") or "").strip()
    if not src:
        raise ValueError("请给出文件路径或网址")
    got = _integrations().md_convert(src, save_name=str(_pick(body, "name", default="") or ""))
    if _pick(body, "save", default=False):
        eid = db.create_entry(c, got["title"], got["markdown"], source_type="file" if got["kind"] == "file" else "web",
                              source_url=(src if got["kind"] == "url" else ""), platform=got.get("engine") or "",
                              note="MarkItDown 转换入库")
        got["entry_id"] = eid
    return got


def api_int_vault_sync(c, body, q):
    return _integrations().vault_sync(c, with_points=bool(_pick(body, "with_points", default=True)),
                                      limit_entries=int(_pick(body, "limit", default=0) or 0))


def api_int_vault_status(c, body, q):
    return _integrations().qmd_health()


def api_int_qmd_search(c, body, q):
    query = str(_pick(body, "query", "q", default="") or _q1(q, "query") or _q1(q, "q") or "").strip()
    return _integrations().qmd_search(query, limit=int(_pick(body, "limit", default=10) or 10),
                                      mode=str(_pick(body, "mode", default="auto") or "auto"))


def api_int_qmd_update(c, body, q):
    return _integrations().qmd_update()


def api_int_qmd_embed(c, body, q):
    """启动后台向量化：立刻返回，不把请求挂住几十分钟。"""
    return _integrations().qmd_embed_async(force=bool(_pick(body, "force", default=False)))


def api_int_qmd_embed_state(c, body, q):
    return _integrations().qmd_embed_state()


def api_int_qmd_progress(c, body, q):
    return _integrations().qmd_progress()


def api_int_publish_status(c, body, q):
    return _integrations().publish_state()


def api_int_publish_trigger(c, body, q):
    return _integrations().publish_async()


def api_int_skills_list(c, body, q):
    return _integrations().skills_list()


def api_int_skill_read(c, body, q):
    name = str(_pick(body, "name", default="") or _q1(q, "name") or "").strip()
    return _integrations().skill_read(name)


def api_int_skill_asset(c, body, q):
    name = str(_pick(body, "name", default="") or _q1(q, "name") or "").strip()
    rel = str(_pick(body, "rel", default="") or _q1(q, "rel") or "").strip()
    return _integrations().skill_asset(name, rel)


def api_ingest_url(c, body, q):
    """粘贴网址直接入库（X 帖子含图文 / 通用网页 / 视频页）。"""
    import ingest_url
    raw = str(_pick(body, "text", "url", default="") or "").strip()
    if not raw:
        raise ValueError("请粘贴网址")
    res = ingest_url.ingest(
        c, raw,
        want_images=bool(_pick(body, "images", default=True)),
        download_video=bool(_pick(body, "video", default=False)),
        category_id=_pick(body, "category_id", default=None),
        force=bool(_pick(body, "force", default=False)),
        per_url=bool(_pick(body, "per_url", default=False)),
    )
    ids = [r["entry_id"] for r in res.get("results") or [] if r.get("entry_id")]
    # 入库后按需自动穿透整理
    auto = _pick(body, "auto_kt", default=True)
    if auto and ids:
        started = []
        for eid in ids:
            row = c.execute("SELECT COUNT(*) FROM kt_docs WHERE entry_id=? AND status='done'", (eid,)).fetchone()
            if row and row[0]:
                continue
            try:
                knowtree.build_start(ids=[eid], limit=1, only_missing=True, use_ai=True)
                started.append(eid)
            except Exception as exc:  # noqa: BLE001
                res.setdefault("warnings", []).append("穿透整理未启动 %s: %s" % (eid, exc))
        res["build_started"] = started
    # 入库即发布：后台写进 Obsidian 镜像并刷新 QMD 索引，让 agent 的混合检索立刻能搜到新内容
    if ids:
        try:
            import integrations as _ig
            res["publish"] = _ig.publish_async()
        except Exception as exc:  # noqa: BLE001
            res.setdefault("warnings", []).append("镜像同步未启动: %s" % exc)
    return res


def api_entry_media(c, body, q, entry_id):
    return {"media": _media_public(db.list_entry_media(c, entry_id))}


# ---------------------------------------------------------------- 能力中心（v1.22）
def _abilities():
    import abilities
    return abilities


def api_cap_list(c, body, q):
    """能力清单：分组 + 每个能力的参数 schema + 外部库就绪状态。"""
    A = _abilities()
    grp = str(_pick(body, "group", default="") or _q1(q, "group") or "").strip()
    return {"ok": True, "caps": A.caps(grp or None), "groups": A.groups(),
            "readiness": A.readiness(), "count": len(A.caps(grp or None))}


def api_cap_readiness(c, body, q):
    return {"ok": True, "readiness": _abilities().readiness()}


def api_cap_run(c, body, q):
    """执行一个能力。args 可整体传入，也可把参数平铺在 body 上。"""
    A = _abilities()
    name = str(_pick(body, "cap", "name", default="") or _q1(q, "cap") or "").strip()
    args = _pick(body, "args", default=None)
    if not isinstance(args, dict):
        args = {k: v for k, v in (body or {}).items() if k not in ("cap", "name", "args")}
    return A.run(name, args, conn=c)


def api_cap_selftest(c, body, q):
    return _abilities().selftest()


ROUTES = [
    ("GET", r"/api/cap/list", api_cap_list),
    ("GET", r"/api/cap/readiness", api_cap_readiness),
    ("POST", r"/api/cap/run", api_cap_run),
    ("GET", r"/api/cap/selftest", api_cap_selftest),
    ("POST", r"/api/ingest/url", api_ingest_url),
    ("GET", r"/api/int/capabilities", api_int_capabilities),
    ("POST", r"/api/int/md", api_int_md_convert),
    ("POST", r"/api/int/vault/sync", api_int_vault_sync),
    ("GET", r"/api/int/vault/status", api_int_vault_status),
    ("POST", r"/api/int/qmd/search", api_int_qmd_search),
    ("GET", r"/api/int/qmd/search", api_int_qmd_search),
    ("POST", r"/api/int/qmd/update", api_int_qmd_update),
    ("POST", r"/api/int/qmd/embed", api_int_qmd_embed),
    ("GET", r"/api/int/qmd/progress", api_int_qmd_progress),
    ("GET", r"/api/int/publish/status", api_int_publish_status),
    ("POST", r"/api/int/publish", api_int_publish_trigger),
    ("GET", r"/api/int/qmd/embed", api_int_qmd_embed_state),
    ("GET", r"/api/int/skills", api_int_skills_list),
    ("GET", r"/api/int/skill", api_int_skill_read),
    ("GET", r"/api/int/skill/asset", api_int_skill_asset),
    ("GET", r"/api/entries/(\d+)/media", api_entry_media),
    ("GET", r"/api/kt/tree", api_kt_tree),
    ("GET", r"/api/kt/overview", api_kt_overview),
    ("GET", r"/api/kt/domain", api_kt_domain),
    ("GET", r"/api/kt/topic", api_kt_topic),
    ("GET", r"/api/kt/orbit", api_kt_orbit),
    ("GET", r"/api/kt/search", api_kt_search),
    ("POST", r"/api/kt/search", api_kt_search),
    ("POST", r"/api/kt/branch/create", api_kt_branch_create),
    ("POST", r"/api/kt/branch/update", api_kt_branch_update),
    ("POST", r"/api/kt/branch/delete", api_kt_branch_delete),
    ("POST", r"/api/kt/point/move", api_kt_point_move),
    ("POST", r"/api/kt/topic/move", api_kt_topic_move),
    ("POST", r"/api/kt/topic/synth", api_kt_synth),
    ("POST", r"/api/kt/synth/batch", api_kt_synth_batch),
    ("GET", r"/api/kt/synth/status", api_kt_synth_status),
    ("GET", r"/api/kt/synth/pending", api_kt_synth_pending),
    ("POST", r"/api/kt/synth/stop", api_kt_synth_stop),
    ("GET", r"/api/kt/points/(\d+)", api_kt_point),
    ("POST", r"/api/kt/build", api_kt_build),
    ("GET", r"/api/kt/status", api_kt_status),
    ("POST", r"/api/kt/stop", api_kt_stop),
    ("GET", r"/api/kt/docs", api_kt_docs),
    ("POST", r"/api/kt/decompose/(\d+)", api_kt_decompose),
    ("POST", r"/api/ai/chat", api_ai_chat),
    ("POST", r"/api/ai/answer", api_ai_answer),
    ("GET", r"/api/ai/search", api_ai_search),
    ("POST", r"/api/ai/search", api_ai_search),
    ("POST", r"/api/ai/kb/add", api_ai_kb_add),
    ("GET", r"/api/ai/kb/tree", api_ai_kb_tree),
    ("GET", r"/api/ai/kb/point/(\d+)", api_ai_kb_point),
    ("GET", r"/api/kt/duplicates", api_kt_duplicates),
    ("POST", r"/api/kt/reclassify", api_kt_reclassify),
    ("POST", r"/api/syn/make", api_syn_make),
    ("GET", r"/api/syn/history", api_syn_history),
    ("GET", r"/api/syn/(\d+)", api_syn_get),
    ("POST", r"/api/syn/(\d+)/save", api_syn_save),
    ("GET", r"/api/syn/suggest", api_syn_suggest),
    ("POST", r"/api/cat/all", api_cat_all),
    ("GET", r"/api/cat/status", api_cat_status),
    ("GET", r"/api/kt/doc/(\d+)/points", api_kt_doc_points),
    ("POST", r"/api/kt/duplicates/delete", api_kt_dedup_delete),
    ("POST", r"/api/kt/duplicates/merge", api_kt_dedup_merge),
    ("POST", r"/api/ai/split", api_ai_split),
    ("GET", r"/api/health", api_health),
    ("GET", r"/api/stats", api_stats),
    ("GET", r"/api/entries", api_entries_list),
    ("POST", r"/api/entries", api_entry_create),
    ("GET", r"/api/entries/(\d+)", api_entry_get),
    ("PUT", r"/api/entries/(\d+)", api_entry_update),
    ("DELETE", r"/api/entries/(\d+)", api_entry_delete),
    ("POST", r"/api/entries/(\d+)/speakers", api_entry_speakers),
    ("GET", r"/api/entries/(\d+)/versions", api_entry_versions),
    ("POST", r"/api/entries/(\d+)/restore", api_entry_restore),
    ("GET", r"/api/categories", api_categories),
    ("POST", r"/api/categories", api_category_create),
    ("PUT", r"/api/categories/(\d+)", api_category_update),
    ("DELETE", r"/api/categories/(\d+)", api_category_delete),
    ("GET", r"/api/tags", api_tags),
    ("GET", r"/api/orgchart", api_orgchart),
    ("POST", r"/api/clean", api_clean),
    ("GET", r"/api/skills", api_skills_list),
    ("POST", r"/api/skills", api_skill_save),
    ("DELETE", r"/api/skills/(\d+)", api_skill_delete),
    ("POST", r"/api/skills/(\d+)/apply", api_skill_apply),
    ("POST", r"/api/ocr", api_ocr),
    ("POST", r"/api/assetpack", api_assetpack),
    ("POST", r"/api/mindmap", api_mindmap),
    ("POST", r"/api/combine", api_combine),
    ("POST", r"/api/brainstorm", api_brainstorm),
    ("POST", r"/api/platform", api_platform),
    ("GET", r"/api/settings", api_settings_get),
    ("POST", r"/api/settings", api_settings_set),
    ("POST", r"/api/settings/test", api_settings_test),
    ("POST", r"/api/transcribe", api_transcribe_start),
    ("GET", r"/api/jobs", api_jobs_list),
    ("GET", r"/api/jobs/(\d+)", api_job_get),
    ("POST", r"/api/jobs/(\d+)/save", api_job_save),
    ("DELETE", r"/api/jobs/(\d+)", api_job_delete),
    ("POST", r"/api/export", api_export),
    ("POST", r"/api/scan", api_scan),
    ("GET", r"/api/scan/folders", api_scan_folders),
    ("POST", r"/api/import", api_import_files),
    ("GET", r"/api/folders", api_folders_list),
    ("POST", r"/api/folders", api_folders_add),
    ("POST", r"/api/folders/scan", api_folders_scan),
    ("POST", r"/api/folders/import", api_folders_import),
    ("DELETE", r"/api/folders/(\d+)", api_folders_delete),
    ("POST", r"/api/bulk/delete", api_bulk_delete),
    ("POST", r"/api/bulk/update", api_bulk_update),
    ("POST", r"/api/bulk/combine", api_bulk_combine),
    ("POST", r"/api/export/entries", api_export_entries),
    ("POST", r"/api/open", api_open_path),
    ("POST", r"/api/file/preview", api_preview_file),
    ("POST", r"/api/file/image", api_file_image),
    ("POST", r"/api/dirs", api_list_dirs),
    ("GET", r"/api/speakers", api_speakers_list),
    ("POST", r"/api/speakers/entries", api_speaker_entries),
    ("POST", r"/api/speakers/rebuild", api_speakers_rebuild),
    ("POST", r"/api/dispatch", api_dispatch),
    ("GET", r"/api/executors", api_executors),
    ("GET", r"/api/mas/projects", api_mas_projects),
    ("POST", r"/api/mas/projects", api_mas_create),
    ("POST", r"/api/mas/delete", api_mas_delete),
    ("GET", r"/api/mas/state", api_mas_state),
    ("POST", r"/api/mas/materials", api_mas_materials),
    ("POST", r"/api/mas/run", api_mas_run),
    ("GET", r"/api/mas/progress", api_mas_progress),
    ("GET", r"/api/mas/artifacts", api_mas_artifacts),
    ("GET", r"/api/mas/artifact", api_mas_artifact),
    ("GET", r"/api/kn/tree", api_kn_tree),
    ("GET", r"/api/kn/logs", api_kn_logs),
    ("GET", r"/api/kn/nodes/(\d+)", api_kn_node_get),
    ("POST", r"/api/kn/nodes", api_kn_node_create),
    ("PUT", r"/api/kn/nodes/(\d+)", api_kn_node_update),
    ("DELETE", r"/api/kn/nodes/(\d+)", api_kn_node_delete),
    ("POST", r"/api/kn/links", api_kn_link_create),
    ("DELETE", r"/api/kn/links/(\d+)", api_kn_link_delete),
    ("POST", r"/api/kn/import", api_kn_import),
    ("POST", r"/api/kn/refine/(\d+)", api_kn_refine),
    ("POST", r"/api/kn/merge", api_kn_merge),
    ("GET", r"/api/kn/export", api_kn_export),
    ("POST", r"/api/kn/logs", api_kn_note),
    ("GET", r"/api/kn/graph", api_kn_graph),
    ("POST", r"/api/kn/autobuild", api_kn_autobuild),
    ("POST", r"/api/kn/outline", api_kn_outline),
    ("GET", r"/api/kn/domains", api_kn_domains),
    ("POST", r"/api/kn/domain/rename", api_kn_domain_rename),
    ("POST", r"/api/pipeline", api_pipeline),
    ("POST", r"/api/restructure", api_restructure),
    ("GET", r"/api/engines", api_engines),
    ("POST", r"/api/graph/export", api_graph_export),
    ("GET", r"/api/lib", api_lib_info),
    ("POST", r"/api/lib/save", api_lib_save),
    ("POST", r"/api/lib/open", api_lib_open),
    ("POST", r"/api/backup/export", api_backup_export),
    ("POST", r"/api/backup/import", api_backup_import),
    ("POST", r"/api/ai/penetrate", api_ai_penetrate),
    ("GET", r"/api/ai/scan-plan", api_ai_scan_plan),
    ("POST", r"/api/ai/scan-all", api_ai_scan_all),
    ("POST", r"/api/ai/penetrate/batch", api_ai_penetrate_batch),
    ("POST", r"/api/ai/ask", api_ai_ask),
    ("GET", r"/api/organize", api_organize_list),
    ("GET", r"/api/organize/(\d+)", api_organize_get),
    ("DELETE", r"/api/organize/(\d+)", api_organize_delete),
    ("GET", r"/api/outputs", api_outputs_list),
    ("DELETE", r"/api/outputs/(\d+)", api_outputs_delete),
    ("POST", r"/api/outputs/open", api_outputs_open),
    ("POST", r"/api/diagram/export", api_diagram_export),
    ("POST", r"/api/agent/chat", api_agent_chat),
    ("POST", r"/api/upload", api_upload),
    ("POST", r"/api/import/web", api_import_web),
    ("POST", r"/api/voice/transcribe", api_voice_transcribe),
]

import re as _re


def dispatch(method, path, query, body):
    for m, pat, fn in ROUTES:
        if m != method:
            continue
        mm = _re.fullmatch(pat, path)
        if mm:
            args = [int(g) for g in mm.groups()]
            c = conn()
            try:
                return fn(c, body or {}, query, *args)
            finally:
                c.close()
    return "__404__"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, data, ctype="application/json; charset=utf-8"):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, status, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False, default=str))

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8-sig"))
        except Exception:
            raise ValueError("请求体不是合法的 JSON")

    def _handle(self, method):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if method == "GET" and path == "/api/lib/file":
            return self._serve_lib_file(query)
        if method == "GET" and re.fullmatch(r"/api/outputs/\d+/file", path):
            return _serve_output_file(self, path.split("/")[-2])
        if path.startswith("/api/"):
            try:
                body = self._read_body()
                result = dispatch(method, path, query, body)
                if result == "__404__":
                    return self._json(404, {"error": "接口不存在", "path": path})
                if result is None:
                    return self._json(404, {"error": "对象不存在", "path": path})
                return self._json(200, result)
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                return self._json(500, {"error": f"{type(e).__name__}: {e}"})
        # 静态文件
        if method != "GET":
            return self._json(405, {"error": "method not allowed"})
        if path.startswith("/media/"):
            return self._serve_media(path[len("/media/"):])
        return self._serve_static(path)

    def _serve_media(self, rel):
        """把采集到的图片/视频原样送出（限定在 data/media 下，防目录穿越）。"""
        rel = (rel or "").replace("\\", "/")
        if not rel or ".." in rel:
            return self._json(403, {"error": "forbidden"})
        root = os.path.normpath(os.path.join(db.DATA_DIR, "media"))
        fp = os.path.normpath(os.path.join(root, rel))
        if not (fp == root or fp.startswith(root + os.sep)) or not os.path.isfile(fp):
            return self._json(404, {"error": "not found"})
        ext = os.path.splitext(fp)[1].lower()
        ctype = CONTENT_TYPES.get(ext, "application/octet-stream")
        try:
            with open(fp, "rb") as f:
                data = f.read()
        except OSError:
            return self._json(404, {"error": "not found"})
        self._send(200, data, ctype)

    def _serve_lib_file(self, query):
        """下载文件库里的产出文件（越界路径直接拒绝）。"""
        rel = (query.get("rel") or [""])[0]
        try:
            fp = library.resolve(rel)
        except ValueError as e:
            return self._json(403, {"error": str(e)})
        if not os.path.isfile(fp):
            return self._json(404, {"error": "文件不存在"})
        ext = os.path.splitext(fp)[1].lower()
        ctype = DOWNLOAD_TYPES.get(ext, "application/octet-stream")
        with open(fp, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition",
                         "attachment; filename*=UTF-8''" + quote(os.path.basename(fp)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_static(self, path):
        if path in ("/", ""):
            path = "/index.html"
        rel = path.lstrip("/")
        if ".." in rel or rel.startswith("."):
            return self._json(403, {"error": "forbidden"})
        fp = os.path.join(WEB_DIR, rel)
        if not os.path.isfile(fp):
            # 单页应用回退
            fp = os.path.join(WEB_DIR, "index.html")
            if not os.path.isfile(fp):
                return self._json(404, {"error": "not found"})
        ext = os.path.splitext(fp)[1].lower()
        ctype = CONTENT_TYPES.get(ext, "application/octet-stream")
        with open(fp, "rb") as f:
            data = f.read()
        self._send(200, data, ctype)

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")


def main():
    # 端口优先级：命令行 > config.json > 默认
    host, port = HOST, PORT
    try:
        sc = db.load_config().get("server", {})
        host = sc.get("host", host)
        port = int(sc.get("port", port))
    except Exception:
        pass
    for a in sys.argv[1:]:
        if a.isdigit():
            port = int(a)
    db.init_db()
    _apply_workspace()
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"助跑AI 文本知识库 已启动 → http://{host}:{port}")
    # 只有脱离内置外壳（单独跑 server.py）时才唤起系统浏览器：
    # 内置 exe 会带 TEXTDB_NO_UI=1，界面由软件自己的 WebView2 窗口承载。
    # DSH_TEXTDB_NO_BROWSER=1 用于无头测试。
    if not os.environ.get("DSH_TEXTDB_NO_BROWSER") and not os.environ.get("TEXTDB_NO_UI"):
        def _open():
            try:
                import webbrowser
                webbrowser.open(f"http://{host}:{port}")
            except Exception:
                pass
        threading.Timer(1.2, _open).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("已停止")


if __name__ == "__main__":
    main()
