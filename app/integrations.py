#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""外部能力接入层（v1.20）

把三套外部能力收编成一套本地 API，供 server / agent / MCP 共用：

1. MarkItDown（微软）：PDF / Word / PPT / Excel / EPUB / 图片 / 网页 → Markdown 文本。
2. QMD：在本地 Markdown 镜像上做 BM25 + 向量 + LLM 重排的混合检索（qmd 可执行文件 + 便携 Node）。
3. Obsidian Skills：Obsidian 官方技能说明书（obsidian-markdown / json-canvas / obsidian-bases / knap 等）。

外加第四件本库自己的东西：
4. 知识库镜像（vault）：把 entries 与知识树导出成一套 Obsidian 可直接打开的 Markdown 仓库，
   既让 QMD 有东西可索引，也让用户能用 Obsidian 打开整个知识库看双链图谱。

全部只依赖标准库；MarkItDown 缺失时降级为本库自带抽取器。
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(APP_DIR)
DATA_DIR = os.environ.get("ZP_DATA_DIR") or os.path.join(BASE_DIR, "data")
MEDIA_DIR = os.path.join(DATA_DIR, "media")
VAULT_DIR = os.path.join(DATA_DIR, "vault")

def _first_dir(*cands):
    """取第一个存在的目录（允许环境变量覆盖）。"""
    for c in cands:
        if c and os.path.isdir(c):
            return c
    return cands[0] if cands else ""


def _first_file(*cands):
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return cands[0] if cands else ""


_UP = os.path.dirname(BASE_DIR)   # D:\01\文本数据库

# 便携运行环境（Node 22 + qmd），可被环境变量覆盖
RUNTIME_DIR = _first_dir(
    os.environ.get("ZP_RUNTIME_DIR") or "",
    os.path.join(_UP, "运行环境"),
    os.path.join(BASE_DIR, "运行环境"),
)
NODE_DIR = _first_dir(os.path.join(RUNTIME_DIR, "node-v22.14.0-win-x64"),
                      os.path.join(RUNTIME_DIR, "node"))
NODE_EXE = _first_file(os.path.join(NODE_DIR, "node.exe"), os.path.join(NODE_DIR, "node"))
QMD_GLOBAL = _first_dir(os.path.join(RUNTIME_DIR, "node-global"))
QMD_CMD = _first_file(os.path.join(QMD_GLOBAL, "qmd.cmd"), os.path.join(QMD_GLOBAL, "qmd"))
QMD_CONFIG = os.path.join(RUNTIME_DIR, "qmd-config")
QMD_CACHE = os.path.join(RUNTIME_DIR, "qmd-cache")

# Obsidian 官方技能（obsidian-skills 仓库 plugins/obsidian/skills）
_SK_SRC = os.path.join(BASE_DIR, "reference", "obsidian-skills", "plugins", "obsidian", "skills")
SKILLS_DIRS = [
    os.environ.get("ZP_SKILLS_DIR") or "",
    os.path.join(_UP, "技能", "obsidian"),
    os.path.join(BASE_DIR, "技能", "obsidian"),
    _SK_SRC,
]
COLLECTION = "kb"


# ---------------------------------------------------------------- 基础
def ensure_dirs():
    for d in (VAULT_DIR, os.path.join(VAULT_DIR, "原文"), os.path.join(VAULT_DIR, "知识树"),
              QMD_CONFIG, QMD_CACHE, os.path.join(RUNTIME_DIR, "node-global")):
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass


def _sub_env():
    env = dict(os.environ)
    path = env.get("PATH") or ""
    if os.path.isdir(NODE_DIR):
        env["PATH"] = NODE_DIR + os.pathsep + path
    env["QMD_CONFIG_DIR"] = QMD_CONFIG
    env["XDG_CACHE_HOME"] = QMD_CACHE
    env["QMD_LLAMA_GPU"] = env.get("QMD_LLAMA_GPU", "auto")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _run(cmd, timeout=600, cwd=None):
    """跑一个外部命令，返回 (rc, stdout, stderr)。"""
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=cwd, env=_sub_env())
        out = (p.stdout or b"").decode("utf-8", "replace")
        err = (p.stderr or b"").decode("utf-8", "replace")
        return p.returncode, out, err
    except FileNotFoundError:
        return 127, "", "命令不存在：%s" % (cmd[0] if cmd else "")
    except subprocess.TimeoutExpired:
        return 124, "", "命令超时（%ss）" % timeout
    except Exception as ex:  # noqa: BLE001
        return 1, "", "%s: %s" % (type(ex).__name__, ex)


def _npm_shim_target(shim):
    """若 shim 是标准 npm 生成的 .cmd/.bat 包装脚本，解析出 (node_exe, js_entry)。

    直接调用 node 而不是经 cmd.exe，可避免参数被 cmd 二次解析（命令注入 / URL 里 `&` 被截断）。
    """
    try:
        if not shim or not str(shim).lower().endswith((".cmd", ".bat")):
            return None
        with open(shim, "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
        m = re.search(r'"%dp0%\\([^"]+)"\s+%\*', txt)
        if not m:
            return None
        dp0 = os.path.dirname(os.path.abspath(shim))
        js = os.path.join(dp0, m.group(1).replace("\\", os.sep))
        if not os.path.isfile(js):
            return None
        node = _first_file(os.path.join(dp0, "node.exe"), NODE_EXE)
        if not node or not os.path.isfile(node):
            return None
        return [node, js]
    except Exception:  # noqa: BLE001
        return None


def run_cli(exe, args, timeout=600, cwd=None):
    """安全运行一个外部 CLI，返回 (rc, stdout, stderr)。

    顺序：npm shim → 直接调 node（参数不再经 cmd.exe，杜绝注入）；真实 exe → 直接调；
    只有解析不出 node 目标时才退回 cmd.exe，并拒绝含 shell 元字符的参数。
    """
    exe = str(exe or "")
    argv = [str(a) for a in (args or [])]
    tgt = _npm_shim_target(exe)
    if tgt:
        return _run(tgt + argv, timeout=timeout, cwd=cwd)
    if exe.lower().endswith((".cmd", ".bat")):
        for a in argv:
            if re.search(r'[&|<>^%"!\r\n]', a):
                return 1, "", "非法参数（含 shell 元字符），已拒绝：%r" % a
        return _run([os.environ.get("COMSPEC", "cmd.exe"), "/c", exe] + argv,
                    timeout=timeout, cwd=cwd)
    return _run([exe] + argv, timeout=timeout, cwd=cwd)


# ---------------------------------------------------------------- MarkItDown
_MD_SINGLETON = {"md": None, "err": ""}


def markitdown_ready():
    try:
        import markitdown  # noqa: F401
        return True, ""
    except Exception as ex:  # noqa: BLE001
        return False, str(ex)


def md_convert(source, save_name=""):
    """任意文档 → Markdown。

    source 可以是本地文件路径，也可以是 http(s) 网址。
    返回 {ok, markdown, title, kind, engine, chars}。
    """
    src = str(source or "").strip()
    if not src:
        raise ValueError("请给出文件路径或网址")
    is_url = bool(re.match(r"^https?://", src, re.I))
    if not is_url and not os.path.exists(src):
        raise ValueError("文件不存在：%s" % src)

    title = save_name or (src if not is_url else "")
    engine = "markitdown"
    text = ""
    try:
        from markitdown import MarkItDown
        if _MD_SINGLETON["md"] is None:
            _MD_SINGLETON["md"] = MarkItDown(enable_plugins=False)
        res = _MD_SINGLETON["md"].convert(src)
        text = getattr(res, "text_content", None) or getattr(res, "markdown", None) or ""
        try:
            if not title:
                title = (getattr(res, "title", None) or "") or ""
        except Exception:
            pass
    except Exception as ex:  # noqa: BLE001
        _MD_SINGLETON["err"] = "%s: %s" % (type(ex).__name__, ex)
        text = ""

    if not (text or "").strip():
        # 降级：用本库自带抽取器
        engine = "builtin"
        try:
            import documents as _docs
            if is_url:
                got = _docs.fetch_web(src)
                text = got.get("text") or ""
                title = title or got.get("title") or ""
            else:
                text = _docs.extract_path(src)
                title = title or os.path.splitext(os.path.basename(src))[0]
        except Exception as ex:  # noqa: BLE001
            raise ValueError("转换失败：%s（markitdown: %s）" % (ex, _MD_SINGLETON["err"] or "未报错但无输出"))

    text = (text or "").strip()
    if not text:
        raise ValueError("没有抽出任何文本")
    if not title:
        title = os.path.splitext(os.path.basename(src))[0] if not is_url else src[:60]
    return {"ok": True, "markdown": text, "title": title[:120], "kind": "url" if is_url else "file",
            "engine": engine, "chars": len(text), "source": src}


def md_capabilities():
    """MarkItDown 支持哪些格式（用于前端展示）。"""
    ok, err = markitdown_ready()
    groups = {
        "文档": "pdf docx pptx xlsx xls epub rtf outreach msg",
        "数据": "csv json xml html htm zip",
        "多媒体": "jpg jpeg png webp gif mp3 wav mp4 (需网页服务，本地仅取元数据)",
        "链接": "http(s) 网页 / YouTube 字幕",
    }
    return {"ready": ok, "error": err, "groups": groups}


# ---------------------------------------------------------------- QMD
def qmd_ready():
    ok = os.path.isfile(QMD_CMD) or os.path.isfile(os.path.join(QMD_GLOBAL, "qmd"))
    return {"ready": bool(ok), "cmd": QMD_CMD, "node": NODE_EXE,
            "node_ok": os.path.isfile(NODE_EXE),
            "error": "" if ok else "未找到 qmd，请运行「环境自检」一键安装"}


def _qmd(args, timeout=600):
    """调 qmd。npm shim 会解析成 node 直调（不经 cmd.exe，杜绝参数注入）。"""
    if not os.path.isfile(QMD_CMD):
        return 127, "", "未找到 qmd.cmd：%s" % QMD_CMD
    return run_cli(QMD_CMD, args, timeout=timeout, cwd=VAULT_DIR)


def _qmd_json(args, timeout=600):
    rc, out, err = _qmd(args, timeout=timeout)
    if rc != 0:
        return None, (err or out or ("qmd 退出码 %s" % rc)).strip()[:800]
    s = out.strip()
    a, b = s.find("["), s.rfind("]")
    o1, o2 = s.find("{"), s.rfind("}")
    cand = ""
    if a >= 0 and b > a:
        cand = s[a:b + 1]
    elif o1 >= 0 and o2 > o1:
        cand = s[o1:o2 + 1]
    if not cand:
        return None, "没有 JSON 输出：%s" % s[:300]
    for c in (cand, cand.replace("\n", " ")):
        try:
            return json.loads(c), ""
        except Exception:
            continue
    return None, "JSON 解析失败：%s" % cand[:300]


def collection_exists():
    data, err = _qmd_json(["collection", "list", "--json"], timeout=120)
    if isinstance(data, list):
        for c in data:
            if isinstance(c, dict) and c.get("name") == COLLECTION:
                return True
        return False
    rc, out, _ = _qmd(["collection", "list"], timeout=120)
    return COLLECTION in (out or "")


def qmd_status():
    st = qmd_ready()
    if not st["ready"]:
        return st
    rc, out, err = _qmd(["status"], timeout=180)
    info = {"raw": (out or err)[:1600], "rc": rc}
    m = re.search(r"Total:\s*(\d+)\s*files", out or "")
    if m:
        info["documents"] = int(m.group(1))
    m = re.search(r"Vectors:\s*(\d+)", out or "")
    if m:
        info["vectors"] = int(m.group(1))
    info["collection"] = COLLECTION
    info["vault"] = VAULT_DIR
    st.update(info)
    return st


def qmd_progress():
    """直接读索引库统计向量化进度（只读打开，不抢 qmd 进程的写锁）。"""
    p = os.path.join(QMD_CACHE, "qmd", "index.sqlite")
    if not os.path.isfile(p):
        return {"ok": False, "error": "索引库尚未生成", "index": p, "percent": 0.0}
    try:
        con = sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True, timeout=4)
        try:
            docs = con.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            chunks = con.execute("SELECT COUNT(*) FROM content_vectors").fetchone()[0]
            done = con.execute(
                "SELECT COUNT(DISTINCT s.document_id) FROM content_vectors v "
                "JOIN file_sync_state s ON s.content_hash = v.hash").fetchone()[0]
        finally:
            con.close()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "读取索引库失败：%s" % exc, "index": p, "percent": 0.0}
    pct = round(done * 100.0 / docs, 1) if docs else 0.0
    return {"ok": True, "index": p, "index_mb": round(os.path.getsize(p) / 1048576.0, 1),
            "documents": docs, "chunks": chunks, "embedded_docs": done,
            "pending_docs": max(0, docs - done), "percent": pct,
            "ready": docs > 0 and done >= docs}


def qmd_ensure_collection():
    """把镜像目录注册成 qmd collection（幂等）。"""
    ensure_dirs()
    if collection_exists():
        return True, ""
    rc, out, err = _qmd(["collection", "add", VAULT_DIR, "--name", COLLECTION, "--pattern", "**/*.md"],
                        timeout=300)
    if rc != 0:
        rc2, out2, err2 = _qmd(["collection", "add", VAULT_DIR, "--name", COLLECTION], timeout=300)
        if rc2 != 0:
            return False, (err2 or err or out2 or out or "").strip()[:600]
    return True, ""


def qmd_update(timeout=1200):
    ok, err = qmd_ensure_collection()
    if not ok:
        return {"ok": False, "error": err}
    rc, out, err = _qmd(["update"], timeout=timeout)
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-1500:], "error": (err or "")[-800:]}


def qmd_embed(force=False, timeout=3600):
    ok, err = qmd_ensure_collection()
    if not ok:
        return {"ok": False, "error": err}
    args = ["embed"] + (["-f"] if force else [])
    rc, out, err = _qmd(args, timeout=timeout)
    ok = rc == 0
    return {"ok": ok, "rc": rc, "out": (out or "")[-1200:],
            "error": "" if ok else (err or out or "")[-1200:]}


# 后台向量化：全量首次要跑很久，不能挂在一次 HTTP 请求上，否则前端会一直转圈。
_EMBED = {"running": False, "started_at": "", "finished_at": "", "rc": None,
          "out": "", "error": "", "thread": None}
_EMBED_LOCK = threading.Lock()


def _stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _embed_worker(force):
    try:
        got = qmd_embed(force=force)
        _EMBED["rc"] = got.get("rc")
        _EMBED["out"] = (got.get("out") or "")[-1500:]
        _EMBED["error"] = (got.get("error") or "")[-1500:]
    except Exception as ex:  # noqa: BLE001
        _EMBED["error"] = "%s: %s" % (type(ex).__name__, ex)
    finally:
        _EMBED["running"] = False
        _EMBED["finished_at"] = _stamp()


def qmd_embed_async(force=False):
    """后台线程建向量，立刻返回。重复调用不会重复起进程。"""
    with _EMBED_LOCK:
        if _EMBED.get("running"):
            return {"ok": True, "started": False, "running": True,
                    "note": "已经在建索引了，别重复启动", "state": qmd_embed_state()}
        _EMBED.update({"running": True, "started_at": _stamp(), "finished_at": "",
                       "rc": None, "out": "", "error": ""})
        t = threading.Thread(target=_embed_worker, args=(bool(force),), daemon=True)
        _EMBED["thread"] = t
        t.start()
    return {"ok": True, "started": True, "running": True, "state": qmd_embed_state()}


def qmd_embed_state():
    """后台向量化任务的当前状态，附带真实进度（直接读索引库）。"""
    st = {"running": bool(_EMBED.get("running")),
          "started_at": _EMBED.get("started_at") or "",
          "finished_at": _EMBED.get("finished_at") or "",
          "rc": _EMBED.get("rc"),
          "out": _EMBED.get("out") or "",
          "error": _EMBED.get("error") or ""}
    try:
        st["progress"] = qmd_progress()
    except Exception as ex:  # noqa: BLE001
        st["progress"] = {"error": str(ex)}
    return st


# ---------------------------------------------------------------- 入库后自动发布（镜像 + 索引）
# 目标：粘贴网址 / 上传文件入库后，新内容可被 Obsidian 直接看到、被 QMD 混合检索立刻搜到，
# 不需要用户再手动「重建镜像 + 重建索引」。串行去重：同步期间再次入库只置脏标记，
# 本轮结束后自动再跑一次，不会堆出多个并发进程抢 qmd 的写锁。
_PUBLISH = {"running": False, "dirty": False, "started_at": "", "finished_at": "",
            "entries": 0, "topics": 0, "index_ok": None, "error": ""}
_PUBLISH_LOCK = threading.Lock()


def _publish_worker():
    while True:
        with _PUBLISH_LOCK:
            if not _PUBLISH.get("dirty"):
                _PUBLISH["running"] = False
                _PUBLISH["finished_at"] = _stamp()
                return
            _PUBLISH["dirty"] = False
        try:
            import db as _db
            conn = _db.get_conn()
            try:
                got = vault_sync(conn, with_points=True)
            finally:
                conn.close()
            _PUBLISH["entries"] = got.get("entries", 0)
            _PUBLISH["topics"] = got.get("topics", 0)
        except Exception as ex:  # noqa: BLE001
            _PUBLISH["error"] = "镜像同步失败 %s: %s" % (type(ex).__name__, ex)
        try:
            got = qmd_update(timeout=1800)
            _PUBLISH["index_ok"] = bool(got.get("ok"))
            if got.get("error"):
                _PUBLISH["error"] = "索引刷新失败：%s" % got["error"]
        except Exception as ex:  # noqa: BLE001
            _PUBLISH["index_ok"] = False
            _PUBLISH["error"] = "索引刷新失败 %s: %s" % (type(ex).__name__, ex)


def publish_async():
    """入库后调用：后台把新条目写进 Obsidian 镜像并刷新 QMD 索引（幂等、去抖、不阻塞请求）。"""
    with _PUBLISH_LOCK:
        _PUBLISH["dirty"] = True
        if _PUBLISH.get("running"):
            return {"ok": True, "started": False, "running": True,
                    "note": "已在同步，新内容会在本轮后自动带上"}
        _PUBLISH["running"] = True
        _PUBLISH["started_at"] = _stamp()
        _PUBLISH["finished_at"] = ""
        _PUBLISH["error"] = ""
        threading.Thread(target=_publish_worker, daemon=True).start()
    return {"ok": True, "started": True, "running": True}


def publish_state():
    st = {k: _PUBLISH.get(k) for k in
          ("running", "started_at", "finished_at", "entries", "topics", "index_ok", "error")}
    try:
        st["progress"] = qmd_progress()
    except Exception as ex:  # noqa: BLE001
        st["progress"] = {"error": str(ex)}
    return st


# ---------------------------------------------------------------- 知识库镜像（vault）
_BAD_FN = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def _fn(s, limit=60):
    s = _BAD_FN.sub(" ", str(s or "")).strip()
    s = re.sub(r"\s+", " ", s)
    if not s:
        s = "未命名"
    return s[:limit]


def _yaml_list(items):
    items = [str(x).replace('"', "'") for x in (items or []) if str(x).strip()]
    if not items:
        return "[]"
    return "[" + ", ".join(items) + "]"


def _fm(d):
    lines = ["---"]
    for k, v in d.items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            lines.append("%s: %s" % (k, _yaml_list(v)))
        elif isinstance(v, (int, float)):
            lines.append("%s: %s" % (k, v))
        else:
            s = str(v).replace("\n", " ").strip()
            lines.append('%s: "%s"' % (k, s.replace('"', "'")))
    lines.append("---")
    return "\n".join(lines)


def vault_sync(conn, with_points=True, limit_entries=0):
    """把数据库导出成 Markdown 镜像（Obsidian 仓库 + QMD 索引源）。

    返回 {ok, entries, topics, files, vault, seconds}。
    """
    import time
    import db as _db
    t0 = time.time()
    ensure_dirs()
    entries_dir = os.path.join(VAULT_DIR, "原文")
    topics_dir = os.path.join(VAULT_DIR, "知识树")
    for d in (entries_dir, topics_dir):
        os.makedirs(d, exist_ok=True)

    index = {"entries": {}, "topics": {}, "built_at": _db.now_iso() if hasattr(_db, "now_iso") else ""}
    written = 0

    sql = ("SELECT e.id, e.title, e.content, e.summary, e.author, e.platform, e.source_url, "
           "e.created_at, e.word_count, e.source_type, e.is_derived, COALESCE(c.name,'') AS cat "
           "FROM entries e LEFT JOIN categories c ON c.id=e.category_id "
           "WHERE e.status='active' ORDER BY e.id")
    rows = conn.execute(sql).fetchall()
    if limit_entries:
        rows = rows[:limit_entries]

    # 知识点按 entry 归组，用于给原文文件加上出链
    points_by_entry = {}
    if with_points:
        try:
            for p in conn.execute(
                    "SELECT id, entry_id, domain, topic, title, thesis FROM kt_points "
                    "WHERE status='active' ORDER BY entry_id, id").fetchall():
                points_by_entry.setdefault(p["entry_id"], []).append(dict(p))
        except Exception:
            pass

    for r in rows:
        eid = r["id"]
        title = _fn(r["title"] or "未命名", 70)
        rel = "原文/%05d %s.md" % (eid, title)
        pts = points_by_entry.get(eid, [])
        body = (r["content"] or "").strip()
        parts = [_fm({
            "id": eid, "title": r["title"], "type": "原文",
            "category": r["cat"], "author": r["author"], "platform": r["platform"],
            "url": r["source_url"], "created": (r["created_at"] or "")[:10],
            "words": r["word_count"], "source_type": r["source_type"],
            "derived": int(r["is_derived"] or 0),
        }), ""]
        if r["summary"]:
            parts.append("> " + (r["summary"] or "").strip().replace("\n", " ")[:400])
            parts.append("")
        parts.append(body)
        if pts:
            parts.append("")
            parts.append("## 从本文拆出的知识点")
            parts.append("")
            for p in pts:
                parts.append("- [[知识树/%s · %s#%s|%s]]" % (_fn(p["domain"], 30), _fn(p["topic"], 30),
                                                             _fn(p["title"], 50), p["title"]))
        try:
            with open(os.path.join(VAULT_DIR, rel.replace("/", os.sep)), "w", encoding="utf-8") as f:
                f.write("\n".join(parts).strip() + "\n")
            written += 1
        except Exception:
            continue
        index["entries"][rel] = {"id": eid, "title": r["title"], "cat": r["cat"]}

    # 知识树：每个 领域·主题 一个文件，链接到原文
    topic_count = 0
    if with_points and points_by_entry:
        groups = {}
        try:
            for p in conn.execute(
                    "SELECT id, entry_id, domain, topic, title, thesis, body, tags, importance "
                    "FROM kt_points WHERE status='active' ORDER BY domain, topic, sort, id").fetchall():
                groups.setdefault((p["domain"] or "未分领域", p["topic"] or "未分主题"), []).append(dict(p))
        except Exception:
            groups = {}
        for (domain, topic), pts in groups.items():
            rel = "知识树/%s · %s.md" % (_fn(domain, 30), _fn(topic, 40))
            lines = [_fm({
                "type": "主题", "domain": domain, "topic": topic,
                "points": len(pts), "importance": max([int(p.get("importance") or 0) for p in pts] or [0]),
            }), "", "## %s · %s" % (domain, topic), ""]
            for p in pts:
                lines.append("### %s" % (p["title"] or ""))
                if p["thesis"]:
                    lines.append("**主张**：%s" % p["thesis"])
                if p["body"]:
                    lines.append("")
                    lines.append(p["body"].strip())
                src = None
                for relp, meta in index["entries"].items():
                    if meta["id"] == p["entry_id"]:
                        src = relp
                        break
                if src:
                    lines.append("")
                    lines.append("来源：[[%s]]" % src[:-3] if src.endswith(".md") else "来源：[[%s]]" % src)
                lines.append("")
            try:
                with open(os.path.join(VAULT_DIR, rel.replace("/", os.sep)), "w", encoding="utf-8") as f:
                    f.write("\n".join(lines).strip() + "\n")
                written += 1
                topic_count += 1
            except Exception:
                continue
            index["topics"][rel] = {"domain": domain, "topic": topic, "points": len(pts)}

    # 索引页
    try:
        idx = ["# 文本知识库索引", "",
               "由助跑AI 文本数据库自动导出，Obsidian 可直接打开本目录作为仓库（vault）。", "",
               "原文 %d 篇 · 主题 %d 个" % (len(index["entries"]), len(index["topics"])), "",
               "## 主题"]
        for rel, meta in list(index["topics"].items())[:400]:
            idx.append("- [[%s]]（%d 点）" % (rel[:-3], meta["points"]))
        with open(os.path.join(VAULT_DIR, "索引.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(idx) + "\n")
    except Exception:
        pass

    try:
        with open(os.path.join(VAULT_DIR, "_index.json"), "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False)
    except Exception:
        pass

    return {"ok": True, "entries": len(index["entries"]), "topics": topic_count,
            "files": written, "vault": VAULT_DIR,
            "seconds": round(time.time() - t0, 1)}


def vault_ref(rel_or_uri):
    """qmd 返回的 qmd://kb/xxx.md → {kind, id, title}。"""
    s = str(rel_or_uri or "")
    s = re.sub(r"^qmd://[^/]+/", "", s).strip()
    try:
        with open(os.path.join(VAULT_DIR, "_index.json"), "r", encoding="utf-8") as f:
            idx = json.load(f)
    except Exception:
        idx = {"entries": {}, "topics": {}}
    e = idx.get("entries", {}).get(s)
    if e:
        return {"kind": "entry", "id": e.get("id"), "title": e.get("title"), "rel": s}
    t = idx.get("topics", {}).get(s)
    if t:
        return {"kind": "topic", "domain": t.get("domain"), "topic": t.get("topic"), "rel": s}
    m = re.match(r"原文/(\d+)", s)
    if m:
        return {"kind": "entry", "id": int(m.group(1)), "title": "", "rel": s}
    return {"kind": "other", "rel": s}


def qmd_search(query, limit=10, mode="auto"):
    """混合检索：mode=auto 优先 query(混合+重排)，失败退 search(BM25)。"""
    q = str(query or "").strip()
    if not q:
        raise ValueError("请填写检索内容")
    if not qmd_ready()["ready"]:
        return {"ok": False, "error": qmd_ready()["error"], "results": []}
    order = {"auto": [["query"], ["search"]],
             "hybrid": [["query"]],
             "lex": [["search"]],
             "vec": [["vsearch"], ["search"]]}.get(mode or "auto", [["query"], ["search"]])
    last_err = ""
    for attempt in order:
        cmd = attempt + ["--json", "-n", str(int(limit or 10)), "-c", COLLECTION, q]
        data, err = _qmd_json(cmd, timeout=600)
        if isinstance(data, dict):
            data = data.get("results") or data.get("hits") or []
        if isinstance(data, list):
            out = []
            for h in data:
                if not isinstance(h, dict):
                    continue
                f = h.get("file") or h.get("path") or ""
                ref = vault_ref(f)
                out.append({
                    "score": h.get("score"),
                    "file": f,
                    "title": h.get("title") or ref.get("title") or "",
                    "snippet": re.sub(r"\s+", " ", (h.get("snippet") or h.get("text") or ""))[:400],
                    "context": h.get("context") or "",
                    "ref": ref,
                    "backend": attempt[0],
                })
            return {"ok": True, "results": out, "backend": attempt[0], "query": q}
        last_err = err
    return {"ok": False, "error": last_err[:600], "results": []}


def qmd_health():
    """给前端的一行状态。"""
    st = qmd_status()
    out = dict(st)
    try:
        with open(os.path.join(VAULT_DIR, "_index.json"), "r", encoding="utf-8") as f:
            idx = json.load(f)
        out["vault_entries"] = len(idx.get("entries") or {})
        out["vault_topics"] = len(idx.get("topics") or {})
    except Exception:
        out["vault_entries"] = 0
        out["vault_topics"] = 0
    return out


# ---------------------------------------------------------------- Obsidian Skills
def skills_root():
    for d in SKILLS_DIRS:
        if d and os.path.isdir(d):
            return d
    return ""


def skills_list():
    root = skills_root()
    out = []
    if not root:
        return {"ok": False, "error": "未安装技能，请先运行 obsidian-skills 安装", "skills": []}
    for name in sorted(os.listdir(root)):
        d = os.path.join(root, name)
        f = os.path.join(d, "SKILL.md")
        if not os.path.isfile(f):
            continue
        desc = ""
        try:
            with open(f, "r", encoding="utf-8") as fh:
                head = fh.read(2000)
            m = re.search(r"^description:\s*(.+)$", head, re.M)
            if m:
                desc = m.group(1).strip().strip('"').strip("'")[:220]
            else:
                m = re.search(r"^#\s+(.+)$", head, re.M)
                desc = (m.group(1).strip() if m else "")[:220]
        except Exception:
            pass
        out.append({"name": name, "description": desc, "path": d})
    return {"ok": True, "root": root, "skills": out}


def skill_read(name):
    root = skills_root()
    if not root:
        raise ValueError("未安装技能")
    nm = _BAD_FN.sub("", str(name or "").strip())
    d = os.path.join(root, nm)
    f = os.path.join(d, "SKILL.md")
    if not os.path.isfile(f):
        names = [s["name"] for s in skills_list().get("skills", [])]
        raise ValueError("没有这个技能：%s（可用：%s）" % (name, ", ".join(names)))
    with open(f, "r", encoding="utf-8") as fh:
        text = fh.read()
    files = []
    for cur, _dirs, fs in os.walk(d):
        for x in fs:
            files.append(os.path.relpath(os.path.join(cur, x), d).replace("\\", "/"))
    return {"ok": True, "name": nm, "content": text, "files": sorted(files)[:50], "dir": d}


def skill_asset(name, rel):
    """读技能目录下的支持文件（如 templates/*.md）。"""
    root = skills_root()
    d = os.path.join(root, _BAD_FN.sub("", str(name or "")))
    fp = os.path.normpath(os.path.join(d, str(rel or "")))
    base = os.path.normpath(d)
    if not fp.startswith(base + os.sep) or not os.path.isfile(fp):
        raise ValueError("文件不存在")
    with open(fp, "r", encoding="utf-8", errors="replace") as f:
        return {"ok": True, "name": name, "rel": rel, "content": f.read()[:200000]}


def capabilities():
    """一次性给前端/agent 的完整能力清单。"""
    mdn = md_capabilities()
    qmd = qmd_health()
    sk = skills_list()
    return {"markitdown": mdn, "qmd": qmd, "skills": sk,
            "vault": VAULT_DIR, "runtime": RUNTIME_DIR}
