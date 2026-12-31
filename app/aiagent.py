#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库智能体 KnoAgent（v1.14）

把「常驻顶部对话窗口 / MCP / HTTP API」统一收编到一个能力层：
- 用一次 LLM 工具调用循环（JSON 协议，无需函数调用能力）在本地知识库里检索、浏览、写入；
- 检索：知识点 + 原文双搜；浏览：领域/主题/知识脉络/文章范围；写入：把用户的想法作为原子知识点挂到知识树；
- 永远基于真实数据回答，检索不到就直说，不编造。

纯标准库。LLM 未配置时返回明确提示。
"""
import json
import re

import synthesizer
import db
import llm
import knowtree

SYSTEM = """你是「助跑AI 文本知识库」的常驻知识库智能体（KnoAgent）。你能调用工具在本地知识库里检索、浏览、写入知识。

你的使命有两件：
1. 把知识库里的知识调出来：回答问题、提炼要点、做组合与发散，并用真实数据支撑。
2. 把用户想到的新知识/新观点，作为一条「原子知识点」挂到知识树最合适的 领域(domain) / 主题(topic) 节点上——让知识无壁垒地打通、可被以后调用。

工作原则：
- 回答必须基于检索到的真实内容；引用时在句末用【知识点12】标注（12 是知识点 id），也可引用原文【文章34】。检索不到就明确说"知识库里暂未收录"，绝不编造。
- 当用户表达"记下来 / 存进去 / 挂到知识树 / 补充一条 / 我有个想法"等意图，或给出一个明确的新观点时：先 list_tree 看看已有领域与主题，优先复用（避免把同类知识拆成碎片），再调用 add_knowledge 写入。
- add_knowledge 的一条知识点包含：title(结论式短标题≤40字)、thesis(一句话主张≤40字)、body(80~160字穿透解析：讲什么/为什么成立/怎么用/边界)、domain、topic、tags、importance(1~5)。
- 若用户只想"问"，不要擅自写入；写入前若信息不足，先在回答里确认或直接写入合理版本并告知已挂载。
- 语气简洁、有判断力，中文回答；不要输出内部工具过程，只给用户看结论。

【输出格式】每次只输出一个 JSON 对象，不带任何多余文字（严禁输出 <tool_call>、<function=...> 等 XML 标签，必须是纯 JSON）：
- 调用工具：{"tool":"工具名","args":{...}}
- 结束并回答：{"final":"给用户的最终回答（可用简单 Markdown 与【知识点id】引用）"}
写入知识后，必须再输出一次 {"final":"已把「标题」挂到 领域·主题，id=...，…"} 告知用户。

可用工具：
- list_tree {} → 领域/主题概览（含已有领域与主题，写入前先看）
- search {"query":"关键词","limit":8} → 在知识点与原文中检索
- topic {"domain":"","topic":""} → 某主题下全部知识点 + 来源文章
- point {"id":123} → 单个知识点详情（含知识脉络与文章范围）
- add_knowledge {"title":"","thesis":"","body":"","domain":"","topic":"","tags":[],"importance":3,"force":false} → 写入一条知识点并返回新 id；若库中已有重复会返回 duplicate=true 并阻止重复上树，此时务必告知用户"已有相近知识点"，除非用户明确要求仍要新增（则 force=true）
- synth_topic {"domain":"","topic":""} → 把一个主题下的所有知识点融合成「知识脉络」+ 4~6 个发散问题并写入缓存；用户说"把这些知识串起来/给我这个主题的脉络/怎么发散"时用（已有缓存会覆盖重算）
- synth_batch {"min_points":3,"limit":0,"refresh":false} → 批量给全库所有主题补知识脉络（后台任务）；用户说"把全库脉络都生成一下"时用
- find_duplicates {"threshold":0.85} → 扫描全库，返回重复/近似重复的知识点簇（含每簇建议保留 id）；用户问"有没有重复"时用
- delete_knowledge {"ids":[123,124]} 或 {"keep":123,"remove":[124,125]} → 删除重复知识点 / 合并到保留项；删除前先向用户确认要删哪些
- split_text {"text":"很长的混杂文本","title":"可选"} → 一键拆解：把用户粘贴的、含多个互不相关话题的长文本，按语义自动切成多个知识流并分别归入不同领域/主题写入知识树。用户粘贴大段混杂文本并说"拆解/拆分/分门别类"时用
- read_entry {"entry_id":123} → 读某篇原文的标题、摘要与开头片段
- synthesize {"topic":"关于XX的知识面","mode":"auto|knowledge|insight|method|debate|inspire|action","save":true} → 研究合成：对用户给定的主题，从全库多路检索真实素材→规划覆盖维度→逐节生成→交叉汇总，产出一份带来源引用的可直接使用的 Markdown 新文档（可保存为独立文档）。用户说"我想做一个关于XX的知识面/给我一份XX的全景/把这些内容整理成新文档"时用
- ingest_url {"text":"https://x.com/用户/status/123 或任意网页/视频链接","images":true,"video":false,"auto_kt":true} → 把用户粘贴的网址直接采集入库：X 帖子会带作者、正文、引用、互动数据并把图片/视频封面下载到本地；通用网页用 MarkItDown 转成 Markdown（保留标题层级、列表、表格）；视频页登记标题/简介/封面。可一次粘多条，同作者的连续 X 链接会自动合并成一条话题线。用户说"把这个链接存进去/整理这个帖子/收藏这条推文"时用
- hybrid_search {"query":"自然语言问题","limit":8,"mode":"auto|hybrid|lex|vec"} → 混合检索（BM25 + 向量 + 重排，覆盖整个 Markdown 镜像库，含原文全文），适合"库里有没有讲过XX""找一下提到YY的段落"；需要精确关键词时用 search，需要语义找法时用 hybrid_search
- read_media {"entry_id":123} → 看某篇原文附带的图片/视频清单（本地路径与来源地址），用户问"这篇里的图是什么"时用
- cap_list {"group":"qmd"} → 列出「能力中心」的全部能力（45 个，分 md / qmd / defuddle / knap / canvas / base / note / vault 八组），每个能力带参数 schema。要调某个库的某个功能，先看这里
- cap_run {"cap":"能力名","args":{...}} → 执行能力中心里的任意能力，这是穿透三套外部库（MarkItDown / QMD / Obsidian Skills）的统一入口。常用：qmd_query（混合检索，最准）、qmd_search（关键词）、qmd_vsearch（按意思找）、qmd_get（读一篇索引文件全文）、qmd_status / qmd_update / qmd_embed（索引与向量维护）、md_convert（任意文档或网页转 Markdown）、defuddle_parse（网页正文抽取，比通用抓取干净）、knap_render（模板渲染成 Markdown）、canvas_from_points（把某个领域/主题的知识点生成思维导图画布）、base_from_topics（生成 Obsidian 表格数据视图）、note_write（写一篇带属性的 Obsidian 笔记）、vault_sync / vault_status（重建与查看知识镜像）、qmd_raw / defuddle_raw / knap_raw（原样透传底层命令）
"""

_MAX_OBS = 7000

# 兼容模型偶尔输出的 XML 式工具调用（<tool_call><function=search><args>{...}</args>）
_TOOL_NAME_RE = re.compile(r"<function\s*=\s*\"?([A-Za-z_]\w*)\"?\s*>")
_ARGS_RE = re.compile(r"<args>\s*(\{.*?\})\s*</args>", re.S)
_PARAM_RE = re.compile(r"<parameter\s+name=\"([^\"]+)\"\s*>(.*?)</parameter>", re.S)


def _parse_action(out):
    """把模型的输出解析成一个动作 {'tool','args'} 或 None。"""
    if not out:
        return None
    data = llm._extract_json(out)
    if isinstance(data, dict) and data.get("tool"):
        a = data.get("args")
        return {"tool": str(data["tool"]), "args": a if isinstance(a, dict) else {}}
    # XML 兜底
    m = _TOOL_NAME_RE.search(out)
    if m:
        name = m.group(1)
        args = {}
        am = _ARGS_RE.search(out)
        if am:
            try:
                args = json.loads(am.group(1))
            except Exception:
                aj = llm._extract_json(am.group(1))
                args = aj if isinstance(aj, dict) else {}
        else:
            for pm in _PARAM_RE.finditer(out):
                k, v = pm.group(1), pm.group(2).strip()
                try:
                    v = json.loads(v)
                except Exception:
                    pass
                args[k] = v
        return {"tool": name, "args": args}
    return None


def _clean_text(out):
    """去掉工具调用残留，得到可展示的纯文本。"""
    t = re.sub(r"<tool_call>.*?</tool_call>", "", out or "", flags=re.S)
    t = re.sub(r"<final>\s*(.*?)\s*</final>", r"\1", t, flags=re.S)
    t = re.sub(r"<[^>]+>", "", t)
    return t.strip()


def _run_tool(conn, name, args):
    """执行一次工具调用，返回可 JSON 化的结果。"""
    args = args if isinstance(args, dict) else {}
    if name == "list_tree":
        data = knowtree.tree(conn)
        # 精简：仅给领域与其主题名，避免过长
        slim = []
        for d in data.get("domains", []):
            slim.append({"domain": d["domain"], "topics": [t["topic"] for t in d.get("topics", [])],
                         "point_count": d.get("point_count", 0)})
        return {"domains": slim, "stats": data.get("stats", {})}
    if name == "search":
        return knowtree.search(conn, str(args.get("query") or ""), int(args.get("limit") or 8))
    if name == "topic":
        return knowtree.topic_detail(conn, str(args.get("domain") or ""), str(args.get("topic") or ""))
    if name == "point":
        try:
            pid = int(args.get("id"))
        except Exception:
            return {"error": "id 无效"}
        return knowtree.point_detail(conn, pid) or {"error": "知识点不存在"}
    if name == "add_knowledge":
        return knowtree.add_manual_point(
            conn,
            title=str(args.get("title") or ""),
            thesis=str(args.get("thesis") or ""),
            body=str(args.get("body") or ""),
            domain=str(args.get("domain") or "未分类"),
            topic=str(args.get("topic") or "综合"),
            tags=args.get("tags") or [],
            questions=args.get("questions") or [],
            importance=args.get("importance") or 3,
            force=bool(args.get("force") or False),
        )
    if name == "synth_topic":
        dom = str(args.get("domain") or "").strip()
        tp = str(args.get("topic") or "").strip()
        if not dom or not tp:
            return {"error": "domain 与 topic 都要给（可先调 list_tree 看有哪些）"}
        return knowtree.synth_topic(conn, dom, tp) or {"error": "该主题没有知识点"}
    if name == "synth_batch":
        return knowtree.synth_batch_start(min_points=int(args.get("min_points") or 3),
                                          limit=(int(args["limit"]) if args.get("limit") else None),
                                          refresh=bool(args.get("refresh", False)))
    if name == "find_duplicates":
        return knowtree.find_duplicates(conn, threshold=args.get("threshold") or 0.85)
    if name == "delete_knowledge":
        keep = args.get("keep")
        remove = args.get("remove") or []
        if keep is not None and remove:
            return knowtree.merge_points(conn, keep, remove)
        ids = args.get("ids") or []
        if isinstance(ids, (int, str)):
            ids = [ids]
        return knowtree.delete_points(conn, ids)
    if name == "split_text":
        return knowtree.decompose_text(conn, str(args.get("text") or ""),
                                       title=str(args.get("title") or ""),
                                       use_ai=bool(args.get("use_ai", True)))
    if name == "read_entry":
        try:
            eid = int(args.get("entry_id"))
        except Exception:
            return {"error": "entry_id 无效"}
        e = db.get_entry(conn, eid)
        if not e:
            return {"error": "文章不存在"}
        return {"entry_id": eid, "title": e.get("title"), "summary": e.get("summary") or "",
                "category": e.get("category_name") or "", "word_count": e.get("word_count"),
                "excerpt": (e.get("content") or "")[:1200]}
    if name == "synthesize":
        topic = str(args.get("topic") or args.get("theme") or "").strip()
        if not topic:
            return {"error": "topic 不能为空"}
        return synthesizer.synthesize(conn, topic, mode=str(args.get("mode") or "auto"),
                                      save=bool(args.get("save", True)),
                                      max_sources=int(args.get("max_sources") or 18))
    if name == "ingest_url":
        text = str(args.get("text") or args.get("url") or "").strip()
        if not text:
            return {"error": "没有网址"}
        import ingest_url as _iu
        res = _iu.ingest(conn, text, want_images=bool(args.get("images", True)),
                         download_video=bool(args.get("video", False)),
                         per_url=bool(args.get("per_url", False)))
        # 入库后自动穿透整理，让新知识立刻挂上树
        if args.get("auto_kt", True):
            for r in res.get("results") or []:
                eid = r.get("entry_id")
                if eid and not r.get("duplicate"):
                    try:
                        knowtree.build_start(ids=[eid], limit=1, only_missing=True, use_ai=True)
                    except Exception:
                        pass
        # 入库即发布：后台同步镜像 + 刷新索引，保证混合检索立刻覆盖新内容
        if any(r.get("entry_id") for r in res.get("results") or []):
            try:
                import integrations as _ig
                _ig.publish_async()
            except Exception:
                pass
        return res
    if name == "hybrid_search":
        import integrations as _ig
        return _ig.qmd_search(str(args.get("query") or ""), limit=int(args.get("limit") or 8),
                              mode=str(args.get("mode") or "auto"))
    if name == "cap_list":
        import abilities as _ab
        grp = str(args.get("group") or "").strip()
        return {"caps": _ab.caps(grp or None), "groups": _ab.groups(),
                "readiness": _ab.readiness(), "count": len(_ab.caps(grp or None))}
    if name == "cap_run":
        import abilities as _ab
        return _ab.run(str(args.get("cap") or ""), args.get("args") or {}, conn=conn)
    if name == "read_media":
        try:
            eid = int(args.get("entry_id"))
        except Exception:
            return {"error": "entry_id 无效"}
        rows = db.list_entry_media(conn, eid)
        return {"entry_id": eid, "media": rows}
    return {"error": "未知工具：%s" % name}


def _brief(obs):
    """给前端/日志的简短工具回执。"""
    if not isinstance(obs, dict):
        return {}
    if "id" in obs and "domain" in obs:
        return {"id": obs.get("id"), "domain": obs.get("domain"), "topic": obs.get("topic")}
    if "points" in obs and "entries" in obs:
        return {"points": len(obs.get("points") or []), "entries": len(obs.get("entries") or [])}
    if "domains" in obs:
        return {"domains": len(obs.get("domains") or []), "stats": obs.get("stats")}
    if "topic" in obs and "points" in obs:
        return {"topic": obs.get("topic"), "points": len(obs.get("points") or []),
                "sources": len(obs.get("sources") or [])}
    if "error" in obs:
        return {"error": obs.get("error")}
    return {}


def chat(conn, message, history=None, max_rounds=6):
    """常驻对话：跑 LLM 工具循环，返回 {ok, answer, actions, rounds, model}。"""
    message = (message or "").strip()
    if not message:
        return {"ok": False, "error": "消息为空"}
    cfg = db.get_settings(conn)
    if not llm.is_configured(cfg):
        return {"ok": False, "error": "AI 未配置（请在 设置 里填写模型接口与密钥）"}

    msgs = [{"role": "system", "content": SYSTEM}]
    for h in (history or [])[-8:]:
        if not isinstance(h, dict):
            continue
        role = h.get("role")
        content = h.get("content")
        if role in ("user", "assistant") and content:
            msgs.append({"role": role, "content": str(content)[:3000]})
    msgs.append({"role": "user", "content": message})

    actions = []
    for i in range(max(1, int(max_rounds))):
        out = llm.chat(cfg, msgs, max_tokens=2000, temperature=0.35)
        if not out:
            return {"ok": True, "answer": "（模型暂时没有返回内容，请稍后重试或换一种问法）",
                    "actions": actions, "rounds": i + 1}
        data = llm._extract_json(out)
        if isinstance(data, dict) and (data.get("final") is not None) and not data.get("tool"):
            return {"ok": True, "answer": str(data.get("final") or "").strip(),
                    "actions": actions, "rounds": i + 1,
                    "model": cfg.get("llm", {}).get("model", "")}
        act = None
        if isinstance(data, dict) and data.get("tool"):
            a = data.get("args")
            act = {"tool": str(data["tool"]), "args": a if isinstance(a, dict) else {}}
        if act is None:
            act = _parse_action(out)
        if act is None:
            # 模型没按协议给出工具/终答：把它的原始输出当作回答（去掉可能的标签残留）
            text = _clean_text(out)
            return {"ok": True, "answer": text or "我没能理解，请换个说法。",
                    "actions": actions, "rounds": i + 1,
                    "model": cfg.get("llm", {}).get("model", "")}
        tool = str(act.get("tool"))
        targs = act.get("args") or {}
        try:
            obs = _run_tool(conn, tool, targs)
        except Exception as e:  # noqa: BLE001
            obs = {"error": "%s: %s" % (type(e).__name__, e)}
        actions.append({"tool": tool, "args": targs, "result": _brief(obs)})
        msgs.append({"role": "assistant", "content": json.dumps({"tool": tool, "args": targs}, ensure_ascii=False)})
        obs_text = json.dumps(obs, ensure_ascii=False)
        if len(obs_text) > _MAX_OBS:
            obs_text = obs_text[:_MAX_OBS] + "……（结果已截断）"
        msgs.append({"role": "user", "content": "【工具 %s 的结果】%s\n请继续：调用下一个工具，或给出 {\"final\":\"...\"} 最终回答。" % (tool, obs_text)})

    return {"ok": True,
            "answer": "（已达到工具调用轮数上限，先给出目前检索到的结论；可以让我继续深挖。）",
            "actions": actions, "rounds": max(1, int(max_rounds)),
            "model": cfg.get("llm", {}).get("model", "")}


def answer(conn, question, top_k=8):
    """无工具直答：先检索再用 LLM 汇总（供简单 HTTP API / MCP ask 使用）。"""
    question = (question or "").strip()
    if not question:
        return {"ok": False, "error": "问题为空"}
    hits = knowtree.search(conn, question, top_k)
    cfg = db.get_settings(conn)
    if not llm.is_configured(cfg):
        return {"ok": True, "answer": "（AI 未配置，以下是知识库中匹配到的条目）",
                "hits": hits}
    ctx = []
    for p in hits.get("points", []):
        ctx.append("知识点【%s】%s（%s·%s）：%s" % (p["id"], p["title"], p["domain"], p["topic"], p["thesis"]))
    for e in hits.get("entries", []):
        ctx.append("原文【文章%s】%s：%s" % (e["entry_id"], e["title"], e["summary"]))
    if not ctx:
        return {"ok": True, "answer": "知识库里暂未收录与「%s」相关的内容。" % question, "hits": hits}
    prompt = ("根据下面知识库检索结果回答用户问题。只依据给定内容，用【知识点id】/【文章id】标注出处；"
              "内容不足就说明不足，不要编造。\n\n用户问题：%s\n\n检索结果：\n%s"
              % (question, "\n".join(ctx)[:6000]))
    out = llm.chat(cfg, [{"role": "system", "content": "你是知识库问答助手，只依据给定资料作答，中文。"},
                         {"role": "user", "content": prompt}], max_tokens=1500, temperature=0.3)
    return {"ok": True, "answer": (out or "").strip(), "hits": hits}
