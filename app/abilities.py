#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一能力注册中心（v1.22）

把四套外部库收编成一张可枚举、可调用、可穿透的「能力表」：

1. MarkItDown（microsoft/markitdown）：PDF / Word / PPT / Excel / EPUB / 图片 / 网页 → Markdown。
2. QMD（tobi/qmd）：BM25 + 向量 + LLM 重排的混合检索，以及 collection / context / get /
   multi-get / ls / status / update / embed / cleanup / skills / bench 的完整命令面。
3. Obsidian Skills（obsidianmd/obsidian-skills）：defuddle（网页正文）、knap（模板渲染）、
   json-canvas（.canvas 画布）、obsidian-bases（.base 数据视图）、obsidian-markdown
   （callout / embed / 属性 / 双链）、obsidian-cli（连接 Obsidian 桌面端，可选）。
4. 本库自己的知识镜像 vault：给 QMD 与 Obsidian 提供可索引的 Markdown 仓库。

设计取向：
- 一张表。所有入口（REST / MCP / 站内 Agent / 前端能力中心）都只认 caps() 与 run()，
  新增能力只写一个函数，四处同时生效，不需要再改路由或工具清单。
- 全穿透。每个库都有一条 *_raw 能力，接受任意参数数组直接透传底层命令，
  保证「库升级出什么新功能，这里当天就能调用」，不被我们的封装挡住。
- 可枚举。每个能力带参数 schema（类型/必填/默认/选项），前端据此生成表单，
  模型据此决定怎么调用，不需要看源码。
"""
import json
import os
import re
import shutil
import tempfile
import uuid

APP_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.environ.get("ZP_DATA_DIR") or os.path.join(
    os.path.dirname(APP_DIR), "data")

GROUP_LABEL = [
    ("md", "MarkItDown · 文档转 Markdown"),
    ("qmd", "QMD · 混合检索与索引"),
    ("defuddle", "Defuddle · 网页正文抽取"),
    ("knap", "Knap · 模板渲染"),
    ("canvas", "JSON Canvas · 画布"),
    ("base", "Obsidian Bases · 数据视图"),
    ("note", "Obsidian Markdown · 笔记语法"),
    ("vault", "知识库镜像 · Obsidian 仓库"),
]

_REG = {}
_ORDER = []


# ---------------------------------------------------------------- 注册机
def _p(key, label, kind="string", required=False, default=None, help="", options=None):
    """声明一个能力参数。kind: string | int | number | bool | array | object | text。"""
    d = {"key": key, "label": label, "type": kind, "required": bool(required)}
    if default is not None:
        d["default"] = default
    if help:
        d["help"] = help
    if options:
        d["options"] = list(options)
    return d


def cap(name, group, label, desc, params=None, needs_conn=False, returns=""):
    """把一个普通函数登记成能力。"""
    def deco(fn):
        _REG[name] = {
            "name": name, "group": group, "label": label, "description": desc,
            "params": params or [], "needs_conn": bool(needs_conn),
            "returns": returns, "_fn": fn,
        }
        _ORDER.append(name)
        return fn
    return deco


def caps(group=None):
    """列出能力清单（含参数 schema）。"""
    out = []
    for n in _ORDER:
        c = _REG[n]
        if group and c["group"] != group:
            continue
        out.append({k: v for k, v in c.items() if k != "_fn" and k != "needs_conn"})
    return out


def groups():
    used = []
    for n in _ORDER:
        g = _REG[n]["group"]
        if g not in used:
            used.append(g)
    return [{"key": g, "label": dict(GROUP_LABEL).get(g, g),
             "count": len([n for n in _ORDER if _REG[n]["group"] == g])} for g in used]


def _coerce(v, kind):
    """按声明的类型转换入参（前端表单与 LLM 都会传字符串）。"""
    if kind == "int":
        try:
            return int(v)
        except Exception:
            return 0
    if kind == "number":
        try:
            return float(v)
        except Exception:
            return 0.0
    if kind == "bool":
        if isinstance(v, bool):
            return v
        return str(v).strip().lower() in ("1", "true", "yes", "on", "y", "是", "开")
    if kind == "array":
        if isinstance(v, list):
            return v
        s = str(v or "").strip()
        if not s:
            return []
        if s[0] in "[{":
            try:
                got = json.loads(s)
                return got if isinstance(got, list) else [got]
            except Exception:
                pass
        return [x.strip() for x in re.split(r"[\n,]+", s) if x.strip()]
    if kind == "object":
        if isinstance(v, dict):
            return v
        try:
            got = json.loads(str(v))
            return got if isinstance(got, dict) else {}
        except Exception:
            return {}
    return v if isinstance(v, str) else str(v)


def run(name, args=None, conn=None):
    """执行一次能力。返回总是 dict，带 cap 字段；失败时 ok=False 且 error 是完整原因。"""
    nm = str(name or "").strip()
    c = _REG.get(nm)
    if not c:
        return {"ok": False, "cap": nm,
                "error": "没有这个能力：%s。可用能力见 caps()。" % nm}
    args = args if isinstance(args, dict) else {}
    kw = {}
    for p in c["params"]:
        k = p["key"]
        if k in args and args[k] is not None and args[k] != "":
            kw[k] = _coerce(args[k], p["type"])
        elif p.get("default") is not None:
            kw[k] = p["default"]
        elif p["required"]:
            return {"ok": False, "cap": nm,
                    "error": "缺少必填参数：%s（%s）" % (k, p["label"])}
    if c["needs_conn"]:
        kw["conn"] = conn
    try:
        res = c["_fn"](**kw)
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "cap": nm, "error": "%s: %s" % (type(ex).__name__, ex),
                "args": args}
    if not isinstance(res, dict):
        res = {"ok": True, "result": res}
    res.setdefault("ok", True)
    res.setdefault("cap", nm)
    return res


# ---------------------------------------------------------------- 外部命令
def _integrations():
    import integrations as _I
    return _I


def _bin(name):
    """在便携 node-global 里找一个 CLI（qmd / defuddle / knap）。"""
    I = _integrations()
    for c in (name + ".cmd", name + ".exe", name):
        p = os.path.join(I.QMD_GLOBAL, c)
        if os.path.isfile(p):
            return p
    return ""


def _cli(name, args, timeout=300, cwd=None):
    """跑一个外部 CLI，返回 (rc, stdout, stderr)。路径与环境交给 integrations 统一处理。"""
    exe = _bin(name)
    if not exe:
        return 127, "", ("未安装 %s。可用 npm install -g --prefix <node-global> %s 安装。"
                         % (name, name))
    I = _integrations()
    return I.run_cli(exe, args, timeout=timeout, cwd=cwd)


def _which(name):
    """命令是否可用（用于能力清单里的就绪标记）。"""
    if _bin(name):
        return True
    return bool(shutil.which(name))


def readiness():
    """三套外部库是否就绪。"""
    I = _integrations()
    try:
        md_ok, md_err = I.markitdown_ready()
    except Exception as ex:  # noqa: BLE001
        md_ok, md_err = False, str(ex)
    out = {
        "markitdown": {"ready": md_ok, "error": md_err},
        "qmd": {"ready": bool(_bin("qmd")), "path": _bin("qmd")},
        "defuddle": {"ready": bool(_bin("defuddle")), "path": _bin("defuddle")},
        "knap": {"ready": bool(_bin("knap")), "path": _bin("knap")},
        "obsidian_cli": {"ready": bool(shutil.which("obsidian")),
                         "note": "需安装并打开 Obsidian 桌面端"},
    }
    return out


def _tmpdir():
    d = os.path.join(DATA_DIR, "_tmp")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        return tempfile.mkdtemp()
    return tempfile.mkdtemp(dir=d)


def _write_tmp(prefix, text, ext=".md"):
    d = _tmpdir()
    fp = os.path.join(d, prefix + ext)
    with open(fp, "w", encoding="utf-8") as f:
        f.write(text or "")
    return fp


def _blocked_write_roots():
    """系统 / 程序目录（写入这些目录等同覆盖系统文件）。"""
    roots = []
    for env in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432",
                "CommonProgramFiles"):
        v = os.environ.get(env)
        if v:
            roots.append(os.path.normcase(os.path.abspath(v)))
    roots.append(os.path.normcase(APP_DIR))
    return roots


def _assert_safe_write_path(p):
    """能力写盘前校验：禁止写入系统目录 / 程序目录 / 本程序源码目录。"""
    ap = os.path.abspath(str(p))
    nap = os.path.normcase(ap)
    for r in _blocked_write_roots():
        if nap == r or nap.startswith(r + os.sep):
            raise ValueError("出于安全，拒绝写入系统/程序目录：%s" % ap)
    return ap


def _read_text(fp, limit=400000):
    with open(fp, "r", encoding="utf-8", errors="replace") as f:
        return f.read()[:limit]


# ---------------------------------------------------------------- MarkItDown
@cap("md_convert", "md", "文档 / 网页 → Markdown",
     "把本地文件（PDF / Word / PPT / Excel / EPUB / 图片 / 音视频元数据）或网页 URL 转成 Markdown。"
     "优先用微软 MarkItDown，缺失或失败时退回本库自带的抽取器。",
     [_p("source", "文件路径或网址", required=True, help="例如 D:/a/b.pdf 或 https://x.com/..."),
      _p("name", "标题（留空自动取）")],
     returns="markdown 全文 + 标题 + 字数 + 实际引擎")
def c_md_convert(source, name=""):
    I = _integrations()
    got = I.md_convert(source, save_name=name or "")
    md = got.get("markdown") or ""
    return {"ok": True, "title": got.get("title"), "kind": got.get("kind"),
            "engine": got.get("engine"), "chars": len(md), "markdown": md,
            "source": source}


@cap("md_formats", "md", "支持哪些格式",
     "列出 MarkItDown 支持的输入格式分组，并给出本机是否已装好。",
     returns="格式分组 + 就绪状态")
def c_md_formats():
    I = _integrations()
    got = dict(I.md_capabilities())
    got["ok"] = True
    return got


# ---------------------------------------------------------------- QMD
def _norm_hits(data):
    """把 qmd 的命中统一成 {score, file, title, snippet, context, ref}。"""
    I = _integrations()
    if isinstance(data, dict):
        data = data.get("results") or data.get("hits") or []
    out = []
    for h in data or []:
        if not isinstance(h, dict):
            continue
        f = h.get("file") or h.get("path") or ""
        out.append({
            "score": h.get("score"),
            "file": f,
            "title": h.get("title") or "",
            "snippet": re.sub(r"\s+", " ", (h.get("snippet") or h.get("text") or ""))[:400],
            "context": h.get("context") or "",
            "ref": I.vault_ref(f),
        })
    return out


def _qmd_json(args, timeout=600):
    I = _integrations()
    data, err = I._qmd_json(args, timeout=timeout)
    return data, err


@cap("qmd_query", "qmd", "混合检索（最准）",
     "QMD 的 query：BM25 + 向量 + LLM 重排，并支持 lex: / vec: / hyde: 结构化查询文档。"
     "找「库里怎么讲过某件事」用这个。",
     [_p("query", "查询", kind="text", required=True,
         help="可多行：lex: 关键词  然后 vec: 意思  或 hyde: 假设答案"),
      _p("limit", "条数", "int", default=10),
      _p("collection", "collection", default="kb")],
     returns="命中列表（含 score / 标题 / 片段 / 指向的原文或主题）")
def c_qmd_query(query, limit=10, collection="kb"):
    data, err = _qmd_json(["query", "--json", "-n", str(limit), "-c", collection, query])
    if not isinstance(data, (list, dict)):
        return {"ok": False, "error": (err or "qmd query 没有返回结果")[:800], "results": []}
    return {"ok": True, "results": _norm_hits(data), "backend": "query"}


@cap("qmd_search", "qmd", "关键词检索（BM25）",
     "纯关键词全文检索，不调模型，最快。需要精确短语、专有名词时用它。",
     [_p("query", "关键词", required=True),
      _p("limit", "条数", "int", default=10),
      _p("collection", "collection", default="kb")],
     returns="命中列表")
def c_qmd_search(query, limit=10, collection="kb"):
    data, err = _qmd_json(["search", "--json", "-n", str(limit), "-c", collection, query], timeout=300)
    if not isinstance(data, (list, dict)):
        return {"ok": False, "error": (err or "qmd search 没有返回结果")[:800], "results": []}
    return {"ok": True, "results": _norm_hits(data), "backend": "search"}


@cap("qmd_vsearch", "qmd", "向量检索（按意思）",
     "只用向量找相似段落，不做关键词匹配也不重排。问题与原文用词完全不同时最有用。",
     [_p("query", "意思描述", required=True),
      _p("limit", "条数", "int", default=10),
      _p("collection", "collection", default="kb")],
     returns="命中列表")
def c_qmd_vsearch(query, limit=10, collection="kb"):
    data, err = _qmd_json(["vsearch", "--json", "-n", str(limit), "-c", collection, query], timeout=600)
    if not isinstance(data, (list, dict)):
        return {"ok": False, "error": (err or "qmd vsearch 没有返回结果")[:800], "results": []}
    return {"ok": True, "results": _norm_hits(data), "backend": "vsearch"}


@cap("qmd_get", "qmd", "读一篇索引文件",
     "把库里的一篇 Markdown 原文取出来（带行号、带 doc id），可指定行区间。",
     [_p("file", "文件（qmd://kb/... 或 原文/00012 xxx.md）", required=True),
      _p("start", "起始行", "int", default=0),
      _p("count", "行数", "int", default=0, help="0 = 整篇"),
      _p("collection", "collection", default="kb")],
     returns="带行号的正文")
def c_qmd_get(file, start=0, count=0, collection="kb"):
    target = str(file)
    if start:
        target = "%s:%d" % (target, start)
        if count:
            target = "%s:%d" % (target, count)
    rc, out, err = _cli("qmd", ["get", target, "-c", collection], timeout=180)
    if rc != 0:
        return {"ok": False, "error": (err or out or "读取失败")[:800]}
    return {"ok": True, "file": file, "text": out}


@cap("qmd_multi_get", "qmd", "批量读多篇",
     "按 glob 或逗号分隔的文件清单一次取回多篇原文，适合做「一批素材一起看」。",
     [_p("pattern", "glob 或逗号分隔清单", required=True),
      _p("collection", "collection", default="kb")],
     returns="合并正文")
def c_qmd_multi_get(pattern, collection="kb"):
    rc, out, err = _cli("qmd", ["multi-get", pattern, "-c", collection], timeout=300)
    if rc != 0:
        return {"ok": False, "error": (err or out or "批量读取失败")[:800]}
    return {"ok": True, "text": out}


@cap("qmd_ls", "qmd", "看库里有哪些文件",
     "列出某个 collection 或子路径下被索引的文件。",
     [_p("path", "collection 或 collection/子路径", default="kb")],
     returns="文件清单")
def c_qmd_ls(path="kb"):
    rc, out, err = _cli("qmd", ["ls", path], timeout=180)
    if rc != 0:
        return {"ok": False, "error": (err or out or "列目录失败")[:800]}
    files = [x.strip() for x in (out or "").splitlines() if x.strip()]
    return {"ok": True, "path": path, "count": len(files), "files": files[:500], "raw": out[:4000]}


@cap("qmd_status", "qmd", "索引健康状态",
     "看索引大小、文档总数、已建向量数、待嵌入数、collection 与模型信息。",
     returns="索引状态")
def c_qmd_status():
    I = _integrations()
    st = I.qmd_status()
    prog = I.qmd_progress()
    st["ok"] = True
    st["progress"] = prog
    return st


@cap("qmd_update", "qmd", "重建索引（增量）",
     "扫描镜像目录，把新增/改动的 Markdown 重新入库（不生成向量）。改完库以后先跑这个。",
     [_p("pull", "先 git pull", "bool", default=False)],
     returns="索引结果")
def c_qmd_update(pull=False):
    args = ["update"] + (["--pull"] if pull else [])
    rc, out, err = _cli("qmd", args, timeout=1800)
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-1600:], "error": "" if rc == 0 else (err or "")[-1200:]}


@cap("qmd_embed", "qmd", "生成向量（语义检索）",
     "为尚未建向量的文档生成 embedding。默认在后台跑（首次全量要很久），立刻返回；"
     "想原地等结果就把 background 关掉。建完才能按意思找。",
     [_p("force", "全部重建", "bool", default=False),
      _p("background", "后台执行（推荐）", "bool", default=True),
      _p("timeout_min", "会话时长上限（分钟）", "int", default=0, help="0 = 用 qmd 默认"),
      _p("batch_mb", "每批内存上限 MB", "int", default=0)],
     returns="任务状态 + 真实进度")
def c_qmd_embed(force=False, background=True, timeout_min=0, batch_mb=0):
    I = _integrations()
    if background and not timeout_min and not batch_mb:
        return I.qmd_embed_async(force=bool(force))
    args = ["embed"]
    if force:
        args.append("-f")
    if timeout_min:
        args += ["--timeout", str(timeout_min)]
    if batch_mb:
        args += ["--max-batch-mb", str(batch_mb)]
    args += ["-c", "kb"]
    rc, out, err = _cli("qmd", args, timeout=5400)
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-1600:],
            "error": "" if rc == 0 else (err or "")[-1200:]}


@cap("qmd_embed_status", "qmd", "向量化进度与状态",
     "看后台建向量任务在不在跑、跑到哪、还剩多少篇、百分比多少。",
     returns="任务状态 + 已建 / 待建 / 百分比")
def c_qmd_embed_status():
    return _integrations().qmd_embed_state()


@cap("qmd_collection", "qmd", "collection 管理",
     "增删查改索引目录（collection）。改完要 qmd update 才生效。",
     [_p("action", "动作", options=["list", "add", "remove", "rename", "show", "metadata"], default="list"),
      _p("path", "目录（add 时必填）"),
      _p("name", "名称", default="kb"),
      _p("new_name", "新名称（rename 时用）"),
      _p("pattern", "文件匹配", default="**/*.md")],
     returns="执行输出")
def c_qmd_collection(action="list", path="", name="kb", new_name="", pattern="**/*.md"):
    a = str(action or "list")
    if a == "add":
        if not path:
            return {"ok": False, "error": "add 需要 path"}
        args = ["collection", "add", path, "--name", name, "--pattern", pattern]
    elif a == "remove":
        args = ["collection", "remove", name]
    elif a == "rename":
        if not new_name:
            return {"ok": False, "error": "rename 需要 new_name"}
        args = ["collection", "rename", name, new_name]
    elif a == "show":
        args = ["collection", "show", name]
    elif a == "metadata":
        args = ["collection", "metadata", name, "--json"]
    else:
        args = ["collection", "list", "--json"]
    rc, out, err = _cli("qmd", args, timeout=600)
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-3000:],
            "error": "" if rc == 0 else (err or "")[-800:]}


@cap("qmd_context", "qmd", "collection 上下文说明",
     "给 collection 或某个子目录写一句人话说明，能显著提升检索质量。",
     [_p("action", "动作", options=["list", "add", "rm"], default="list"),
      _p("uri", "目标（qmd://kb/ 或 qmd://kb/原文）"),
      _p("text", "说明文字（add 时必填）")],
     returns="执行输出")
def c_qmd_context(action="list", uri="", text=""):
    a = str(action or "list")
    if a == "add":
        if not uri or not text:
            return {"ok": False, "error": "add 需要 uri 与 text"}
        args = ["context", "add", uri, text]
    elif a == "rm":
        args = ["context", "rm", uri]
    else:
        args = ["context", "list"]
    rc, out, err = _cli("qmd", args, timeout=300)
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-3000:],
            "error": "" if rc == 0 else (err or "")[-800:]}


@cap("qmd_cleanup", "qmd", "清理索引垃圾",
     "删除失效文档与孤儿记录、压缩 FTS、整理数据库。建议先 dry_run 看会删什么。",
     [_p("dry_run", "只看不动", "bool", default=True)],
     returns="清理计划或结果")
def c_qmd_cleanup(dry_run=True):
    args = ["cleanup"] + (["--dry-run"] if dry_run else [])
    rc, out, err = _cli("qmd", args, timeout=1800)
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-3000:],
            "error": "" if rc == 0 else (err or "")[-800:]}


@cap("qmd_skills", "qmd", "QMD 自带技能",
     "列出 / 读取 QMD 打包的运行时技能说明（它会教你怎么写好查询）。",
     [_p("action", "动作", options=["list", "get", "path"], default="list"),
      _p("name", "技能名（get 时用）")],
     returns="技能清单或正文")
def c_qmd_skills(action="list", name=""):
    a = str(action or "list")
    if a == "list":
        args = ["skills", "list"]
    elif a == "get":
        if not name:
            return {"ok": False, "error": "get 需要 name"}
        args = ["skills", "get", name]
    else:
        args = ["skills", "path"]
    rc, out, err = _cli("qmd", args, timeout=180)
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-8000:],
            "error": "" if rc == 0 else (err or "")[-800:]}


@cap("qmd_raw", "qmd", "透传任意 qmd 命令",
     "把参数原样交给 qmd 可执行文件，不经过任何封装。库升级出新命令时用这条就能立刻调用。",
     [_p("args", "参数数组", "array", required=True,
         help="例如 [\"collection\",\"list\",\"--json\"] 或 [\"status\"]")],
     returns="原样输出")
def c_qmd_raw(args):
    lst = args if isinstance(args, list) else [str(args)]
    rc, out, err = _cli("qmd", lst, timeout=1800)
    return {"ok": rc == 0, "rc": rc, "args": lst,
            "out": (out or "")[-8000:], "error": (err or "")[-2000:]}


# ---------------------------------------------------------------- Defuddle
@cap("defuddle_parse", "defuddle", "网页 → 干净正文",
     "Defuddle 抽取网页主内容，去掉导航、广告、侧栏。比通用抓取干净得多，适合长文与技术文档。",
     [_p("source", "网址或本地 HTML 文件", required=True),
      _p("format", "输出", options=["md", "json", "html"], default="md"),
      _p("property", "只取一个元数据字段", help="title / description / domain / author / published"),
      _p("save", "同时入库", "bool", default=False)],
     returns="干净的 Markdown 正文（或 JSON / HTML）")
def c_defuddle_parse(source, format="md", property="", save=False):
    args = ["parse", str(source)]
    fmt = str(format or "md").lower()
    if property:
        args += ["-p", str(property)]
    elif fmt == "md":
        args.append("--md")
    elif fmt == "json":
        args.append("--json")
    rc, out, err = _cli("defuddle", args, timeout=180)
    if rc != 0:
        return {"ok": False, "error": (err or out or "Offuddle 抽取失败")[:800]}
    text = (out or "").strip()
    res = {"ok": True, "source": source, "format": fmt, "chars": len(text), "text": text}
    if fmt == "json":
        try:
            res["json"] = json.loads(text)
        except Exception:
            pass
    return res


@cap("defuddle_meta", "defuddle", "只取网页元数据",
     "取标题、描述、域名、作者、发布时间这类元数据，不落正文。",
     [_p("source", "网址", required=True),
      _p("prop", "字段", options=["title", "description", "domain", "author", "published"],
         default="title")],
     returns="字段值")
def c_defuddle_meta(source, prop="title"):
    rc, out, err = _cli("defuddle", ["parse", str(source), "-p", str(prop)], timeout=120)
    if rc != 0:
        return {"ok": False, "error": (err or out or "取元数据失败")[:800]}
    return {"ok": True, "source": source, "prop": prop, "value": (out or "").strip()}


@cap("defuddle_raw", "defuddle", "透传任意 defuddle 命令",
     "把参数原样交给 defuddle，库出新功能时直接可用。",
     [_p("args", "参数数组", "array", required=True,
         help="例如 [\"parse\",\"https://example.com/\",\"--md\"]")],
     returns="原样输出")
def c_defuddle_raw(args):
    lst = args if isinstance(args, list) else [str(args)]
    rc, out, err = _cli("defuddle", lst, timeout=300)
    return {"ok": rc == 0, "rc": rc, "args": lst,
            "out": (out or "")[-8000:], "error": (err or "")[-2000:]}


# ---------------------------------------------------------------- Knap
@cap("knap_render", "knap", "模板渲染成 Markdown",
     "用 Knap 模板（变量、过滤器、{% for %} 循环、{% if %} 判断）把 JSON 数据渲染成 Markdown。"
     "适合把一批结构化素材批量变成格式统一的笔记。",
     [_p("template", "模板正文", kind="text",
         help="例如 # {{ title | trim }} 换行 {{ body }}"),
      _p("data", "数据（JSON 对象）", kind="object"),
      _p("template_file", "改用模板文件路径"),
      _p("data_file", "改用数据文件路径"),
      _p("sets", "覆盖变量 key=value（逗号分隔）"),
      _p("save_to_vault", "把结果写进知识库镜像", "bool", default=False),
      _p("out_name", "写进镜像时的文件名")],
     returns="渲染结果")
def c_knap_render(template="", data=None, template_file="", data_file="",
                  sets="", save_to_vault=False, out_name=""):
    args = ["render"]
    if template_file and os.path.isfile(template_file):
        args.append(template_file)
    elif template:
        args += ["-t", template]
    else:
        return {"ok": False, "error": "需要 template（模板正文）或 template_file（模板文件）"}
    if data_file and os.path.isfile(data_file):
        args += ["-d", data_file]
    elif isinstance(data, dict) and data:
        fp = _write_tmp("knap_data", json.dumps(data, ensure_ascii=False), ".json")
        args += ["-d", fp]
    for kv in re.split(r"[,;]", str(sets or "")):
        kv = kv.strip()
        if "=" in kv:
            args += ["--set", kv]
    rc, out, err = _cli("knap", args, timeout=180)
    if rc != 0:
        return {"ok": False, "error": (err or out or "渲染失败")[:800], "args": args}
    text = (out or "").strip()
    res = {"ok": True, "chars": len(text), "markdown": text}
    if save_to_vault:
        I = _integrations()
        name = out_name or ("模板渲染-%s" % uuid.uuid4().hex[:6])
        res["written"] = _vault_write(I.VAULT_DIR, os.path.join("渲染", name + ".md"), text)
    return res


@cap("knap_batch", "knap", "批量渲染",
     "一份模板 + 一个数组数据，一次生成一批 Markdown 文件。",
     [_p("template_file", "模板文件路径", required=True),
      _p("data", "数据数组", kind="array", required=True, help="[{...},{...}]"),
      _p("output_dir", "输出目录", required=True),
      _p("name_field", "用作文件名的字段", default="title")],
     returns="生成的文件清单")
def c_knap_batch(template_file, data, output_dir, name_field="title"):
    if not os.path.isfile(template_file):
        return {"ok": False, "error": "模板文件不存在：%s" % template_file}
    rows = [r for r in (data or []) if isinstance(r, dict)]
    if not rows:
        return {"ok": False, "error": "data 需要是非空数组"}
    output_dir = _assert_safe_write_path(output_dir)
    os.makedirs(output_dir, exist_ok=True)
    fp = _write_tmp("knap_batch", json.dumps(rows, ensure_ascii=False), ".json")
    rc, out, err = _cli("knap", ["batch", template_file, "--data", fp,
                                 "--output-dir", output_dir], timeout=600)
    made = sorted(os.listdir(output_dir)) if os.path.isdir(output_dir) else []
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-2000:],
            "files": made[:200], "count": len(made),
            "error": "" if rc == 0 else (err or "")[-1200:]}


@cap("knap_validate", "knap", "校验模板",
     "不渲染只检查模板语法（变量、过滤器、标签是否写对）。",
     [_p("template", "模板正文", kind="text"),
      _p("template_file", "改用模板文件路径")],
     returns="校验结果")
def c_knap_validate(template="", template_file=""):
    if template_file and os.path.isfile(template_file):
        args = ["validate", template_file]
    elif template:
        args = ["validate", "-t", template]
    else:
        return {"ok": False, "error": "需要 template 或 template_file"}
    rc, out, err = _cli("knap", args, timeout=120)
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-3000:],
            "error": "" if rc == 0 else (err or "")[-1200:]}


@cap("knap_help", "knap", "查 Knap 语法",
     "离线查 Knap 的语法与过滤器文档，包括单个过滤器的参数和示例。",
     [_p("topic", "主题", default="syntax",
         help="syntax / filters / tags / filter date / tag for")],
     returns="文档正文")
def c_knap_help(topic="syntax"):
    words = str(topic or "syntax").split()
    rc, out, err = _cli("knap", ["help"] + words, timeout=120)
    return {"ok": rc == 0, "rc": rc, "out": (out or "")[-12000:],
            "error": "" if rc == 0 else (err or "")[-800:]}


@cap("knap_raw", "knap", "透传任意 knap 命令",
     "把参数原样交给 knap。",
     [_p("args", "参数数组", "array", required=True)],
     returns="原样输出")
def c_knap_raw(args):
    lst = args if isinstance(args, list) else [str(args)]
    rc, out, err = _cli("knap", lst, timeout=600)
    return {"ok": rc == 0, "rc": rc, "args": lst,
            "out": (out or "")[-8000:], "error": (err or "")[-2000:]}


# ---------------------------------------------------------------- JSON Canvas
def _canvas_load(path):
    p = str(path or "").strip()
    if not p:
        raise ValueError("需要 path（.canvas 文件路径）")
    if not os.path.isfile(p):
        return {"nodes": [], "edges": []}, p
    with open(p, "r", encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d, dict):
        raise ValueError("不是合法的 canvas 文件（顶层必须是对象）")
    d.setdefault("nodes", [])
    d.setdefault("edges", [])
    return d, p


def _canvas_save(path, d):
    p = _assert_safe_write_path(path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    return p


def _nid(used):
    for _i in range(500):
        x = uuid.uuid4().hex[:16]
        if x not in used:
            return x
    raise ValueError("无法生成不冲突的节点 id")


def _canvas_check(d):
    nodes = [n for n in (d.get("nodes") or []) if isinstance(n, dict)]
    edges = [e for e in (d.get("edges") or []) if isinstance(e, dict)]
    ids = [n.get("id") for n in nodes if n.get("id")]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    idset = set(ids)
    dangling = [e.get("id") for e in edges
                if e.get("fromNode") not in idset or e.get("toNode") not in idset]
    bad_type = [n.get("id") for n in nodes
                if n.get("type") not in ("text", "file", "link", "group")]
    return {"nodes": len(nodes), "edges": len(edges),
            "duplicate_node_ids": dup, "dangling_edges": dangling,
            "bad_node_types": bad_type,
            "valid": not dup and not dangling and not bad_type}


def _node_payload(kind, text="", file="", url="", x=0, y=0, w=400, h=200,
                  color="", label="", background="", subpath=""):
    kind = str(kind or "text").lower()
    if kind not in ("text", "file", "link", "group"):
        raise ValueError("type 只能是 text / file / link / group")
    n = {"id": "", "type": kind, "x": int(x), "y": int(y),
         "width": max(60, int(w)), "height": max(40, int(h))}
    if kind == "text":
        n["text"] = str(text or "")
    elif kind == "file":
        if not file:
            raise ValueError("file 类型需要 file")
        n["file"] = str(file)
        if subpath:
            n["subpath"] = str(subpath)
    elif kind == "link":
        if not url:
            raise ValueError("link 类型需要 url")
        n["url"] = str(url)
    else:
        n["label"] = str(label or text or "分组")
        if background:
            n["background"] = str(background)
        n["backgroundStyle"] = "cover"
    if color:
        n["color"] = str(color)
    return n


@cap("canvas_create", "canvas", "新建画布",
     "创建一个 JSON Canvas 1.0 文件（Obsidian 可直接打开）。nodes / edges 可留空，之后再加。",
     [_p("path", "保存路径（.canvas）", required=True),
      _p("nodes", "初始节点（可选）", "array"),
      _p("edges", "初始连线（可选）", "array")],
     returns="画布统计与校验结果")
def c_canvas_create(path, nodes=None, edges=None):
    d = {"nodes": [], "edges": []}
    used = set()
    for n in nodes or []:
        if not isinstance(n, dict):
            continue
        got = _node_payload(n.get("type"), n.get("text"), n.get("file"), n.get("url"),
                            n.get("x", 0), n.get("y", 0), n.get("width", 400),
                            n.get("height", 200), n.get("color"), n.get("label"),
                            n.get("background"), n.get("subpath", ""))
        got["id"] = n.get("id") or _nid(used)
        used.add(got["id"])
        d["nodes"].append(got)
    for e in edges or []:
        if not isinstance(e, dict):
            continue
        e = dict(e)
        e["id"] = e.get("id") or _nid(used)
        used.add(e["id"])
        d["edges"].append(e)
    p = _canvas_save(path, d)
    return {"ok": True, "path": p, "check": _canvas_check(d)}


@cap("canvas_add_node", "canvas", "加一个节点",
     "往画布里加一个文本 / 文件 / 链接 / 分组节点，自动分配不冲突的 16 位 hex id。",
     [_p("path", "画布路径", required=True),
      _p("type", "节点类型", options=["text", "file", "link", "group"], default="text"),
      _p("text", "文本内容（text 类型）或分组名", kind="text"),
      _p("file", "文件（file 类型，仓库内相对路径）"),
      _p("url", "网址（link 类型）"),
      _p("x", "x", "int", default=0),
      _p("y", "y", "int", default=0),
      _p("width", "宽", "int", default=400),
      _p("height", "高", "int", default=200),
      _p("color", "颜色", help="1-6 或 #RRGGBB"),
      _p("label", "分组标题（group 类型）"),
      _p("subpath", "文件内锚点（file 类型，#标题）")],
     returns="新节点 id")
def c_canvas_add_node(path, type="text", text="", file="", url="", x=0, y=0,
                      width=400, height=200, color="", label="", subpath=""):
    d, p = _canvas_load(path)
    used = {n.get("id") for n in d["nodes"] if isinstance(n, dict)}
    used |= {e.get("id") for e in d["edges"] if isinstance(e, dict)}
    n = _node_payload(type, text, file, url, x, y, width, height, color, label, "", subpath)
    n["id"] = _nid(used)
    d["nodes"].append(n)
    _canvas_save(p, d)
    return {"ok": True, "id": n["id"], "path": os.path.abspath(p), "check": _canvas_check(d)}


@cap("canvas_add_edge", "canvas", "连一条线",
     "在两个节点之间连一条边，可指定端点方向、箭头样式与标签。",
     [_p("path", "画布路径", required=True),
      _p("from_node", "起点节点 id", required=True),
      _p("to_node", "终点节点 id", required=True),
      _p("label", "线上的字"),
      _p("from_side", "起点接边方向", options=["top", "right", "bottom", "left"]),
      _p("to_side", "终点接边方向", options=["top", "right", "bottom", "left"]),
      _p("color", "颜色"),
      _p("to_end", "终点箭头", options=["none", "arrow"], default="arrow")],
     returns="新边 id")
def c_canvas_add_edge(path, from_node, to_node, label="", from_side="", to_side="",
                      color="", to_end="arrow"):
    d, p = _canvas_load(path)
    ids = {n.get("id") for n in d["nodes"] if isinstance(n, dict)}
    if from_node not in ids:
        return {"ok": False, "error": "起点节点不存在：%s" % from_node}
    if to_node not in ids:
        return {"ok": False, "error": "终点节点不存在：%s" % to_node}
    used = ids | {e.get("id") for e in d["edges"] if isinstance(e, dict)}
    e = {"id": _nid(used), "fromNode": from_node, "toNode": to_node}
    if label:
        e["label"] = str(label)
    if from_side:
        e["fromSide"] = str(from_side)
    if to_side:
        e["toSide"] = str(to_side)
    if color:
        e["color"] = str(color)
    if to_end:
        e["toEnd"] = str(to_end)
    d["edges"].append(e)
    _canvas_save(p, d)
    return {"ok": True, "id": e["id"], "path": os.path.abspath(p), "check": _canvas_check(d)}


@cap("canvas_auto_layout", "canvas", "自动排布",
     "把画布里的节点按网格重新摆好，避免重叠成一团。",
     [_p("path", "画布路径", required=True),
      _p("cols", "每行几个", "int", default=4),
      _p("gap_x", "横向间距", "int", default=60),
      _p("gap_y", "纵向间距", "int", default=60)],
     returns="排布结果")
def c_canvas_auto_layout(path, cols=4, gap_x=60, gap_y=60):
    d, p = _canvas_load(path)
    cols = max(1, int(cols or 4))
    x = y = 0
    row_h = 0
    for i, n in enumerate(d["nodes"]):
        if not isinstance(n, dict):
            continue
        if i and i % cols == 0:
            x = 0
            y += row_h + gap_y
            row_h = 0
        n["x"] = x
        n["y"] = y
        x += int(n.get("width") or 400) + gap_x
        row_h = max(row_h, int(n.get("height") or 200))
    _canvas_save(p, d)
    return {"ok": True, "path": os.path.abspath(p), "nodes": len(d["nodes"]), "cols": cols}


@cap("canvas_read", "canvas", "读画布",
     "读出画布的节点与连线（带校验），用于检查或继续编辑。",
     [_p("path", "画布路径", required=True)],
     returns="节点 / 连线 / 校验")
def c_canvas_read(path):
    d, p = _canvas_load(path)
    return {"ok": True, "path": os.path.abspath(p), "nodes": d["nodes"],
            "edges": d["edges"], "check": _canvas_check(d)}


@cap("canvas_validate", "canvas", "校验画布",
     "检查 id 是否重复、连线是否指向存在的节点、节点类型是否合法。",
     [_p("path", "画布路径", required=True)],
     returns="校验结果")
def c_canvas_validate(path):
    d, p = _canvas_load(path)
    chk = _canvas_check(d)
    return {"ok": chk["valid"], "path": os.path.abspath(p), "check": chk}


@cap("canvas_from_points", "canvas", "知识树 → 画布",
     "把一个主题（或整个领域）的知识点直接生成思维导图画布：中心是主题，四周挂知识点，"
     "重要度越高颜色越醒目。这是把知识树变成可看图的最快路径。",
     [_p("path", "保存路径（.canvas）", required=True),
      _p("domain", "领域（留空 = 全部领域）"),
      _p("topic", "主题（留空 = 该领域全部主题）"),
      _p("limit", "最多多少个知识点", "int", default=40)],
     needs_conn=True,
     returns="生成结果")
def c_canvas_from_points(path, domain="", topic="", limit=40, conn=None):
    if conn is None:
        return {"ok": False, "error": "这个能力需要在服务端执行（需要数据库连接）"}
    lim = max(1, int(limit or 40))
    sql = ("SELECT id, domain, topic, title, thesis, importance FROM kt_points "
           "WHERE status='active'")
    params = []
    if domain:
        sql += " AND domain=?"
        params.append(domain)
    if topic:
        sql += " AND topic=?"
        params.append(topic)
    sql += " ORDER BY importance DESC, id LIMIT ?"
    params.append(lim)
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    if not rows:
        return {"ok": False, "error": "没有匹配的知识点，换个领域 / 主题试试"}

    center_label = ("%s · %s" % (domain, topic)) if (domain and topic) else (domain or topic or "知识全景")
    d = {"nodes": [], "edges": []}
    used = set()
    root = _node_payload("group", label=center_label, x=-40, y=-40,
                         w=1200, h=900, color="4")
    root["id"] = _nid(used)
    used.add(root["id"])
    d["nodes"].append(root)

    cols = 4
    for i, r in enumerate(rows):
        col, row = i % cols, i // cols
        n = _node_payload("text",
                          text="**%s**\n\n%s\n\n—— %s · %s" % (
                              r.get("title") or "", r.get("thesis") or "",
                              r.get("domain") or "", r.get("topic") or ""),
                          x=120 + col * 300, y=120 + row * 240, w=260, h=200,
                          color=str(min(6, max(1, int(r.get("importance") or 3)))))
        n["id"] = _nid(used)
        used.add(n["id"])
        d["nodes"].append(n)
        e = {"id": _nid(used), "fromNode": root["id"], "toNode": n["id"],
             "fromSide": "bottom", "toSide": "top", "toEnd": "arrow"}
        used.add(e["id"])
        d["edges"].append(e)
    p = _canvas_save(path, d)
    return {"ok": True, "path": p, "points": len(rows),
            "center": center_label, "check": _canvas_check(d)}


# ---------------------------------------------------------------- Obsidian Bases
_BASE_TOP_KEYS = ("filters", "formulas", "properties", "summaries", "views")
_BASE_VIEW_TYPES = ("table", "cards", "list", "map", "kanban")
_YAML_SPECIAL = ":#{}[],&*?|<>=!%@"


def _y_scalar(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v)
    if s == "":
        return '""'
    plain = (not any(ch in _YAML_SPECIAL for ch in s)) and chr(96) not in s \
        and s == s.strip() and s[0] not in "-?:!&*|>%@"
    if plain:
        return s
    if "'" not in s:
        return "'" + s + "'"
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _y_dump(obj, indent=0):
    pad = "  " * indent
    lines = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, dict):
                lines.append("%s%s:" % (pad, k))
                lines.extend(_y_dump(v, indent + 1))
            elif isinstance(v, list):
                if not v:
                    lines.append("%s%s: []" % (pad, k))
                    continue
                lines.append("%s%s:" % (pad, k))
                for item in v:
                    if isinstance(item, dict):
                        sub = _y_dump(item, indent + 2)
                        if sub:
                            sub[0] = pad + "  - " + sub[0].strip()
                            lines.extend(sub)
                    elif isinstance(item, list):
                        lines.append("%s  - %s" % (pad, json.dumps(item, ensure_ascii=False)))
                    else:
                        lines.append("%s  - %s" % (pad, _y_scalar(item)))
            else:
                lines.append("%s%s: %s" % (pad, k, _y_scalar(v)))
    return lines


def _base_validate(path):
    p = str(path or "")
    if not os.path.isfile(p):
        return {"valid": False, "errors": ["文件不存在：%s" % p]}
    text = _read_text(p, 200000)
    errors = []
    try:
        import yaml
    except ImportError:
        if not re.search(r"^views\s*:", text, re.M):
            errors.append("缺少 views")
        return {"valid": not errors, "errors": errors, "parser": "regex",
                "note": "未安装 PyYAML，只做了结构检查"}
    try:
        spec = yaml.safe_load(text)
    except Exception as ex:  # noqa: BLE001
        return {"valid": False, "errors": ["YAML 语法错误：%s" % ex]}
    if not isinstance(spec, dict):
        return {"valid": False, "errors": ["顶层必须是映射"]}
    unknown = [k for k in spec if k not in _BASE_TOP_KEYS]
    if unknown:
        errors.append("未知顶层键：%s（应为 %s）" % (", ".join(unknown), "/".join(_BASE_TOP_KEYS)))
    forms = spec.get("formulas") or {}
    views = spec.get("views") or []
    if not isinstance(views, list) or not views:
        errors.append("views 必须是非空数组")
    else:
        for i, v in enumerate(views):
            if not isinstance(v, dict):
                errors.append("views[%d] 不是映射" % i)
                continue
            if v.get("type") not in _BASE_VIEW_TYPES:
                errors.append("views[%d].type 必须是 %s" % (i, "/".join(_BASE_VIEW_TYPES)))
            for o in (v.get("order") or []):
                if isinstance(o, str) and o.startswith("formula.") and isinstance(forms, dict):
                    if o.split(".", 1)[1] not in forms:
                        errors.append("views[%d].order 引用了未定义的公式 %s" % (i, o))
    return {"valid": not errors, "errors": errors, "keys": list(spec.keys()),
            "views": len(views), "parser": "yaml"}


def _base_write(path, spec):
    p = _assert_safe_write_path(path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    body = "\n".join(_y_dump(spec)) + "\n"
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    return p, body


@cap("base_create", "base", "新建数据视图（.base）",
     "按 Obsidian Bases 规范写一个 .base 文件：filters 选笔记、formulas 算字段、"
     "views 配表格 / 卡片 / 列表 / 地图 / 看板。spec 直接给完整结构。",
     [_p("path", "保存路径（.base）", required=True),
      _p("spec", "完整结构（YAML 对应的对象）", "object", required=True)],
     returns="写入结果与校验")
def c_base_create(path, spec):
    if not isinstance(spec, dict):
        return {"ok": False, "error": "spec 必须是对象"}
    unknown = [k for k in spec if k not in _BASE_TOP_KEYS]
    if unknown:
        return {"ok": False, "error": "未知顶层键：%s（应为 %s）"
                % (", ".join(unknown), "/".join(_BASE_TOP_KEYS))}
    p, body = _base_write(path, spec)
    chk = _base_validate(p)
    return {"ok": chk.get("valid", False), "path": p, "bytes": len(body),
            "check": chk, "yaml": body[:4000]}


@cap("base_table", "base", "快速建表格视图",
     "一行搞定最常用场景：按条件筛笔记，按某字段排序，列出指定列。",
     [_p("path", "保存路径（.base）", required=True),
      _p("name", "视图名", default="全部笔记"),
      _p("filters", "筛选条件", "array",
         help="每个元素是一条表达式，例如 type == \"主题\" 或 file.hasTag(\"选题\")"),
      _p("order", "列（按顺序）", "array",
         help="file.name / domain / topic / points / importance / file.mtime"),
      _p("sort_by", "排序字段", default="points"),
      _p("sort_dir", "排序方向", options=["DESC", "ASC"], default="DESC"),
      _p("limit", "最多几行", "int", default=50)],
     returns="写入结果与校验")
def c_base_table(path, name="全部笔记", filters=None, order=None,
                 sort_by="points", sort_dir="DESC", limit=50):
    conds = [str(x) for x in (filters or []) if str(x).strip()]
    cols = [str(x) for x in (order or []) if str(x).strip()] or \
           ["file.name", "domain", "topic", "points", "importance"]
    view = {"type": "table", "name": name or "全部笔记",
            "limit": int(limit or 50), "order": cols}
    if sort_by:
        view["sort"] = [{"property": str(sort_by),
                         "direction": str(sort_dir or "DESC").upper()}]
    spec = {}
    if conds:
        spec["filters"] = {"and": conds} if len(conds) > 1 else conds[0]
    spec["views"] = [view]
    p, body = _base_write(path, spec)
    chk = _base_validate(p)
    return {"ok": chk.get("valid", False), "path": p, "check": chk, "yaml": body[:4000]}


@cap("base_validate", "base", "校验 .base 文件",
     "检查顶层键、视图类型、公式引用是否正确。装了 PyYAML 会做真 YAML 解析。",
     [_p("path", ".base 文件路径", required=True)],
     returns="校验结果")
def c_base_validate(path):
    got = _base_validate(path)
    return {"ok": got.get("valid", False), "check": got}


@cap("base_from_topics", "base", "知识树 → 数据视图",
     "把知识树的「主题」变成一张可排序、可筛选的表格视图（按领域分组、按知识点数排序）。"
     "需要先跑一次 vault_sync。",
     [_p("path", "保存路径（.base）", required=True),
      _p("name", "视图名", default="知识树 · 主题"),
      _p("domain", "只看某个领域（留空 = 全部）")],
     needs_conn=True,
     returns="写入结果")
def c_base_from_topics(path, name="知识树 · 主题", domain="", conn=None):
    conds = ['type == "主题"']
    if domain:
        conds.append('domain == "%s"' % str(domain).replace('"', "'"))
    spec = {
        "filters": {"and": conds},
        "views": [{"type": "table", "name": name or "知识树 · 主题", "limit": 200,
                   "groupBy": {"property": "domain", "direction": "ASC"},
                   "sort": [{"property": "points", "direction": "DESC"}],
                   "order": ["file.name", "domain", "topic", "points", "importance"]}],
    }
    p, body = _base_write(path, spec)
    chk = _base_validate(p)
    return {"ok": chk.get("valid", False), "path": p, "check": chk, "yaml": body[:4000]}


# ---------------------------------------------------------------- Obsidian Markdown
_CALLOUT_KINDS = ("note", "info", "tip", "success", "question", "warning", "failure",
                  "danger", "bug", "example", "quote", "abstract", "todo")


@cap("note_callout", "note", "生成 Callout 块",
     "Obsidian 的强调块语法：类型 + 标题 + 正文，可折叠。",
     [_p("kind", "类型", options=list(_CALLOUT_KINDS), default="note"),
      _p("title", "标题"),
      _p("body", "正文", kind="text"),
      _p("collapsible", "可折叠", "bool", default=False),
      _p("collapsed", "默认收起", "bool", default=False)],
     returns="Markdown 片段")
def c_note_callout(kind="note", title="", body="", collapsible=False, collapsed=False):
    k = str(kind or "note").lower()
    if k not in _CALLOUT_KINDS:
        k = "note"
    mark = ""
    if collapsible:
        mark = "-" if collapsed else "+"
    head = "> [!%s]%s %s" % (k, mark, str(title or "").strip())
    out = [head.rstrip()]
    for line in str(body or "").splitlines():
        out.append("> " + line if line.strip() else ">")
    return {"ok": True, "markdown": "\n".join(out)}


@cap("note_embed", "note", "生成嵌入语法",
     "Obsidian 的嵌入：整篇笔记、图片、标题块、区块引用、搜索结果。",
     [_p("target", "目标（笔记名 / 图片路径 / 标题 / 关键词）", required=True),
      _p("kind", "嵌入类型", options=["note", "image", "heading", "block", "search"],
         default="note"),
      _p("alias", "显示替代文字"),
      _p("width", "图片宽度", "int", default=0)],
     returns="Markdown 片段")
def c_note_embed(target, kind="note", alias="", width=0):
    t = str(target or "").strip()
    k = str(kind or "note").lower()
    if k == "search":
        return {"ok": True, "markdown": "~~~query\n%s\n~~~" % t}
    inner = t
    if k == "heading":
        inner = t if t.startswith("#") else "#" + t
    elif k == "block":
        inner = t if t.startswith("^") else "^" + t
    if alias:
        inner = "%s|%s" % (inner, alias)
    if k == "image" and width:
        inner = "%s|%d" % (inner, int(width))
    return {"ok": True, "markdown": "![[%s]]" % inner}


@cap("note_link", "note", "生成双链",
     "生成 [[笔记]] 或 [[笔记|显示名]]。",
     [_p("target", "笔记名", required=True),
      _p("alias", "显示名")],
     returns="Markdown 片段")
def c_note_link(target, alias=""):
    t = str(target or "").strip()
    if not t:
        return {"ok": False, "error": "需要 target"}
    return {"ok": True, "markdown": "[[%s]]" % (t if not alias else "%s|%s" % (t, alias))}


@cap("note_write", "note", "写一篇 Obsidian 笔记",
     "带 YAML 属性（tags / aliases / 自定义字段）、可选 Callout 与嵌入，直接写进知识库镜像，"
     "Obsidian 打开即可看到双链与属性。",
     [_p("name", "笔记名（文件名）", required=True),
      _p("body", "正文", kind="text"),
      _p("title", "标题（默认同笔记名）"),
      _p("dir", "子目录", default="笔记"),
      _p("tags", "标签", "array"),
      _p("props", "其他属性（对象）", "object"),
      _p("callout_kind", "顶部 Callout 类型", options=[""] + list(_CALLOUT_KINDS), default=""),
      _p("callout_body", "顶部 Callout 正文", kind="text"),
      _p("embeds", "要嵌入的笔记 / 图片", "array")],
     returns="写入路径")
def c_note_write(name, body="", title="", dir="笔记", tags=None, props=None,
                 callout_kind="", callout_body="", embeds=None):
    I = _integrations()
    nm = re.sub(r"""[\\/:*?"<>|\r\n\t]+""", " ", str(name or "")).strip() or \
        ("笔记-%s" % uuid.uuid4().hex[:6])
    sub = str(dir or "笔记").strip().strip("/").replace("\\", "/")
    rel = "%s/%s.md" % (sub, nm[:80]) if sub else "%s.md" % nm[:80]

    fm = {"type": "笔记", "title": (title or nm)}
    tg = [str(x).strip() for x in (tags or []) if str(x).strip()]
    if tg:
        fm["tags"] = tg
    for k, v in (props or {}).items():
        fm[str(k)] = [str(x) for x in v] if isinstance(v, (list, tuple)) else v

    lines = ["---"]
    for k, v in fm.items():
        if isinstance(v, list):
            lines.append("%s: [%s]" % (k, ", ".join(str(x) for x in v)))
        elif isinstance(v, bool):
            lines.append("%s: %s" % (k, "true" if v else "false"))
        elif isinstance(v, (int, float)):
            lines.append("%s: %s" % (k, v))
        else:
            lines.append('%s: "%s"' % (k, str(v).replace('"', "'")[:400]))
    lines.append("---")
    lines.append("")
    lines.append("# %s" % (title or nm))
    lines.append("")
    if callout_kind:
        lines.append(c_note_callout(callout_kind, title or "提示", callout_body).get("markdown", ""))
        lines.append("")
    if body:
        lines.append(str(body).strip())
        lines.append("")
    for e in (embeds or []):
        e = str(e or "").strip()
        if not e:
            continue
        kind = "image" if re.search(r"\.(png|jpe?g|gif|webp|svg)$", e, re.I) else "note"
        lines.append(c_note_embed(e, kind).get("markdown", ""))
        lines.append("")

    text = "\n".join(lines).rstrip() + "\n"
    fp = _vault_write(I.VAULT_DIR, rel, text)
    return {"ok": True, "path": fp, "rel": rel, "chars": len(text),
            "note": "已写进知识库镜像，Obsidian 打开该目录即可看到"}


# ---------------------------------------------------------------- vault
def _vault_path(root, rel):
    root = os.path.normpath(root)
    p = os.path.normpath(os.path.join(root, str(rel or "").replace("/", os.sep)))
    if p != root and not p.startswith(root + os.sep):
        raise ValueError("路径越界（只允许写在知识库镜像目录内）")
    return p


def _vault_write(root, rel, text):
    p = _vault_path(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text or "")
    return p


@cap("vault_write", "vault", "往镜像里写文件",
     "在知识库镜像（Obsidian 仓库）里写一个 Markdown 文件，可指定子目录。",
     [_p("rel", "相对路径（如 笔记/选题.md）", required=True),
      _p("content", "文件内容", kind="text", required=True)],
     returns="绝对路径")
def c_vault_write(rel, content):
    I = _integrations()
    I.ensure_dirs()
    fp = _vault_write(I.VAULT_DIR, rel, content)
    return {"ok": True, "path": fp, "rel": rel, "chars": len(content or "")}


@cap("vault_read", "vault", "读镜像里的文件",
     "读知识库镜像里的一个 Markdown 文件。",
     [_p("rel", "相对路径", required=True),
      _p("limit", "最多字符", "int", default=200000)],
     returns="文件内容")
def c_vault_read(rel, limit=200000):
    I = _integrations()
    fp = _vault_path(I.VAULT_DIR, rel)
    if not os.path.isfile(fp):
        return {"ok": False, "error": "文件不存在：%s" % rel}
    return {"ok": True, "rel": rel, "path": fp, "content": _read_text(fp, int(limit or 200000))}


@cap("vault_list", "vault", "列镜像目录",
     "列出知识库镜像里某个目录下的文件。",
     [_p("dir", "子目录（留空 = 根）", default="")],
     returns="文件清单")
def c_vault_list(dir=""):
    I = _integrations()
    I.ensure_dirs()
    d = _vault_path(I.VAULT_DIR, dir or ".")
    if not os.path.isdir(d):
        return {"ok": False, "error": "目录不存在：%s" % dir}
    rows = []
    for name in sorted(os.listdir(d))[:1000]:
        fp = os.path.join(d, name)
        rows.append({"name": name, "dir": os.path.isdir(fp),
                     "kb": (os.path.getsize(fp) // 1024) if os.path.isfile(fp) else 0})
    return {"ok": True, "dir": dir or "/", "root": I.VAULT_DIR, "entries": rows}


@cap("vault_sync", "vault", "同步知识库镜像",
     "把数据库里的原文与知识树重新导出成 Obsidian 仓库（QMD 的索引源）。改完库以后跑一次。",
     [_p("with_points", "带上知识点", "bool", default=True)],
     needs_conn=True,
     returns="同步统计")
def c_vault_sync(with_points=True, conn=None):
    if conn is None:
        return {"ok": False, "error": "这个能力需要在服务端执行（需要数据库连接）"}
    I = _integrations()
    return I.vault_sync(conn, with_points=bool(with_points))


@cap("vault_status", "vault", "镜像与索引状态",
     "一次看全：镜像里有多少原文与主题、索引多大、向量建了多少、还差多少。",
     returns="状态汇总")
def c_vault_status():
    I = _integrations()
    out = {"ok": True, "vault": I.VAULT_DIR}
    try:
        out["qmd"] = I.qmd_status()
    except Exception as ex:  # noqa: BLE001
        out["qmd"] = {"error": str(ex)}
    try:
        out["progress"] = I.qmd_progress()
    except Exception as ex:  # noqa: BLE001
        out["progress"] = {"error": str(ex)}
    return out


# ---------------------------------------------------------------- 自检
def selftest():
    """跑一遍能力表的连通性自检（不写任何业务数据）。"""
    R = readiness()
    out = {"readiness": R, "caps": len(_ORDER), "groups": groups(), "checks": []}
    if R["qmd"]["ready"]:
        rc, o, e = _cli("qmd", ["status"], timeout=180)
        out["checks"].append({"cap": "qmd_status", "ok": rc == 0,
                              "detail": (o or e or "")[:400]})
    if R["defuddle"]["ready"]:
        rc, o, e = _cli("defuddle", ["--version"], timeout=60)
        out["checks"].append({"cap": "defuddle", "ok": rc == 0,
                              "detail": (o or e or "").strip()[:120]})
    if R["knap"]["ready"]:
        fp = _write_tmp("knap_self", "# {{ t }}", ".md")
        dp = _write_tmp("knap_self", '{"t":"ok"}', ".json")
        rc, o, e = _cli("knap", ["render", fp, "-d", dp], timeout=120)
        out["checks"].append({"cap": "knap_render", "ok": rc == 0 and "ok" in (o or ""),
                              "detail": (o or e or "").strip()[:120]})
    if R["markitdown"]["ready"]:
        out["checks"].append({"cap": "markitdown", "ok": True, "detail": "import 成功"})
    out["ok"] = all(c["ok"] for c in out["checks"])
    return out
