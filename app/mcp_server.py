#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
助跑AI 文本知识库 · MCP 服务器（多传输：stdio / Streamable-HTTP / HTTP+SSE）

用途：让任何支持 MCP 的客户端直接连接本机文本知识库——DeepSeek(DSH)、
      ChatGPT 自定义连接器、豆包、WorkBuddy、Claude Desktop、Cursor 等，
      检索知识、读取知识树、把 AI 生成的新知识/想法挂回知识树、围绕知识库问答、一键拆解。

两种运行方式：
  1) stdio（默认）——本地客户端（DESKTOP / DSH / Claude Desktop / Cursor）拉起进程：
       python mcp_server.py
  2) HTTP（给云端 / 远程客户端用，ChatGPT、豆包、WorkBuddy、DeepSeek 网页版等）：
       python mcp_server.py --http --host 127.0.0.1 --port 8766
     提供三个端点：
       POST /mcp        —— Streamable HTTP（推荐，一次请求一次响应，JSON）
       GET  /sse        —— 旧版 HTTP+SSE 传输的订阅流（event: endpoint / message）
       POST /messages   —— 旧版 HTTP+SSE 传输的消息上行（?session_id=...）
       GET  /           —— 说明页 + 工具清单 + 各平台配置片段

安全：
  · 默认只监听 127.0.0.1。要让云端访问，需用隧道（cloudflared / ngrok / frp）把它
    暴露成公网 HTTPS 地址，再把该地址填进客户端的 MCP 配置。
  · 设环境变量 ZP_MCP_TOKEN=你的令牌 后，请求必须带 Authorization: Bearer <令牌>
    （或 ?token=<令牌>），否则 401。
  · ZP_API_BASE 指向主程序 HTTP API（默认 http://127.0.0.1:8765）。

本文件纯标准库实现，零第三方依赖；作为“桥”，把 MCP 的 tools/call 转成本地 HTTP API，
所以主程序（助跑AI 文本知识库 桌面端）需要处于打开/运行状态。
"""
import argparse
import json
import os
import queue
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_BASE = os.environ.get("ZP_API_BASE", "http://127.0.0.1:8765").rstrip("/")
SERVER_NAME = "text-knowledge-base"
SERVER_VERSION = "1.27.0"
PROTOCOL_VERSION = "2025-06-18"          # 协商时优先回显客户端版本；这是我们的默认/最高版本
MCP_TOKEN = os.environ.get("ZP_MCP_TOKEN", "").strip()

TOOLS = [
    {
        "name": "kb_search",
        "description": "在本地文本知识库中检索知识点与原文文章。返回知识点 id、领域/主题、标题、论点，以及匹配的原文文章 id，可用于后续 kb_point / 打开原文。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索关键词或自然语言查询"},
                "limit": {"type": "integer", "description": "最多返回条数，默认 10", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "kb_tree",
        "description": "获取知识树总览：所有领域 → 每个领域下的主题 → 每个主题下的知识点（含标题与论点）。适合先摸清知识库结构。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "kb_point",
        "description": "读取某个知识点的完整内容：论点、正文、标签、其来源原文、相关知识点、以及二次创作问题。",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer", "description": "知识点 id"}},
            "required": ["id"],
        },
    },
    {
        "name": "kb_add",
        "description": "把一条新知识/想法挂到知识树的指定「领域 · 主题」下。title/thesis/body 至少要有其一。可指定 tags、questions、importance(1-5)。若领域或主题不存在会自动创建。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "知识点标题"},
                "thesis": {"type": "string", "description": "一句话论点/核心结论"},
                "body": {"type": "string", "description": "知识正文（可长）"},
                "domain": {"type": "string", "description": "领域，如：内容运营"},
                "topic": {"type": "string", "description": "主题，如：选题策略"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "questions": {"type": "array", "items": {"type": "string"}, "description": "围绕该知识的思辨问题"},
                "importance": {"type": "integer", "description": "重要度 1-5", "default": 3},
                "force": {"type": "boolean", "description": "若已有重复知识点仍要强制新增，置 true（默认 false，重复会被拦截并提示）", "default": False},
            },
            "required": [],
        },
    },
    {
        "name": "kb_duplicates",
        "description": "扫描全库，返回重复/近似重复的知识点簇。每簇给出建议保留的 keep_id 与全部 items，供调用方决定删除或合并。只读。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "threshold": {"type": "number", "description": "近似阈值 0.5~0.999，默认 0.85；越高越严格", "default": 0.85},
            },
            "required": [],
        },
    },
    {
        "name": "kb_delete",
        "description": "删除重复知识点，或把重复项合并进保留项。传 ids 直接删除；传 keep + remove 则把 remove 合并进 keep（保留其来源）后删除。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ids": {"type": "array", "items": {"type": "integer"}, "description": "要删除的知识点 id 列表"},
                "keep": {"type": "integer", "description": "合并时保留的知识点 id"},
                "remove": {"type": "array", "items": {"type": "integer"}, "description": "合并时被并入并删除的知识点 id 列表"},
            },
            "required": [],
        },
    },
    {
        "name": "kb_split",
        "description": "一键拆解：把一段含多个互不相关话题的长文本，按语义切成多个知识流，各自归入不同领域/主题并写入知识树。返回每个知识流及其新增知识点。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "要拆解的长文本（可含多个无关主题）"},
                "title": {"type": "string", "description": "可选，来源标题"},
                "use_ai": {"type": "boolean", "description": "是否用 AI 语义拆解，默认 true", "default": True},
            },
            "required": ["text"],
        },
    },
    {
        "name": "kb_ingest_url",
        "description": "把网址直接采集入本地知识库：X 帖子取作者/正文/引用/互动数据并下载图片与视频封面，普通网页用 MarkItDown 转 Markdown（保留标题层级、列表、表格），视频页登记标题/简介/封面。入库后可自动穿透整理并挂上知识树。可一次传多条（换行分隔）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "一条或多条网址，换行分隔"},
                "images": {"type": "boolean", "description": "是否下载图片，默认 true", "default": True},
                "video": {"type": "boolean", "description": "是否下载视频（慢），默认 false", "default": False},
                "auto_kt": {"type": "boolean", "description": "入库后是否自动穿透整理并挂上知识树，默认 true", "default": True},
                "per_url": {"type": "boolean", "description": "每条网址单独成文（默认同作者连续 X 帖合并成话题线）", "default": False},
            },
            "required": ["text"],
        },
    },
    {
        "name": "kb_hybrid_search",
        "description": "混合检索（BM25 + 向量 + 重排），覆盖整个 Markdown 镜像库含原文全文段落，适合「库里有没有讲过 XX」「找一下提到 YY 的段落」。要精确关键词结构用 kb_search，要语义找法用本工具。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "自然语言问题或关键词"},
                "limit": {"type": "integer", "description": "最多返回条数，默认 8", "default": 8},
                "mode": {"type": "string", "description": "auto|hybrid|lex|vec，默认 auto", "default": "auto"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "kb_media",
        "description": "读某篇文章附带的图片 / 视频清单（来源地址、本地路径、是否已下载、可直接访问的 /media/ 地址）。",
        "inputSchema": {
            "type": "object",
            "properties": {"entry_id": {"type": "integer", "description": "文章 id"}},
            "required": ["entry_id"],
        },
    },
    {
        "name": "kb_cap_list",
        "description": "列出本地「能力中心」的全部能力（MarkItDown 文档转换 / QMD 混合检索与索引维护 / Defuddle 网页正文 / Knap 模板渲染 / JSON Canvas 画布 / Obsidian Bases 数据视图 / Obsidian Markdown 笔记语法 / 知识库镜像 vault）。每个能力都带参数 schema 与是否就绪。想调用某个库的某功能，先看这里。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "group": {"type": "string", "description": "只列某一组：md / qmd / defuddle / knap / canvas / base / note / vault；留空列全部"},
            },
            "required": [],
        },
    },
    {
        "name": "kb_cap_run",
        "description": "执行能力中心里的任意一个能力（44 个），这是穿透三套外部库的统一入口。常用：qmd_query（混合检索最准）、qmd_search（关键词）、qmd_vsearch（按意思）、qmd_get（读一篇索引文件）、qmd_status / qmd_update / qmd_embed（索引维护）、md_convert（任意文档或网页转 Markdown）、defuddle_parse（网页正文抽取更干净）、knap_render（模板渲染）、canvas_from_points（知识树生成思维导图画布）、base_from_topics（知识树生成 .base 表格视图）、note_write（写 Obsidian 笔记）、vault_sync（重建镜像）、以及 qmd_raw / defuddle_raw / knap_raw（原样透传底层命令，库升级出新功能时用）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cap": {"type": "string", "description": "能力名，例如 qmd_query / md_convert / defuddle_parse / canvas_from_points"},
                "args": {"type": "object", "description": "该能力的参数对象，字段见 kb_cap_list 返回的 params"},
            },
            "required": ["cap"],
        },
    },
    {
        "name": "kb_topic",
        "description": "读一个主题（领域+主题）下的全部知识点、已生成的知识脉络与发散问题、以及来源文章清单。用于「这个主题讲了什么」「把某主题的知识整理出来」这类需求。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {"type": "string", "description": "领域名，见 kb_tree"},
                "topic": {"type": "string", "description": "主题名，见 kb_tree"},
            },
            "required": ["domain", "topic"],
        },
    },
    {
        "name": "kb_synth",
        "description": "为一个主题生成或刷新「知识脉络」：把该主题下所有知识点融合成 200~320 字综述 + 4~6 个可继续发散的问题，写给二次创作。批量模式可一次补齐全库缺口。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {"type": "string", "description": "单个主题时必填"},
                "topic": {"type": "string", "description": "单个主题时必填"},
                "min_points": {"type": "integer", "description": "批量模式：只看知识点数 ≥ 该值的主题，默认 3"},
                "limit": {"type": "integer", "description": "批量模式：最多处理多少个主题，0 为全部"},
                "refresh": {"type": "boolean", "description": "批量模式：已有脉络也重算，默认 false"},
            },
            "required": [],
        },
    },
    {
        "name": "kb_ask",
        "description": "围绕本地知识库提一个具体问题，返回带【知识点id】引用的答案。适合需要基于库内知识的单次问答。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "top_k": {"type": "integer", "description": "检索条数，默认 8", "default": 8},
            },
            "required": ["question"],
        },
    },
    {
        "name": "kb_chat",
        "description": "与知识库智能体多轮对话：可检索、可读取、也可把想法挂到知识树。history 为 [{role:'user'|'assistant', content:'...'}]。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string"},
                "history": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["message"],
        },
    },
    {
        "name": "kb_synthesize",
        "description": "研究合成：给一个主题/命题，自动全库多路检索真实素材→规划覆盖维度→逐维度取材生成→汇总成一份带来源引用的 Markdown 新文档（知识面梳理/洞察/方法/争议/灵感/行动），可保存为独立文档。用户说“做个关于XX的知识面/把库里相关的内容整理成新文档”时用。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "主题或命题，如：如何写出让人上头的钩子"},
                "mode": {"type": "string", "description": "auto|knowledge|insight|method|debate|inspire|action", "default": "auto"},
                "save": {"type": "boolean", "description": "是否存为独立文档，默认 true", "default": True},
                "max_sources": {"type": "integer", "description": "检索素材上限，默认 18", "default": 18},
            },
            "required": ["topic"],
        },
    },
]

SERVER_INSTRUCTIONS = (
    "这是用户的本地文本知识库（个人知识树）。你可以用 kb_search 检索、kb_tree 摸清结构、"
    "kb_point 读详情、kb_add 把新想法/知识挂到指定领域·主题、kb_split 把混杂长文拆成多个知识流、"
    "kb_duplicates / kb_delete 去重、kb_ask / kb_chat 基于库内知识问答；"
    "kb_ingest_url 把网址（X 帖子 / 网页 / 视频）直接采集入库并自动挂上知识树，"
    "kb_hybrid_search 做全库混合语义检索，kb_media 看某篇附带的图片与视频；"
    "kb_cap_list / kb_cap_run 是「能力中心」的统一入口，可穿透 MarkItDown / QMD / Defuddle / "
    "Knap / JSON Canvas / Obsidian Bases / Obsidian Markdown / 知识库镜像 vault 的全部功能。"
    "回复中引用知识点时标注【id】。"
)


def _http(method, path, body=None, timeout=180):
    url = API_BASE + path
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return json.loads(raw)
            except Exception:
                return {"ok": True, "raw": raw}
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return {"ok": False, "error": "HTTP %s" % e.code}
    except Exception as e:
        return {
            "ok": False,
            "error": "无法连接知识库主程序（%s）。请先打开「助跑AI 文本知识库」桌面端，或确认端口 8765 正常。" % e,
        }


def call_tool(name, args):
    args = args or {}
    if name == "kb_search":
        q = (args.get("query") or "").strip()
        if not q:
            return {"ok": False, "error": "query 不能为空"}
        return _http("GET", "/api/ai/search?q=%s&limit=%s" % (urllib.parse.quote(q), int(args.get("limit", 10) or 10)))
    if name == "kb_tree":
        return _http("GET", "/api/ai/kb/tree")
    if name == "kb_point":
        pid = args.get("id")
        if pid is None:
            return {"ok": False, "error": "缺少 id"}
        return _http("GET", "/api/ai/kb/point/%d" % int(pid))
    if name == "kb_add":
        return _http("POST", "/api/ai/kb/add", args)
    if name == "kb_duplicates":
        th = args.get("threshold", 0.85)
        return _http("GET", "/api/kt/duplicates?threshold=%s" % th)
    if name == "kb_delete":
        if args.get("keep") is not None and (args.get("remove") or []):
            return _http("POST", "/api/kt/duplicates/merge",
                         {"keep": args.get("keep"), "remove": args.get("remove") or []})
        ids = args.get("ids") or []
        return _http("POST", "/api/kt/duplicates/delete", {"ids": ids})
    if name == "kb_split":
        txt = (args.get("text") or "").strip()
        if not txt:
            return {"ok": False, "error": "text 不能为空"}
        return _http("POST", "/api/ai/split",
                     {"text": txt, "title": args.get("title") or "",
                      "use_ai": bool(args.get("use_ai", True))})
    if name == "kb_synthesize":
        topic = (args.get("topic") or "").strip()
        if not topic:
            return {"ok": False, "error": "topic 不能为空"}
        return _http("POST", "/api/syn/make",
                     {"topic": topic, "mode": args.get("mode") or "auto",
                      "save": bool(args.get("save", True)),
                      "max_sources": int(args.get("max_sources") or 18)})
    if name == "kb_ingest_url":
        txt = (args.get("text") or args.get("url") or "").strip()
        if not txt:
            return {"ok": False, "error": "text 不能为空"}
        return _http("POST", "/api/ingest/url", {
            "text": txt,
            "images": bool(args.get("images", True)),
            "video": bool(args.get("video", False)),
            "auto_kt": bool(args.get("auto_kt", True)),
            "per_url": bool(args.get("per_url", False)),
        })
    if name == "kb_hybrid_search":
        q = (args.get("query") or "").strip()
        if not q:
            return {"ok": False, "error": "query 不能为空"}
        return _http("POST", "/api/int/qmd/search", {
            "query": q, "limit": int(args.get("limit") or 8),
            "mode": args.get("mode") or "auto"})
    if name == "kb_media":
        eid = args.get("entry_id")
        if eid is None:
            return {"ok": False, "error": "缺少 entry_id"}
        return _http("GET", "/api/entries/%d/media" % int(eid))
    if name == "kb_cap_list":
        grp = (args.get("group") or "").strip()
        url = "/api/cap/list"
        if grp:
            url += "?group=" + urllib.parse.quote(grp)
        return _http("GET", url)
    if name == "kb_cap_run":
        cap = (args.get("cap") or "").strip()
        if not cap:
            return {"ok": False, "error": "cap 不能为空（先调 kb_cap_list 看可用能力）"}
        a = args.get("args")
        if not isinstance(a, dict):
            a = {k: v for k, v in args.items() if k not in ("cap", "args")}
        return _http("POST", "/api/cap/run", {"cap": cap, "args": a}, timeout=900)
    if name == "kb_topic":
        dom = (args.get("domain") or "").strip()
        tp = (args.get("topic") or "").strip()
        if not dom or not tp:
            return {"ok": False, "error": "domain 与 topic 都要给（先调 kb_tree 看有哪些）"}
        return _http("GET", "/api/kt/topic?domain=%s&topic=%s"
                     % (urllib.parse.quote(dom), urllib.parse.quote(tp)))
    if name == "kb_synth":
        dom = (args.get("domain") or "").strip()
        tp = (args.get("topic") or "").strip()
        if dom and tp:
            return _http("POST", "/api/kt/topic/synth", {"domain": dom, "topic": tp}, timeout=600)
        return _http("POST", "/api/kt/synth/batch", {
            "min_points": int(args.get("min_points") or 3),
            "limit": int(args.get("limit") or 0),
            "refresh": bool(args.get("refresh", False)),
        })
    if name == "kb_ask":
        q = (args.get("question") or "").strip()
        if not q:
            return {"ok": False, "error": "question 不能为空"}
        return _http("POST", "/api/ai/answer", {"question": q, "top_k": int(args.get("top_k", 8) or 8)})
    if name == "kb_chat":
        msg = (args.get("message") or "").strip()
        if not msg:
            return {"ok": False, "error": "message 不能为空"}
        return _http("POST", "/api/ai/chat", {"message": msg, "history": args.get("history") or []})
    return {"ok": False, "error": "未知工具：%s" % name}


def _result_text(obj):
    try:
        return json.dumps(obj, ensure_ascii=False, indent=2)
    except Exception:
        return str(obj)


def handle(msg):
    """处理一条 JSON-RPC 请求，返回响应 dict（通知则返回 None）。"""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    mid = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}

    if method == "initialize":
        pv = params.get("protocolVersion")
        return {
            "jsonrpc": "2.0", "id": mid,
            "result": {
                "protocolVersion": pv if isinstance(pv, str) and pv else PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": SERVER_INSTRUCTIONS,
            },
        }
    if method == "notifications/initialized" or (isinstance(method, str) and method.startswith("notifications/")):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method in ("tools/list", "list_tools"):
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method in ("tools/call", "call_tool"):
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            out = call_tool(name, args)
        except Exception as e:
            out = {"ok": False, "error": "工具执行异常：%s" % e}
        is_err = bool(isinstance(out, dict) and out.get("ok") is False)
        return {
            "jsonrpc": "2.0", "id": mid,
            "result": {
                "content": [{"type": "text", "text": _result_text(out)}],
                "isError": is_err,
            },
        }
    if method in ("resources/list", "prompts/list"):
        key = "resources" if method == "resources/list" else "prompts"
        return {"jsonrpc": "2.0", "id": mid, "result": {key: []}}
    if mid is None:
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Method not found: %s" % method}}


def process_payload(msg):
    """处理单条或批量请求，返回要回写的对象（可能为 None）。"""
    batch = isinstance(msg, list)
    msgs = msg if batch else [msg]
    resps = []
    for m in msgs:
        r = handle(m)
        if r is not None:
            resps.append(r)
    if not resps:
        return None
    return resps if batch else resps[0]


# ---------------------------------------------------------------- stdio 传输
def run_stdio():
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            out.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out.flush()
            continue
        resp = process_payload(msg)
        if resp is not None:
            out.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out.flush()


# ---------------------------------------------------------------- HTTP 传输
_SESSIONS = {}          # session_id -> queue.Queue
_SESSIONS_LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ZP-MCP/" + SERVER_VERSION

    def log_message(self, fmt, *args):
        # 静默，避免污染 stdout/stderr（HTTP 模式日志走 stderr 也无妨）
        pass

    # ---- 工具方法
    def _auth_ok(self):
        if not MCP_TOKEN:
            return True
        hdr = self.headers.get("Authorization", "")
        if hdr.startswith("Bearer ") and hdr[7:].strip() == MCP_TOKEN:
            return True
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return (qs.get("token") or [""])[0] == MCP_TOKEN

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Accept, Mcp-Session-Id")
        self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")

    def _send_json(self, code, obj, extra=None):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return b""
        return self.rfile.read(n)

    # ---- 路由
    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html", "/health"):
            self._send_json(200, {
                "ok": True, "server": SERVER_NAME, "version": SERVER_VERSION,
                "transport": "streamable-http + http-sse", "endpoints": {"mcp": "POST /mcp", "sse": "GET /sse", "messages": "POST /messages"},
                "tools": [t["name"] for t in TOOLS],
                "auth": "bearer" if MCP_TOKEN else "none",
            })
            return
        if path == "/sse":
            if not self._auth_ok():
                self._send_json(401, {"ok": False, "error": "unauthorized"})
                return
            self._handle_sse()
            return
        # 兼容部分客户端对 /mcp 的 GET 探活
        if path == "/mcp":
            self._send_json(200, {"ok": True, "server": SERVER_NAME, "version": SERVER_VERSION,
                                  "hint": "POST JSON-RPC to this endpoint (Streamable HTTP)."})
            return
        self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path in ("/mcp", "/messages", "/"):
            if not self._auth_ok():
                self._send_json(401, {"ok": False, "error": "unauthorized"})
                return
            raw = self._read_body()
            try:
                msg = json.loads(raw.decode("utf-8", "replace")) if raw else None
            except Exception:
                self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
                return
            if msg is None:
                self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Empty body"}})
                return
            resp = process_payload(msg)
            # 仅通知（无 id）时按规范回 202 Accepted，无 body
            only_notifications = resp is None
            if path == "/messages":
                # 旧版 SSE 传输：把响应推给对应 session 的 SSE 流
                qs = urllib.parse.parse_qs(parsed.query)
                sid = (qs.get("session_id") or [""])[0]
                with _SESSIONS_LOCK:
                    q = _SESSIONS.get(sid)
                if q is not None and resp is not None:
                    q.put(resp)
                self.send_response(202)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if only_notifications:
                self.send_response(202)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            sid_hdr = self.headers.get("Mcp-Session-Id") or str(uuid.uuid4())
            self._send_json(200, resp, extra={"Mcp-Session-Id": sid_hdr})
            return
        self._send_json(404, {"ok": False, "error": "not found"})

    # ---- 旧版 HTTP+SSE
    def _handle_sse(self):
        sid = uuid.uuid4().hex
        q = queue.Queue()
        with _SESSIONS_LOCK:
            _SESSIONS[sid] = q
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self._cors()
            self.end_headers()
            host = self.headers.get("Host") or ("127.0.0.1:8766")
            base = "http://" + host
            self._sse_write("endpoint", "%s/messages?session_id=%s" % (base, sid))
            while True:
                try:
                    item = q.get(timeout=15)
                    self._sse_write("message", json.dumps(item, ensure_ascii=False))
                except queue.Empty:
                    # 心跳
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except Exception:
            pass
        finally:
            with _SESSIONS_LOCK:
                _SESSIONS.pop(sid, None)

    def _sse_write(self, event, data):
        payload = ("event: %s\n" % event)
        for line in data.splitlines() or [""]:
            payload += "data: %s\n" % line
        payload += "\n"
        self.wfile.write(payload.encode("utf-8"))
        self.wfile.flush()


def run_http(host, port):
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    sys.stderr.write("[MCP] 助跑AI 文本知识库 MCP 服务器 v%s\n" % SERVER_VERSION)
    sys.stderr.write("[MCP] HTTP 监听 http://%s:%s  (POST /mcp, GET /sse, POST /messages)\n" % (host, port))
    sys.stderr.write("[MCP] API_BASE=%s  auth=%s\n" % (API_BASE, "bearer" if MCP_TOKEN else "none"))
    sys.stderr.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    ap = argparse.ArgumentParser(description="助跑AI 文本知识库 MCP 服务器")
    ap.add_argument("--http", action="store_true", help="以 HTTP 模式运行（默认 stdio）")
    ap.add_argument("--host", default=os.environ.get("ZP_MCP_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("ZP_MCP_PORT", "8766")))
    args = ap.parse_args()
    if args.http:
        run_http(args.host, args.port)
    else:
        run_stdio()


if __name__ == "__main__":
    main()

