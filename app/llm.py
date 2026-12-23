#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可选 LLM 接入层：任意 OpenAI 兼容接口（DeepSeek / OpenAI / 通义 / 本地 vLLM 等）。
未配置或调用失败时，返回 None，由上层回落到离线引擎，保证系统永远可用。
"""
import json
import urllib.request
import urllib.error

SYSTEM = (
    "你是一位中文思想内容编辑，擅长把多位作者的观点消化后，用『用户本人的口吻』"
    "重新表达：结构清晰、有洞察、不空洞、去掉口水话。输出规范中文 Markdown。"
)


def get_cfg(cfg):
    return (cfg or {}).get("llm", {}) or {}


def is_configured(cfg):
    l = get_cfg(cfg)
    if not (l.get("base_url") and l.get("model")):
        return False
    b = l.get("base_url", "")
    # 本地模型（Ollama / vLLM 等）通常不需要 key；远程服务必须要有 key 才算可用
    if any(h in b for h in ("127.0.0.1", "localhost", "0.0.0.0", "::1")):
        return True
    return bool(l.get("api_key"))


def _endpoint(base_url):
    b = (base_url or "").rstrip("/")
    if b.endswith("/chat/completions"):
        return b
    return b + "/chat/completions"


def chat(cfg, messages, max_tokens=2000, temperature=None):
    l = get_cfg(cfg)
    if not (l.get("base_url") and l.get("model")):
        return None
    temp = l.get("temperature", 0.7) if temperature is None else temperature
    # 推理模型会把 max_tokens 计入 reasoning，预算太小会导致 content 为空或 JSON 截断；
    # 这里统一在“输出为空”时自动抬一次预算重试，避免白白等 20~30 秒后回落。
    budget = int(max_tokens or 0)
    for attempt in range(2):
        body = {
            "model": l.get("model"),
            "messages": messages,
            "temperature": temp,
            "max_tokens": budget,
            "stream": False,
        }
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(_endpoint(l["base_url"]), data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        if l.get("api_key"):
            req.add_header("Authorization", "Bearer " + l["api_key"])
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                obj = json.loads(r.read().decode("utf-8"))
            ch = (obj.get("choices") or [{}])[0]
            msg = ch.get("message") or {}
            out = (msg.get("content") or "").strip()
            if out:
                return out
            if attempt == 0 and budget < 9000:
                budget = max(9000, budget * 2)
                continue
            print("[llm] 返回为空 finish_reason=", ch.get("finish_reason"))
            return None
        except Exception as e:  # noqa: BLE001
            print("[llm] 调用失败，回落离线引擎:", e)
            return None
    return None


def test(cfg):
    out = chat(cfg, [{"role": "user", "content": "只回复两个字：可用"}], max_tokens=10, temperature=0)
    return out


def polish(cfg, text, style="深度长文"):
    return chat(cfg, [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"请以『{style}』的形态润色下稿：去口水话、理顺逻辑、保留原意与信息量，"
                                    f"用第一人称我的口吻，输出 Markdown。\n\n{text}"},
    ], max_tokens=8000)


def summarize(cfg, text):
    return chat(cfg, [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": "用 2~3 句话总结下文的真正核心（不要复述，要提炼判断）：\n\n" + text[:6000]},
    ], max_tokens=3000)


def mindmap(cfg, text, title=""):
    prompt = (
        "把下面的内容拆成思维导图结构，用 JSON 返回，格式严格为："
        '{"name": "主题", "children":[{"name":"一级要点","children":[{"name":"二级要点"}]}]}。'
        "只输出 JSON，不要解释。中文。层级 2~3 层，一级不超过 8 个。\n标题参考：" + title + "\n\n" + text[:8000]
    )
    out = chat(cfg, [{"role": "system", "content": "你只输出合法 JSON。"}, {"role": "user", "content": prompt}],
               max_tokens=6000, temperature=0.3)
    if not out:
        return None
    return _extract_json(out)


def combine(cfg, entries, style="深度长文", platform="通用"):
    body = "\n\n".join(f"【第{i}篇：{e.get('title','')}】\n{e.get('content','')}" for i, e in enumerate(entries, 1))
    prompt = (
        f"这是一组相关文章。请把它们的思想整合成一篇『{style}』，适配平台『{platform}』。\n"
        "要求：1) 找出它们共同的内核与各自的独特增量；2) 用我的第一人称口吻重写，不是简单拼接；"
        "3) 有清晰结构、有我的判断、有可执行动作；4) 去口水话，Markdown 输出，带小标题。\n\n" + body[:12000]
    )
    return chat(cfg, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}], max_tokens=8000)


def brainstorm(cfg, entry):
    text = entry.get("content", "")
    title = entry.get("title", "")
    prompt = (
        f"围绕《{title}》做思维风暴：\n1) 列出 8 个可以继续深挖的角度（每个角度给一个尖锐的问题）；"
        "2) 补充原文没有讲透的知识点；3) 指出可能的边界与反例；4) 用我的口吻写一段拓展表达。"
        "Markdown 输出，分块清晰。\n\n" + text[:8000]
    )
    return chat(cfg, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}], max_tokens=8000)


def platform_script(cfg, entry, platform):
    text = entry.get("content", "")
    title = entry.get("title", "")
    prompt = (
        f"把《{title}》改写成【{platform}】可直接用的内容脚本，符合该平台调性与节奏，"
        "用我的第一人称口吻，给出标题/开场钩子/正文分段/结尾引导（推特则为 thread 结构）。"
        "Markdown 输出。\n\n" + text[:8000]
    )
    return chat(cfg, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}], max_tokens=8000)


def speakers(cfg, text, title=""):
    """识别文本里的说话人 / 观点归属，返回 {"speakers":[{name,role,count}], "attribution": str}"""
    prompt = (
        "阅读下面的文本，识别其中出现的『说话人 / 观点持有者』。\n"
        "注意区分：谁在讲述、谁被引用、哪些是作者本人的判断。访谈/播客/字幕要识别出主持人、嘉宾、被采访者。\n"
        "只输出 JSON，格式严格为："
        '{"speakers":[{"name":"人名","role":"主持人/嘉宾/作者/受访者/网友等","count":出现次数整数}],'
        '"attribution":"一句话交代这篇内容是谁的视角，例如：本文主要为某某的观点，引用了某某的判断"}。'
        "人名保留原文写法，不要臆造原文没有的人；没有识别到时给空数组和空字符串。\n"
        "标题参考：" + (title or "") + "\n\n文本：\n" + text[:9000]
    )
    out = chat(cfg, [{"role": "system", "content": "你只输出合法 JSON，不解释。"},
                     {"role": "user", "content": prompt}], max_tokens=5000, temperature=0.2)
    if not out:
        return None
    return _extract_json(out)


def _extract_json(s):
    s = s.strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:]
    i, j = s.find("{"), s.rfind("}")
    if i >= 0 and j > i:
        try:
            return json.loads(s[i:j + 1])
        except Exception:
            return None
    return None


def taxonomy(cfg, digest):
    """让模型把条目按内容归成领域树；失败返回 None，由上层用离线聚类兜底。"""
    import json as _json
    prompt = (
        "下面是文本库条目（id / 标题 / 关键词 / 开头一句）。请按内容把它们组织成一棵知识架构树："
        "每个领域 1 个主线名（不超过 10 字），2~4 个枝（4~8 字），条目挂到枝下；"
        "每个领域再挑 1~2 句真正有价值的话作『金句』（必须来自条目开头那句，可截取，不要自己编）。\n"
        '只输出 JSON：{"domains":[{"name":"领域名","trunk":"主线名","summary":"一句话概括这个领域",'
        '"branches":[{"name":"枝名","entry_ids":[1,2,3]}],'
        '"flowers":[{"entry_id":1,"title":"金句","body":"摘自《标题》"}]}]}\n'
        "条目：\n" + _json.dumps(digest, ensure_ascii=False)
    )
    out = chat(cfg, [{"role": "system", "content": "你是一位知识管理专家，只输出合法 JSON，不解释。"},
                     {"role": "user", "content": prompt}], max_tokens=6000, temperature=0.25)
    if not out:
        return None
    data = _extract_json(out)
    if not data or not isinstance(data.get("domains"), list) or not data["domains"]:
        return None
    ok = False
    for d in data["domains"]:
        if not isinstance(d, dict) or not d.get("name"):
            continue
        branches = []
        for b in (d.get("branches") or []):
            if isinstance(b, dict) and b.get("name"):
                ids = []
                for x in (b.get("entry_ids") or []):
                    try:
                        ids.append(int(x))
                    except (TypeError, ValueError):
                        pass
                if ids:
                    branches.append({"name": str(b["name"])[:12], "entry_ids": ids})
        if not branches:
            continue
        d["branches"] = branches
        d["trunk"] = str(d.get("trunk") or (d["name"] + "主线"))[:16]
        d["summary"] = str(d.get("summary") or "")[:200]
        d["flowers"] = [f for f in (d.get("flowers") or []) if isinstance(f, dict)][:3]
        d["fruits"] = []
        ok = True
    if not ok:
        return None
    data["mode"] = "ai"
    return data


def restructure(cfg, text, title=""):
    """让模型把口语/叙事重排成「主张—逻辑链—方法—证据—边界—重写稿」；失败返回 None。"""
    import json as _json
    body = (text or "")[:14000]
    prompt = (
        "下面是一段口头讲述 / 平铺直叙的文字（可能是转写稿）。请用「另一个视角」把它重新整理，"
        "让表达有结论、有逻辑、有方法、有内容支撑，而不是照抄。要求：\n"
        "1) 一句话主张（claim，不超过 40 字，必须是他真正的观点）；\n"
        "2) 逻辑链（chain，3~6 步，每步 tag 用「因为」「所以」「于是」「也就是说」之一）；\n"
        "3) 内容骨架（sections，2~4 个主题，每个 2~4 条要点，用他原话里的信息，不要编）；\n"
        "4) 可执行方法（methods，3~6 条，动词开头）；\n"
        "5) 支撑材料（evidences，0~4 条：数字、案例、对比；原文没有就留空，不要编）；\n"
        "6) 边界与代价（boundaries，0~4 条）；\n"
        "7) 金句（quotes，0~4 条，必须来自原文）；\n"
        "8) 重写稿（draft，Markdown 正文，分小节，把他讲散的内容重组成能直接读的表达，"
        "保留他的判断和信息，去掉口水，不要写成评论）。\n"
        "只输出 JSON，不要解释：\n"
        '{"claim":"","chain":[{"tag":"因为","text":""}],"sections":[{"name":"","points":[""]}],'
        '"methods":[""],"evidences":[""],"boundaries":[""],"insights":[""],"quotes":[""],"draft":"Markdown 全文"}\n'
        "标题：" + (title or "（无）") + "\n原文：\n" + body
    )
    out = chat(cfg, [{"role": "system", "content": "你是一位把口头表达整理成结构化文字的编辑，只输出合法 JSON。"},
                     {"role": "user", "content": prompt}], max_tokens=9000, temperature=0.35)
    if not out:
        return None
    data = _extract_json(out)
    if not data or not isinstance(data, dict):
        return None
    if not (data.get("claim") or data.get("draft")):
        return None

    def _strs(v, n=8, limit=400):
        return [str(x).strip()[:limit] for x in (v or []) if str(x).strip()][:n]

    chain = []
    for x in (data.get("chain") or [])[:8]:
        if isinstance(x, dict) and x.get("text"):
            chain.append({"tag": str(x.get("tag") or "于是")[:6], "text": str(x["text"])[:200]})
        elif isinstance(x, str) and x.strip():
            chain.append({"tag": "于是", "text": x[:200]})
    sections = []
    for s in (data.get("sections") or [])[:5]:
        if isinstance(s, dict) and s.get("name"):
            sections.append({"name": str(s["name"])[:20], "points": _strs(s.get("points"), 6, 200)})
    res = {
        "title": title or "思想整理",
        "claim": str(data.get("claim") or "")[:120],
        "chain": chain,
        "sections": sections,
        "methods": _strs(data.get("methods"), 8, 200),
        "evidences": _strs(data.get("evidences"), 6, 300),
        "boundaries": _strs(data.get("boundaries"), 6, 300),
        "insights": _strs(data.get("insights"), 6, 300),
        "quotes": _strs(data.get("quotes"), 6, 200),
        "draft": str(data.get("draft") or "")[:20000],
        "keywords": [],
    }
    if not res["draft"]:
        return None
    res["mode"] = "ai"
    return res
