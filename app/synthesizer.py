#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""研究合成引擎（Synthesizer · v1.19）

用户给「主题/命题」→ 自动完成：
1. 全库多路检索（知识点 + 原文段落），先把「库里真的有的东西」摸出来；
2. 让模型规划「要覆盖的维度」（概念/机制/方法/误区/争议/组合/平台…）；
3. 每个维度从原文里取真实段落（不是只靠模型记忆），交给模型该维度小节；
4. 汇总成一份可直接用的 Markdown 新文档（知识地图/洞察/方法/争议/灵感/行动），
   带 [来源 | 原文片段] 引用，可追溯；
5. 可保存为新文档（独立原件，标 derived 合成，不污染母本），并可挂到知识树。

全部离线兜底：LLM 不可用时改关键词匹配 + 拼段落摘要建一份「文献汇编」。
"""
import os
import re
import json
import time
import threading

import db
import llm

BIGRAM_TAG_FIELDS = ("title", "thesis", "body", "tags")

_SYN_DDL = """
CREATE TABLE IF NOT EXISTS syn_docs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  topic TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  mode TEXT NOT NULL DEFAULT 'auto',
  content TEXT NOT NULL DEFAULT '',
  outline TEXT NOT NULL DEFAULT '[]',
  sources TEXT NOT NULL DEFAULT '[]',
  entry_id INTEGER NOT NULL DEFAULT 0,
  model TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
"""


def ensure(conn):
    conn.execute(_SYN_DDL)
    conn.commit()


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ------------------------------------------------------------------ 检索
_CH_SET = re.compile(r"[\u4e00-\u9fff]")
_EN_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,}|[A-Za-z]{2,}")
_STOP_CH = set("的了和是在有我你他这那一个么怎么如何可以知识内容方法问题关于以及或者如果因为所以但是然后这个那个我们你们他们自己没有就是不是请给把对做让看说怎么怎样想要能够还也就会都但而")
_HAS_FTS = [None]


def _fts_ok(conn):
    if _HAS_FTS[0] is None:
        try:
            conn.execute("SELECT 1 FROM entries_fts LIMIT 1")
            _HAS_FTS[0] = True
        except Exception:
            _HAS_FTS[0] = False
    return _HAS_FTS[0]


def _keywords(topic):
    """把自然语言主题拆成多粒度检索词：英文词 + 连续汉字 2/3 元组 + 意图关键词。"""
    t = re.sub(r"\s+", " ", (topic or "").strip())
    kws = []
    seen = set()

    def add(w):
        w = w.strip()
        if len(w) >= 2 and w not in seen:
            seen.add(w)
            kws.append(w)

    # 英文词（钩子、AI、hook、抖音…）
    for m in _EN_WORD.finditer(t):
        add(m.group(0)[:24])
    # 去掉口语前缀/后缀，得到主干
    core = re.sub(r"^(我想|我要|想)?(做|写|讲|拍|聊)(一个|一份|些|一下|点)?(关于|有关|讲)?", "", t)
    core = re.sub(r"(的知识面|的知识|的干货|怎么|如何|是什么|怎么做|？|\?|！|!|的)$", "", core).strip()
    if core and len(core) <= 24:
        add(core)
    # 连续汉字按 2/3 字滑窗；遇到标点才切段（停用字照样保留，避免整词被切碎后搜不到）
    seg = []
    for ch in t + " ":
        if _CH_SET.match(ch):
            seg.append(ch)
        else:
            for size in (4, 3, 2):
                for i in range(0, max(0, len(seg) - size + 1)):
                    w = "".join(seg[i:i + size])
                    if not any(c in _STOP_CH for c in w[:1]):
                        add(w)
            seg = []
    removed_stop = [w for w in kws if not any(c in _STOP_CH for c in w[:1])]
    return removed_stop[:40]


def _doc_snippet(conn, eid, kws, width=420):
    """从原文里抓一处命中关键词的片段（先全文找，找不到取开头）。"""
    e = conn.execute("SELECT content FROM entries WHERE id=?", (eid,)).fetchone()
    if not e or not (e["content"] or "").strip():
        return ""
    txt = re.sub(r"\s+", " ", e["content"]).strip()
    pos = -1
    for k in kws:
        pos = txt.lower().find(k.lower())
        if pos >= 0:
            break
    if pos < 0:
        return txt[:width]
    start = max(0, pos - width // 3)
    return txt[start:start + width]


def collect_sources(conn, topic, limit=18):
    """多路检索：先宽召回（知识点 LIKE + 原文 LIKE），用 BM25 式打分排序，返回素材。"""
    kws = _keywords(topic)
    if not kws:
        return {"topic": topic, "keywords": [], "sources": []}
    # 1) 宽召回知识点：任一关键词命中
    where_parts, args = [], []
    for k in kws:
        where_parts.append("(title LIKE ? OR thesis LIKE ? OR body LIKE ? OR tags LIKE ? OR evidence LIKE ?)")
        args += ["%" + k + "%"] * 5
    sql = ("SELECT id,entry_id,domain,topic,title,thesis,body,tags,importance FROM kt_points "
           "WHERE status='active' AND (" + " OR ".join(where_parts) + ") LIMIT 3000")
    pts = conn.execute(sql, args).fetchall()
    scored = []
    cause = {}
    for r in pts:
        t = (r["title"] or "").lower()
        th = (r["thesis"] or "").lower()
        bd = (r["body"] or "").lower()
        tg = (r["tags"] or "").lower()
        score = 0
        hits = 0
        for k in kws:
            kl = k.lower()
            if kl in t or kl in th or kl in tg:
                score += 8 if len(k) >= 3 else 5
                hits += 1
            elif kl in bd:
                score += 3 if len(k) >= 3 else 2
                hits += 1
        if not hits:
            continue
        score += hits * 2 + int(r["importance"] or 0)
        scored.append((score, r))
    scored.sort(key=lambda x: -x[0])

    # 2) 宽召回原文（entry 级，LIKE 模糊）
    ewhere, eargs = [], []
    for k in kws[:12]:
        ewhere.append("(e.title LIKE ? OR e.content LIKE ?)")
        eargs += ["%" + k + "%"] * 2
    ers = conn.execute("SELECT e.id,e.title,e.word_count FROM entries e WHERE e.is_derived=0 AND e.status='active' AND ("
                       + " OR ".join(ewhere) + ") LIMIT 300", eargs).fetchall()
    escore = []
    for r in ers:
        t = (r["title"] or "").lower()
        sc = sum(2 for k in kws if k.lower() in t)
        sc += 4 if any(k.lower() in t for k in kws if len(k) >= 4) else 0
        escore.append((sc, r))
    escore.sort(key=lambda x: -x[0])

    out, seen_e, used_text = [], set(), set()
    # 知识点优先，按得分排序
    for score, r in scored:
        if len(out) >= limit:
            break
        eid = int(r["entry_id"] or 0)
        if eid and eid in seen_e:
            pass
        out.append({"kind": "knowledge", "point_id": r["id"], "entry_id": eid or None,
                    "title": (r["title"] or "")[:80], "domain": r["domain"] or "", "topic": r["topic"] or "",
                    "thesis": (r["thesis"] or "")[:300], "body": (r["body"] or "")[:700], "score": score})
        if eid:
            seen_e.add(eid)
    # 原文片段补足
    for sc, r in escore:
        if len(out) >= limit + 6:
            break
        if r["id"] in seen_e:
            continue
        seg = _doc_snippet(conn, r["id"], kws, 500)
        if seg and seg[:60] not in used_text:
            used_text.add(seg[:60])
            out.append({"kind": "passage", "entry_id": r["id"], "title": (r["title"] or "")[:80],
                        "excerpt": seg, "word_count": r["word_count"] or 0, "score": sc})
            seen_e.add(r["id"])
    return {"topic": topic, "keywords": kws, "sources": out}


# ------------------------------------------------------------------ LLM 调用
def _chat(cfg, messages, max_tokens=4000, temperature=0.6):
    return llm.chat(cfg, messages, max_tokens=max_tokens, temperature=temperature)


def _json_out(text):
    """容错解析模型返回的 JSON：对象 / 数组 / 代码块包裹都能取出来。"""
    if not text:
        return None
    s = text.strip()
    if "```" in s:  # 去掉 ```json ... ``` 代码围栏
        try:
            s = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", s.strip()).strip()
        except Exception:
            pass
    try:
        return llm._extract_json(s)
    except Exception:
        pass
    # llm._extract_json 只认 {...}，数组要单独处理
    a, b = s.find("["), s.rfind("]")
    o, p = s.find("{"), s.rfind("}")
    cand = None
    if a >= 0 and b > a and (o < 0 or a < o):
        cand = s[a:b + 1]
    elif o >= 0 and p > o:
        cand = s[o:p + 1]
    if cand:
        for fix in (cand, cand.replace("，", ",").replace("：", ":").replace("“", '"').replace("”", '"')):
            try:
                return json.loads(fix)
            except Exception:
                continue
    return None


def _norm_outline(data, topic):
    """把模型画的维度整理成 [{name, desc}]。"""
    items = []
    raw = data
    if isinstance(data, dict):
        raw = data.get("outline") or data.get("dimensions") or data.get("sections") or []
    if not isinstance(raw, list):
        return []
    for x in raw[:8]:
        if isinstance(x, str):
            name, desc = x.strip(), ""
        elif isinstance(x, dict):
            name = str(x.get("name") or x.get("title") or x.get("dimension") or "").strip()
            desc = str(x.get("desc") or x.get("description") or "").strip()
        else:
            continue
        name = re.sub(r"\s+", " ", name)[:20]
        if not name:
            continue
        items.append({"name": name, "desc": desc[:120]})
    return items


def plan_outline(cfg, topic, mode, found):
    """让模型给这个主题设计要覆盖的维度（先看库里已经有什么，避免凭空）。"""
    sample = "\n".join(
        "- %s" % (s.get("title", "") if s["kind"] == "knowledge" else s.get("title", ""))
        for s in found.get("sources", [])[:14])
    mode_hint = {
        "auto": "检索汇编：把库里相关内容按主题整理成一份知识面梳理。",
        "knowledge": "知识地图：概念/机制/方法/常见误区/底层逻辑，像一份知识面讲义。",
        "insight": "观点洞察：提炼少而干脆的判断、反常识结论与金句。",
        "method": "操作手册：可执行步骤、时间/参数/流程/避坑，读完能直接用。",
        "debate": "正反观点：一手材料里的主张、常见争论、边界与适用条件。",
        "inspire": "创意诱饵：可组合的素材对、可更深的追问、跨领域类比与灵感钩子。",
        "action": "行动计划：把知识变成可执行事项。",
    }.get(mode, "检索汇编")
    prompt = (
        "用户想在本地知识库中围绕主题「%s」产出对应资料，模式：%s。\n"
        "下面是从用户知识库里检索到的素材标题（可能不全，也可能含噪声）：\n%s\n\n"
        "请设计 4~7 个**覆盖这个主题的维度**，让全文既不遗漏重要方面，也不啰嗦。"
        "每个维度给 name（中文≤14字，如：核心概念/机制拆解/可执行方法/常见误区/争议与边界/"
        "跨领域类比）与 desc（这个维度要讲清楚什么，≤40字）。"
        "只输出 JSON 数组，不要解释："
        '[{"name":"","desc":""}]'
        % (topic, mode_hint, sample[:1200])
    )
    out = _chat(cfg, [{"role": "system", "content": "你是知识库研究编辑，只输出合法 JSON 数组。"},
                      {"role": "user", "content": prompt}], max_tokens=700, temperature=0.4)
    return _norm_outline(_json_out(out), topic)


def _fallback_outline(topic):
    return [
        {"name": "核心概念", "desc": "主题涉及的关键概念与边界"},
        {"name": "在讲什么", "desc": "库里相关材料的共同主张"},
        {"name": "机制与方法", "desc": "材料里给出的原理和可执行方法"},
        {"name": "误区与边界", "desc": "容易混淆、被误用的地方"},
        {"name": "发散延伸", "desc": "还能继续追问、跨界联想的方向"},
    ]


def _source_block(topic, found, outline, cfg):
    """把素材按维度分组（简单按关键词命中，LLM 时不分，让模型自己挑）。"""
    lines = []
    for i, s in enumerate(found.get("sources", [])[:24], 1):
        if s["kind"] == "knowledge":
            lines.append("[%d][知识点#%s|%s·%s] %s | %s | %s" % (
                i, s["point_id"], s.get("domain", ""), s.get("topic", ""),
                s.get("title", ""), s.get("thesis", ""), s.get("body", "")))
        else:
            lines.append("[%d][原文:%s] %s | %s" % (i, (s.get("title") or "")[:20],
                                                s.get("excerpt", "")[:600], ""))
    return "\n".join(lines)[:9000]


def _section_prompt(topic, mode, outline, sources_block):
    dims = "；".join("%s（%s）" % (d["name"], d["desc"]) for d in outline)
    mode_hint = {
        "auto": "检索汇编：尽量全面但只讲库里真有的，不编。",
        "knowledge": "知识地图：把概念、机制、误区讲透，像一份给同行看的讲义。",
        "insight": "观点洞察：少而犀利，给反常识判断与金句。",
        "method": "操作手册：步骤化、可执行。",
        "debate": "正反观点：呈现分歧与各自适用条件。",
        "inspire": "创意诱饵：多给可组合素材对、跨领域类比、追问。",
        "action": "行动计划：给出近期就能做的事。",
    }.get(mode, "检索汇编")
    return (
        "你要基于**用户本地知识库里的真实素材**，为主题「%s」写中文 Markdown。"
        "这一次只写「%s」这一节（其余维度由别的步骤负责，不要重写整篇文档）。\n"
        "本节要讲清楚：%s\n"
        "模式：%s\n\n"
        "硬性要求：\n"
        "1) 只能使用下面【素材】里的内容进行综合、重组、对照、延伸；素材里没有的，不要当成事实写出来。"
        "可以合理推导，但要明确标为推导/提问。\n"
        "2) 每个关键结论后加来源标注，格式：[来源 N | 原文片段]，N 是素材编号，"
        "原文片段用素材里的原话（≤18字）。\n"
        "3) 以本节标题开头（例如「## 核心概念」），不写整篇文档的副标题/总览/其他章节；"
        "先给 1~2 句观点，再分点展开，落在可复用的判断或动作上。\n"
        "4) 文字干净有力、去口水话；不要写「好的，我来」这种客套。\n\n"
        "【素材】\n%s\n\n现在直接输出本节 Markdown（不要代码块包裹）。"
        % (topic, dims, outline[0].get("desc", "") if outline else "", mode_hint, sources_block)
    )


def _stitch_sections(topic, mode, sections):
    parts = ["## %s" % topic]
    for s in sections:
        parts.append("### %s" % s["name"])
        parts.append(s["markdown"].strip())
    return "\n\n".join(parts).strip()


# ------------------------------------------------------------------ 主流程
_STATUS = {"running": False, "topic": "", "stage": "", "done": 0, "total": 0,
           "started_at": "", "error": "", "mode": ""}
_lock = threading.Lock()


def status():
    return dict(_STATUS)


def _set(**kw):
    with _lock:
        _STATUS.update(kw)


def synthesize(conn, topic, mode="auto", depth="standard", save=True, max_sources=18, progress=None):
    """主题 → 新文档。progress(dict) 可选回调。返回 {ok,title,content,mode,outline,sources,entry_id?,syn_id?}。"""
    ensure(conn)
    topic = re.sub(r"\s+", " ", (topic or "").strip())[:80]
    if not topic:
        return {"ok": False, "error": "主题为空"}
    t0 = time.time()
    cfg = db.get_settings(conn)
    ai_ok = llm.is_configured(cfg)
    if progress:
        progress({"stage": "检索", "done": 0, "total": 1})

    found = collect_sources(conn, topic, limit=max_sources)
    src = found.get("sources", [])
    src_meta = [{"kind": s["kind"], "point_id": s.get("point_id"), "entry_id": s.get("entry_id"),
                 "title": s.get("title", ""), "domain": s.get("domain", ""),
                 "topic": s.get("topic", ""), "score": s.get("score", 0)} for s in src]

    def _fallback_doc():
        lines = ["## %s" % topic, "",
                 "> 知识库检索汇编（离线模式；模型不可用时自动生成，内容均为原文片段摘录，供你二次加工）", ""]
        if not src:
            lines.append("知识库里没有检索到与「%s」直接相关的内容。" % topic)
            lines.append("")
            lines.append("**可尝试**：换成更具体的词；或先用「添加知识」把它拆进知识树。")
            return "\n".join(lines)
        lines.append("共检索到 %d 条素材：" % len(src))
        lines.append("")
        for i, s in enumerate(src[:24], 1):
            if s["kind"] == "knowledge":
                lines.append("- **%s**（%s·%s）" % (s.get("title", ""), s.get("domain", ""), s.get("topic", "")))
                if s.get("thesis"):
                    lines.append("  - %s" % s["thesis"])
            else:
                lines.append("- **原文摘录**：%s" % s.get("excerpt", "")[:220])
        lines.append("")
        lines.append("### 可继续发散")
        for q in ("这些素材的共同前提是什么？谁不同意？", "把任意两条主张拼在一起会得到什么新判断？",
                  "哪一条能改写成一条钩子/一个选题？"):
            lines.append("- " + q)
        return "\n".join(lines)

    if not src or not ai_ok:
        content = _fallback_doc()
        outline = _fallback_outline(topic)
        return _finish(conn, topic, mode, content, outline, src_meta, save, ai_ok, t0)

    # 1) 规划维度
    if progress:
        progress({"stage": "规划维度"})
    outline = plan_outline(cfg, topic, mode, found)
    if not outline or len(outline) < 3:
        outline = _fallback_outline(topic)
    # 2) 逐维度生成（带真实素材）；失败重试一次，再失败明确标注「未生成」
    blocks = _source_block(topic, found, outline, cfg)
    sections = []
    total = len(outline)
    for i, d in enumerate(outline, 1):
        if progress:
            progress({"stage": "生成：" + d["name"], "done": i - 1, "total": total})
        sub_prompt = _section_prompt(topic, mode, [d], blocks)
        md = ""
        for attempt in range(2):
            md = _chat(cfg, [{"role": "system", "content": "你是知识库研究编辑，只输出 Markdown 正文。"},
                             {"role": "user", "content": sub_prompt}], max_tokens=1800, temperature=0.65)
            if md:
                break
        if not md:
            md = "（本节模型未生成，以下列出本节已命中的相关素材）\n" + ("\n".join(
                "- **%s**（%s·%s）：%s" % (s.get("title", ""), s.get("domain", ""), s.get("topic", ""), s.get("thesis", ""))
                for s in src[:6] if s["kind"] == "knowledge") or "素材中有相关原文段落。")
        sections.append({"name": d["name"], "desc": d["desc"], "markdown": md.strip()})
    # 3) 总览
    if progress:
        progress({"stage": "汇总总览", "done": total - 1, "total": total})
    heads = "、".join(d["name"] for d in outline)
    title = topic
    overview_prompt = (
        "围绕主题「%s」，下面各维度的正文已经写好。请写一段 120~180 字的中文「知识地图·总览」，"
        "把各节串起来：这些方面合起来想说明什么，彼此怎么呼应；再给一句给读者的读法建议。"
        "不要重复章节标题，不要编素材外事实，直接输出 Markdown 段落（可含3~5个要点）。\n\n各节摘要：\n%s"
        % (topic, "；".join("%s：%s" % (s["name"], (s["markdown"] or "")[:120]) for s in sections)))
    overview = _chat(cfg, [{"role": "system", "content": "你是知识库研究编辑，只输出 Markdown。"},
                           {"role": "user", "content": overview_prompt}], max_tokens=700, temperature=0.55)
    parts = ["## %s" % topic, "", "> 研究合成 · 从你的知识库 %d 条素材中提取重组 · 涵盖：%s" % (len(src), heads), ""]
    if overview:
        parts += ["### 知识地图 · 总览", "", overview.strip(), ""]
    for s in sections:
        parts += ["### %s" % s["name"], "", s["markdown"].strip(), ""]
    # 4) 发散
    if progress:
        progress({"stage": "发散问题", "done": total - 1, "total": total})
    ask = _chat(cfg, [{"role": "system", "content": "你是知识库研究编辑，只输出 JSON 数组。"},
                      {"role": "user", "content": (
                          "基于主题「%s」与下列素材，给 5 个能继续发散/组合/反常识追问的问题"
                          "（每个≤26字，直指可写文章或拍视频的切入点）。只输出 JSON 数组。\n%s"
                          % (topic, blocks[:2200]))}], max_tokens=420, temperature=0.85)
    qs = []
    for x in (_json_out(ask) or []):
        s = str(x).strip()
        if s and s not in qs:
            qs.append(s[:60])
    if not qs:
        qs = ["这些素材的共同前提是什么？谁不同意？", "哪两条拼在一起能得出一个新判断？",
              "这条知识能改写成一个选题/一条钩子吗？"]
    parts += ["### 可继续发散", ""] + ["- " + q for q in qs[:6]]
    # 5) 来源清单
    parts += ["", "### 来源文件（%d 篇）" % len({s['entry_id'] for s in src if s.get('entry_id')}), ""]
    seen = set()
    for s in src:
        eid = s.get("entry_id")
        if eid and eid not in seen:
            seen.add(eid)
            parts.append("- 《%s》" % (s.get("title") or ("条目 %s" % eid)))
        elif s["kind"] == "knowledge" and not eid:
            parts.append("- %s" % (s.get("title") or ""))
    # 6) 质量控制：来源编号合法性校验 + 模型自检
    if progress:
        progress({"stage": "质量自检", "done": total - 1, "total": total})
    content = "\n".join(parts).strip() + "\n"
    content, qc = _quality_check(cfg, content, parts, src)
    qc["elapsed"] = round(time.time() - t0, 1)
    return _finish(conn, topic, mode, content, outline, src_meta, save, ai_ok, t0, qs, qc)


def _quality_check(cfg, content, parts, src):
    """自检并返回 (final_content, qc_report)。报告字段：来源标注数、越界来源编号、遗漏维度。"""
    n_src = len(src)
    bad_refs = set()
    def _ref(m):
        i = int(m.group(1))
        if i < 1 or i > n_src:
            bad_refs.add(i)
            return "【来源编号无效】"
        return m.group(0)
    content = re.sub(r"\[来源\s*(\d+)", _ref, content)
    refs = len(re.findall(r"\[来源\s*(\d+)", content))
    qc = {"source_count": n_src, "citation_count": refs, "invalid_refs": sorted(bad_refs),
          "missing_sections": [], "review": ""}
    # 自检：头部已写好的总览要覆盖各节；缺节用 parts 重建
    if "### 知识地图 · 总览" not in content:
        qc["missing_sections"].append("总览")
    review_prompt = (
        "下面是一篇基于用户本地知识库真实素材合成的研究文档。请做一次严格自检：\n"
        "1) 有没有把某节写成了纯素材堆砌、没有观点递进；\n"
        "2) 有没有未经素材支撑的编造（如虚构数字、人物）；\n"
        "3) 「可继续发散」的问题是否真的值得展开。\n"
        "如果存在明显问题，请给出不超过 3 条、可执行的修改意见（每条≤30字）；"
        "如果整体可用，只回答「可用」。\n\n%s" % content[:4000])
    try:
        verdict = _chat(cfg, [{"role": "system", "content": "你是知识库研究编辑，只输出简短中文判断。"},
                              {"role": "user", "content": review_prompt}], max_tokens=200, temperature=0.2)
    except Exception:
        verdict = ""
    qc["review"] = (verdict or "").strip()
    return content, qc


def _finish(conn, topic, mode, content, outline, src_meta, save, ai_ok, t0, questions=None, qc=None):
    ensure(conn)
    used_mode = "ai" if ai_ok else "offline"
    ts = now()
    syn_id = 0
    try:
        cur = conn.execute(
            "INSERT INTO syn_docs(topic,title,mode,content,outline,sources,model,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (topic, topic, used_mode, content, json.dumps(outline, ensure_ascii=False),
             json.dumps(src_meta, ensure_ascii=False),
             (db.get_settings(conn).get("llm", {}) or {}).get("model", ""), ts))
        syn_id = cur.lastrowid
        conn.commit()
    except Exception:
        pass
    entry_id = 0
    if save:
        try:
            title = "研究合成：" + topic[:40]
            entry_id = db.create_entry(
                conn, title=title, content=content, raw_content=content,
                summary=(content.replace("\n", " ")[:160]),
                source_type="synthesize", is_derived=1,
                origin="研究合成：" + topic, tags=["研究合成", topic[:20]])
            # 关联来源原件
            seen = set()
            for s in src_meta:
                eid = s.get("entry_id")
                if eid and eid not in seen:
                    seen.add(eid)
                    try:
                        db.add_relation(conn, eid, entry_id, "synthesize", {"topic": topic})
                    except Exception:
                        pass
            try:
                textlib_save_mindmap(conn, entry_id, content, title)
            except Exception:
                pass
            # 回写 entry_id，让前端可直接打开新文档
            if syn_id:
                try:
                    conn.execute("UPDATE syn_docs SET entry_id=? WHERE id=?", (entry_id, syn_id))
                    conn.commit()
                except Exception:
                    pass
        except Exception as ex:  # noqa: BLE001
            print("[synthesize] 保存失败:", ex)
    return {"ok": True, "title": topic, "content": content, "outline": outline,
            "sources": src_meta, "mode": used_mode, "syn_id": syn_id,
            "entry_id": entry_id or None, "elapsed": round(time.time() - t0, 1),
            "questions": questions or [], "qc": qc or {}}


def textlib_save_mindmap(conn, eid, content, title):
    import textlib
    db.save_structure(conn, eid, "entry", "mindmap", textlib.build_mindmap(content, title))


def save_as_entry(conn, syn_id, category_id=None):
    """把一份历史合成（未保存为独立文档）另存为独立原件。"""
    ensure(conn)
    r = conn.execute("SELECT * FROM syn_docs WHERE id=?", (syn_id,)).fetchone()
    if not r:
        return {"ok": False, "error": "合成不存在"}
    content = r["content"]
    title = "研究合成：" + (r["title"] or r["topic"] or "")[:40]
    eid = db.create_entry(conn, title=title, content=content, raw_content=content,
                          summary=content.replace("\n", " ")[:160], source_type="synthesize",
                          is_derived=1, origin="研究合成：" + (r["topic"] or ""),
                          category_id=category_id, tags=["研究合成", (r["topic"] or "")[:20]])
    try:
        textlib_save_mindmap(conn, eid, content, title)
    except Exception:
        pass
    conn.execute("UPDATE syn_docs SET entry_id=? WHERE id=?", (eid, syn_id))
    conn.commit()
    return {"ok": True, "entry_id": eid}


def list_history(conn, limit=40):
    ensure(conn)
    rows = conn.execute(
        "SELECT id,topic,title,mode,entry_id,created_at,length(content) AS clen FROM syn_docs "
        "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [{"id": r["id"], "topic": r["topic"], "title": r["title"], "mode": r["mode"],
             "entry_id": r["entry_id"], "created_at": r["created_at"], "clen": r["clen"]} for r in rows]


def get_syn(conn, syn_id):
    ensure(conn)
    r = conn.execute("SELECT * FROM syn_docs WHERE id=?", (syn_id,)).fetchone()
    if not r:
        return None
    return {"id": r["id"], "topic": r["topic"], "title": r["title"], "mode": r["mode"],
            "content": r["content"], "entry_id": r["entry_id"], "created_at": r["created_at"],
            "outline": _loads(r["outline"]), "sources": _loads(r["sources"])}


def _loads(s):
    try:
        return json.loads(s or "[]")
    except Exception:
        return []


# ------------------------------------------------------------------ 选题建议（库能覆盖什么）
def topic_suggestions(conn, theme="", limit=8):
    """给「关于 XX 的知识面」的选题灵感：从库里领域·主题计数 + 最近研究过的主题里冒出来。"""
    ensure(conn)
    # 从知识点 title/thesis 里抓出高频主题词做候选
    rows = conn.execute(
        "SELECT domain,topic,COUNT(*) n FROM kt_points WHERE status='active' "
        "GROUP BY domain,topic HAVING n>=4 ORDER BY n DESC LIMIT 60").fetchall()
    out = []
    theme_l = (theme or "").strip().lower()
    for r in rows:
        name = "%s·%s" % (r["domain"], r["topic"])
        if theme_l and theme_l not in name.lower():
            continue
        out.append({"label": name, "topic": r["topic"], "domain": r["domain"], "count": r["n"]})
    if not out:
        # 用领域名做候选
        for r in conn.execute("SELECT domain,COUNT(*) n FROM kt_points WHERE status='active' "
                              "GROUP BY domain ORDER BY n DESC LIMIT 12").fetchall():
            out.append({"label": r["domain"], "topic": r["domain"], "domain": r["domain"], "count": r["n"]})
    return out[:limit]
