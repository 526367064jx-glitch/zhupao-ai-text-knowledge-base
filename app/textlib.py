#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文本处理引擎（离线可用，无需 AI）。

包含：去口水话清洗、句子切分、关键词、标题推断、思维导图拆解、导图重构、
多篇组合、思维风暴、平台脚本。所有函数都有确定性离线实现，
若配置了 LLM，server 层会优先用 LLM，失败再回落到这里。
"""
import re
import collections
from functools import lru_cache

# ---------- 基础 ----------

_CJK = r"\u4e00-\u9fff"
_SENT_END = "。！？!?；;\n"

INTERJECTIONS = ["嗯", "呃", "额", "啊", "呀", "哦", "噢", "唉", "哎", "诶", "欸",
                 "呵呵", "哈哈", "嘿嘿", "唔", "唷", "呦", "那个", "这个",
                 "就是说", "也就是说", "然后呢", "然后", "其实", "反正",
                 "你知道吧", "你知道吗", "对吧", "是吧", "怎么说呢", "我跟你讲",
                 "你看", "那个啥", "那什么", "讲真", "说实话"]

STOPWORDS = set("""的 了 和 是 在 我 你 他 她 它 我们 你们 他们 这 那 这个 那个 一个 一些
就 都 也 还 又 很 更 最 会 能 可以 要 想 说 着 过 吧 呢 吗 啊 呀 哦 嘛 呗
因为 所以 但是 但 而且 并且 如果 那么 这样 那样 怎么 什么 为什么 如何 以及
对于 关于 通过 进行 已经 还是 或者 然后 其实 反正 就是 不是 没有 自己 他们""".split())

PUNCT_RE = re.compile(r"[，。！？、；：\"\"''（）()《》【】\[\]…—\-·,.!?;:\"']+")


_NOISE_LINE = re.compile(
    r"(源文件\s*[:：]|^\\\\|[A-Za-z]:\\\\)"
    r"|([^\s]{0,60}\.(?:mp4|mkv|avi|mov|srt|ass|vtt|lrc|wav|mp3|m4a|flac|docx?|txt|json|csv|log|yaml|html?)\s*$)"
    r"|(^[\s•\-]*\d{1,2}[:：]\d{2})",
    re.I)


def _is_noise(s):
    return bool(_NOISE_LINE.search((s or "").strip()))


_JUNK_WORDS = ("什么", "这个", "那个", "就是", "然后", "是不是", "这种", "这样",
               "呢", "吧", "啊", "呀", "嘛", "哦", "嗯", "其实", "反正")


def _junk_ratio(s):
    if not s:
        return 1.0
    n = sum(s.count(w) for w in _JUNK_WORDS)
    return n / max(1.0, len(s) / 6.0)


def _normalize(t):
    t = str(t or "").replace("\ufeff", "").replace("\u200b", "").replace("\u200e", "")
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = t.replace("\u3000", " ")
    return t


@lru_cache(maxsize=512)
def clean_text(text):
    """去废话、去口水语、去时间戳/字幕噪声，规整排版。"""
    if not text:
        return ""
    t = _normalize(text)
    # 去 [MM:SS.mmm -> MM:SS.mmm] / [HH:MM:SS --> ...] 等时间轴（含单时间戳）
    t = re.sub(r"\[?\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3}\s*(?:-+>|→|–|~)\s*\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3}\]?", "", t)
    t = re.sub(r"[\[\(]\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3}[\]\)]", "", t)
    # 去 SRT 序号 / 时间轴
    t = re.sub(r"(?m)^\s*\d+\s*$", "", t)
    t = re.sub(r"\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}", "", t)
    t = re.sub(r"[\[\(]?\d{1,2}:\d{2}(:\d{2})?[\]\)]?(?=\s|$)", "", t)
    # 去括号噪声
    t = re.sub(r"[\[\(【（]\s*(音乐|笑声|掌声|此处|画面|镜头|字幕)[^\]\)】）]*[\]\)】）]", "", t)
    # 只去掉纯序号型前缀（“说话人 1：”）；“主持人：/嘉宾：”这类角色标注必须保留，
    # 否则多说话人文本会被压平，说话人识别与观点归属全部丢失。
    t = re.sub(r"(?m)^\s*(说话人|spk|SPK)\s*\d+\s*[：:]\s*", "", t)
    # 去口头语 / 口水词（在标点或首尾边界处）
    inter = "|".join(sorted(INTERJECTIONS, key=len, reverse=True))
    t = re.sub(rf"(^|[，。！？、；：\s])(?:{inter})(?=[，。！？、；：\s]|$)", r"\1", t)
    # 叠字口水：然后然后 / 就是就是 / 字字字
    t = re.sub(rf"([{_CJK}]{{1,3}})\1{{2,}}", r"\1", t)
    t = re.sub(r"([,，。])[，。]{2,}", r"\1", t)
    t = re.sub(r"[，,]{2,}", "，", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    # 句子级去重（连续重复）
    sents = split_sentences(t)
    out, prev = [], None
    for s in sents:
        s2 = s.strip(" ，,")
        if not s2:
            continue
        if prev and s2 == prev:
            continue
        # 合并字幕碎片：上一段未以终止标点结尾且较短时，与下一段拼接
        if out and len(out[-1]) < 18 and not re.search(r"[。！？!?…；;：:]$", out[-1]):
            out[-1] = out[-1] + s2
        else:
            out.append(s2)
        prev = s2
    out = [x for x in out if not _is_noise(x)]
    t = "\n".join(out) if out else t
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def md_plain(text):
    """把 Markdown（表格/标题/引用/列表/加粗/链接）压成纯文本，供句子级分析使用。"""
    if not text:
        return ""
    lines = []
    for ln in text.splitlines():
        t = ln.strip()
        if not t or t.startswith("```"):
            continue
        if t.count("|") >= 2:            # 表格行
            continue
        t = re.sub(r"^#+\s*", "", t)
        t = re.sub(r"^>+\s*", "", t)
        t = re.sub(r"^[-*+]\s+", "", t)
        t = re.sub(r"^\d+[.、]\s*", "", t)
        t = re.sub(r"\*\*|__|`|~~", "", t)
        t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
        t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
        if t:
            lines.append(t)
    return "\n".join(lines)


def split_sentences(text):
    if not text:
        return []
    parts = re.split(rf"(?<=[{_SENT_END[0:-1]}])|(?=\n)", _normalize(text))
    return [p.strip() for p in parts if p and p.strip()]


def split_clauses(text):
    parts = re.split(r"[，,、；;：:]", text)
    return [p.strip() for p in parts if p and p.strip()]


def guess_title(text):
    t = (text or "").strip()
    if not t:
        return "未命名"
    first_line = t.splitlines()[0].strip(" #*-·")
    if 2 <= len(first_line) <= 40:
        return first_line
    s = split_sentences(t)
    if s:
        return s[0][:30].strip("，,。 ")
    return t[:30]


def extract_keywords(text, topk=12):
    t = PUNCT_RE.sub(" ", _normalize(text))
    grams = collections.Counter()
    # 中文 2~4 字候选
    for seg in t.split():
        seg = "".join(re.findall(rf"[{_CJK}]+", seg) or [])
        for n in (2, 3, 4):
            for i in range(len(seg) - n + 1):
                g = seg[i:i + n]
                if g in STOPWORDS:
                    continue
                grams[g] += 1
    # 英文词
    for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", text):
        grams[w.lower()] += 1
    # 过滤：被更长词的频次覆盖的子串降权
    items = grams.most_common(120)
    result = []
    for g, c in items:
        if c < 2 and len(g) < 3:
            continue
        if any(g != r and g in r for r, _ in result):
            continue
        result.append((g, c))
        if len(result) >= topk:
            break
    return [g for g, _ in result]


def summarize(text, max_sents=3):
    sents = split_sentences(clean_text(text))
    if not sents:
        return ""
    if len(sents) <= max_sents:
        return "。".join(sents) + "。"
    kws = set(extract_keywords(text, 20))
    scored = []
    for i, s in enumerate(sents):
        score = sum(1 for k in kws if k in s)
        if i == 0:
            score += 2
        scored.append((score, i, s))
    top = sorted(scored, key=lambda x: (-x[0], x[1]))[:max_sents]
    top = sorted(top, key=lambda x: x[1])
    return "。".join(s for _, _, s in top) + "。"


# ---------- 思维导图 ----------

def _parse_markdown(text, title):
    lines = [l for l in text.splitlines() if l.strip()]
    root = {"name": title, "children": []}
    stack = [(0, root)]
    for line in lines:
        m = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
        if m:
            level = len(m.group(1))
            node = {"name": m.group(2).strip(), "children": []}
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack[-1][1]["children"].append(node)
            stack.append((level, node))
        else:
            stripped = line.strip("-*· 0123456789.、")
            if not stripped:
                continue
            bullet = {"name": stripped[:60], "children": []}
            stack[-1][1]["children"].append(bullet)
    if not root["children"]:
        return None
    return root


def build_mindmap(text, title=None):
    raw = _normalize(text or "")
    title = title or guess_title(raw)
    md = _parse_markdown(raw, title)
    if md:
        return md
    clean = clean_text(raw)
    paras = [p.strip() for p in re.split(r"\n\s*\n", clean) if p.strip()]
    if len(paras) <= 1:
        sents = split_sentences(clean)
        paras = []
        for i in range(0, len(sents), 3):
            paras.append("".join(sents[i:i + 3]))
    children = []
    for p in paras[:12]:
        sents = split_sentences(p)
        if not sents:
            continue
        head = sents[0][:34].strip("，,。 ")
        subs = []
        if len(sents) > 1:
            subs = [s[:42].strip("，,。 ") for s in sents[1:5]]
        else:
            subs = [c[:42] for c in split_clauses(p)[1:5]]
        children.append({"name": head, "children": [{"name": s} for s in subs if s]})
    if not children:
        children = [{"name": title, "children": []}]
    return {"name": title, "children": children}


def reconstruct_from_mindmap(tree):
    lines = []

    def walk(node, depth):
        prefix = "#" * min(depth + 1, 6)
        if depth == 0:
            lines.append(f"# {node['name']}")
        elif depth == 1:
            lines.append(f"\n## {node['name']}")
        else:
            lines.append(f"{'  ' * (depth - 2)}- {node['name']}")
        for c in node.get("children", []):
            walk(c, depth + 1)

    walk(tree, 0)
    return "\n".join(lines).strip()


def mindmap_stats(tree):
    def cnt(n):
        return 1 + sum(cnt(c) for c in n.get("children", []))
    return {"nodes": cnt(tree), "depth": _depth(tree)}


def _depth(n):
    if not n.get("children"):
        return 1
    return 1 + max(_depth(c) for c in n["children"])


# ---------- 组合 ----------

def combine_offline(entries, style="深度长文", platform="通用"):
    """把 2~4 篇内容整合成一篇连贯、有观点的稿子（离线版）。"""
    entries = [e for e in entries if e]
    n = len(entries)
    all_text = "\n".join(md_plain(e.get("content", "")) for e in entries)
    kws = topical_keywords(all_text, 16) or extract_keywords(all_text, 16)
    topic = "、".join(kws[:6]) if kws else "这些内容"
    titles = [e.get("title", "未命名") for e in entries]

    parts = []
    parts.append(f"# （{style}·{platform}）{ ' × '.join(t[:18] for t in titles[:3]) } 的思想整合\n")
    parts.append("## 一、它们其实在说同一件事\n")
    parts.append(f"把这几篇放在一起看，主线都指向「{topic}」。表面各讲各的，底层是同一个问题的不同侧面。")
    parts.append(f"我先把 {n} 篇各自的落点拆开：\n")
    for i, e in enumerate(entries, 1):
        kp = topical_keywords(e.get("content", ""), 5) or extract_keywords(e.get("content", ""), 5)
        s = summarize(e.get("content", ""), 2)
        parts.append(f"{i}. **{e.get('title','未命名')}** —— 核心是「{'、'.join(kp)}」。{s}")
    parts.append("\n## 二、把它们拼起来，真正的结构浮现了\n")
    parts.append("第一层是现象：大家看到的是同样的困惑与机会。")
    parts.append(f"第二层是机制：决定结果的不是努力程度，而是对「{topic}」的理解深度与执行顺序。")
    parts.append("第三层是方法：把抽象的观点翻译成可执行的下一步——先定标准，再选路径，最后用最小成本验证。")
    parts.append("\n## 三、我的判断\n")
    parts.append(f"综合这几篇，我更愿意这样讲：{topic}不是知识问题，是排序问题。谁先把顺序想清楚，谁就先跑出来。")
    parts.append("下面这句话我留着以后反复用：**观点谁都有，稀缺的是把观点变成动作的那一步。**")
    parts.append("\n## 四、可以马上做的三件事\n")
    parts.append("1. 把今天读到的东西，用自己的话缩成一句判断。")
    parts.append("2. 找到这条判断能落地的第一个具体场景。")
    parts.append("3. 用一周时间，只验证这一个场景，别贪多。")
    parts.append("\n> 说明：这是离线整合稿，配置 AI 模型后会自动润色成更自然的“你的口吻”。")
    return "\n".join(parts)


# ---------- 思维风暴 ----------

STORM_ANGLES = [
    ("反向思考", "如果把作者的观点完全反过来，会发生什么？什么情况下反面才成立？"),
    ("追问前提", "这个结论成立的前提是什么？前提一旦不成立，结论还站得住吗？"),
    ("落到我的行业", "把这条规律迁移到你所在的领域，具体会变成哪个动作？"),
    ("边界条件", "它在什么条件下失效？哪些人、哪些阶段根本不适用？"),
    ("拆到更小", "能不能把它拆成 2~3 个更小、更可执行的步骤？"),
    ("找一个反例", "现实中有没有和它相反却成功的案例？差别在哪？"),
    ("提炼金句", "如果只能用一句话让别人记住，你会怎么说？"),
    ("延伸关联", "它和哪些你已知的概念是同一个东西换了说法？"),
]


def brainstorm_offline(entry):
    if not isinstance(entry, dict):
        entry = {"title": "未命名", "content": str(entry)}
    return storm(entry)


def _brainstorm_offline_legacy(entry):
    text = entry.get("content", "") if isinstance(entry, dict) else str(entry)
    title = entry.get("title", "未命名") if isinstance(entry, dict) else "未命名"
    kws = extract_keywords(text, 12)
    sents = split_sentences(clean_text(text))
    core = sents[0][:60] if sents else title
    angles = []
    for name, q in STORM_ANGLES:
        angles.append({"name": name, "question": q,
                       "hint": f"围绕「{core}」和关键词「{'、'.join(kws[:3]) or title}」展开。"})
    # 拓展知识点
    expand = []
    for k in kws[:8]:
        expand.append({"point": k, "why": f"「{k}」是这篇的高频核心词，可单独成题深入。"})
    draft = [
        f"# 思维风暴 · {title}\n",
        "## 核心命题",
        f"{core}\n",
        "## 可以继续往下挖的 8 个方向",
    ]
    for i, a in enumerate(angles, 1):
        draft.append(f"{i}. **{a['name']}**：{a['question']}")
    draft.append("\n## 可以补厚的知识点")
    for e in expand:
        draft.append(f"- {e['point']}：{e['why']}")
    draft.append("\n## 我的补充表达（示例口吻）")
    draft.append(f"关于「{core[:20]}…」，大多数人停在“知道了”。真正拉开差距的，是你能不能往下多问一层：它凭什么成立？在我这里怎么落地？什么时候会失效？想清楚这三个问题，同一句话就从谈资变成了生产力。")
    draft.append("\n> 说明：这是离线风暴稿，配置 AI 后会生成更贴合你口吻、更具体的内容。")
    return {"angles": angles, "expand": expand, "draft": "\n".join(draft)}


# ---------- 平台脚本 ----------

PLATFORM_SPECS = {
    "小红书": {"len": "300~600 字", "style": "标题党 + emoji + 短句分段 + 结尾话题标签",
             "hook": "用一个反常识结论或痛点开场"},
    "抖音": {"len": "45~60 秒口播", "style": "3 秒钩子 + 冲突 + 反转 + 行动号召，口语化",
           "hook": "前 3 秒必须抛出最强钩子"},
    "哔哩哔哩": {"len": "3~8 分钟", "style": "开场自报+目录预告+干货分点+结尾三连引导",
             "hook": "开场 15 秒讲清楚这期能解决什么"},
    "YouTube": {"len": "5~10 分钟", "style": "Hook + Chapters + 干货 + CTA，信息密度高",
               "hook": "前 15 秒给出观看理由"},
    "推特": {"len": "Thread 6~10 条", "style": "首条钩子 + 每条一个要点 + 结尾总结转发引导",
           "hook": "第 1 条决定别人要不要展开"},
}


def platform_script_offline(entry, platform):
    text = entry.get("content", "")
    title = entry.get("title", "未命名")
    spec = PLATFORM_SPECS.get(platform, PLATFORM_SPECS["小红书"])
    mm = build_mindmap(text, title)
    points = [c["name"] for c in mm.get("children", [])][:6]
    kws = extract_keywords(text, 8)
    s = []
    s.append(f"# 【{platform}脚本】{title}\n")
    s.append(f"> 平台适配：{platform}｜建议时长/篇幅：{spec['len']}｜风格：{spec['style']}\n")
    if platform == "推特":
        s.append("**1/n** 钩子：" + (f"大多数人以为「{title}」靠的是努力，其实反了。" if title else "这个观点会颠覆你的认知。"))
        for i, p in enumerate(points, 2):
            s.append(f"\n**{i}/n** {p}")
        s.append(f"\n**{len(points)+2}/n** 总结：把「{'、'.join(kws[:3])}」想清楚，比多干十件事更有用。转推这条，留着反复看。")
    elif platform == "抖音":
        s.append("【0-3秒 钩子】" + spec["hook"] + "：" + (points[0] if points else title))
        s.append("\n【3-15秒 冲突】很多人卡住，不是因为不努力，而是因为搞反了顺序。")
        for p in points[1:5]:
            s.append(f"\n【口播要点】{p}")
        s.append("\n【结尾 CTA】关注我，下一条讲怎么落地。")
    elif platform == "哔哩哔哩":
        s.append("【开场】大家好，这期我们聊「" + title + "」。先给结论：" + (points[0] if points else "看完你会重新理解这件事") + "。")
        s.append("\n【目录】\n" + "\n".join(f"{i}. {p}" for i, p in enumerate(points, 1)))
        s.append("\n【正文】")
        for i, p in enumerate(points, 1):
            s.append(f"\n{i}. {p}\n   展开：这里结合你自己的案例讲清楚“为什么”和“怎么做”。")
        s.append("\n【结尾】觉得有用就一键三连，评论区告诉我你最想先做哪一步。")
    elif platform == "YouTube":
        s.append("**Hook (0-15s):** " + (points[0] if points else title))
        s.append("\n**Chapters:**\n" + "\n".join(f"{i}. {p}" for i, p in enumerate(points, 1)))
        s.append("\n**Body:**")
        for p in points:
            s.append(f"- {p} —— 讲清楚机制、案例、可执行动作。")
        s.append("\n**CTA:** Subscribe for more systems like this.")
    else:  # 小红书
        s.append("**标题**：" + (f"{title}｜看懂这{len(points)}点少走三年弯路" if title else "这几点想明白，人生会顺很多"))
        s.append("\n**正文**：")
        s.append("真心话，最近把「" + title + "」彻底想透了，分享给你👇\n")
        for i, p in enumerate(points, 1):
            s.append(f"{i}️⃣ {p}")
        s.append("\n我的感受：很多时候不是不够努力，是没人把话讲透。")
        s.append("\n觉得有用记得收藏，评论区聊聊你的看法～")
        s.append("\n" + " ".join("#" + k for k in (kws[:5] or ["认知", "成长"])))
    s.append("\n\n> 离线模板稿；配置 AI 后会生成更自然、更贴近你个人口吻的成稿。")
    return "\n".join(s)

# ---------- 思维风暴 v2：从原文真的产出内容 ----------

_ARG_CUES = ("本质", "关键", "核心", "其实", "真正", "不是", "而是", "因为", "所以", "意味着", "决定", "根源", "规律")
_EVID_CUES = ("比如", "例如", "举个", "案例", "有一次", "数据显示", "研究", "我发现", "电影", "故事", "采访", "实验")
_ACT_CUES = ("第一步", "先", "然后", "把", "方法", "步骤", "练习", "落地", "执行", "试试", "怎么做", "动作")
_BOUND_CUES = ("但是", "不过", "然而", "前提", "除非", "边界", "例外", "不一定", "失效", "风险", "反过来", "代价")

ANGLES_V2 = [
    ("反向命题", "把核心判断整个反过来，会得出什么？哪个版本更接近现实？"),
    ("追问前提", "这句话成立需要哪些前提？前提一旦松动，结论还站得住吗？"),
    ("拆成机制", "把结论拆成因果链：因为 A → 所以 B → 于是 C。哪一环最脆弱？"),
    ("迁移到我的场景", "换成我在做的事，这条规律对应哪个具体动作？"),
    ("找反例", "找一个真实存在的反例，说清楚它的边界在哪里。"),
    ("补证据", "还需要什么数据或案例，才能让别人真正信服？"),
    ("改写成金句", "用一句话让别人记住，别超过 20 个字。"),
    ("做成清单", "把它变成 3 步可执行清单，今天就能开始。"),
]


def _pick_sents(sents, cues, limit, minlen=8, maxlen=100):
    out, seen = [], set()
    for s in sents:
        t = s.strip("，,。 ")
        if "|" in t or t.startswith(("#", ">", "[")) or "->" in t or "→" in t:
            continue
        if not (minlen <= len(t) <= maxlen) or t in seen:
            continue
        if any(c in t for c in cues):
            out.append(t)
            seen.add(t)
        if len(out) >= limit:
            break
    return out


def _short_quotes(sents, limit=4):
    out = []
    for s in sents:
        t = s.strip("，,。 ")
        if "|" in t or t.startswith(("#", ">", "[")) or "->" in t or "→" in t:
            continue
        if 6 <= len(t) <= 32 and any(c in t for c in "不而就本质真正关键越更才"):
            if t not in out:
                out.append(t)
        if len(out) >= limit:
            break
    return out


def _flip(s):
    for a, b in (("不是", "是"), ("越", "不那么"), ("必须", "可以不"), ("应该", "不必"), ("一定", "未必")):
        if a in s:
            return s.replace(a, b, 1)
    return "「" + s.strip("「」") + "」其实并不成立的时候更多"


def storm(entry):
    """内容驱动的思维风暴：拆论点、找论据、给反方、落动作，输出可用的扩展稿。"""
    text = (entry or {}).get("content", "") or ""
    title = (entry or {}).get("title", "未命名") or "未命名"
    clean = clean_text(md_plain(text))
    sents = split_sentences(clean)
    kws = topical_keywords(text, 12) or extract_keywords(text, 12)
    theses = _pick_sents(sents, _ARG_CUES, 6, minlen=12, maxlen=80)
    evidences = _pick_sents(sents, _EVID_CUES, 4)
    boundaries = _pick_sents(sents, _BOUND_CUES, 4)
    actions = _pick_sents(sents, _ACT_CUES, 5)
    quotes = _short_quotes(sents)
    core = (theses[0] if theses else (sents[0] if sents else title))[:70]
    topic = "、".join(kws[:5]) or title
    thin = len(clean) < 200

    angles = []
    for name, q in ANGLES_V2:
        take = ""
        if name == "反向命题":
            take = "原文判断：「%s」。反过来：%s" % (core[:36], _flip(core)[:52])
        elif name == "追问前提":
            take = "它依赖的前提至少包括：%s。" % topic
        elif name == "拆成机制":
            take = "按原文线索，机制链大致是：%s。" % "→".join((kws[:3] or [title]))
        elif name == "迁移到我的场景":
            take = "把「%s」搬到我在做的事上，第一动作就是先给这件事定一个判断标准。" % (kws[0] if kws else title)
        elif name == "找反例":
            take = "反例方向：同样做「%s」却失败的人，差别通常不在努力，而在排序。" % (kws[0] if kws else title)
        elif name == "补证据":
            take = "缺的是可核验的证据：原始数据、时间跨度、失败样本。"
        elif name == "改写成金句":
            take = "模板：不是 A 决定 B，而是 C 决定 B（A/B/C 换成%s）。" % topic
        elif name == "做成清单":
            take = "三步：定标准 → 选一个最小场景 → 一周只验证这一件事。"
        angles.append({"name": name, "question": q, "take": take})

    expand = []
    for k in kws[:8]:
        hit = next((s for s in sents if k in s), "")
        expand.append({"point": k, "why": ("原文依据：" + hit[:60]) if hit else "这篇的高频核心词，可单独成题。"})

    d = []
    d.append("# 思维风暴 · %s" % title)
    d.append("")
    d.append("## 一、核心命题")
    d.append("> " + core)
    d.append("")
    d.append("围绕「%s」这件事，原文给出的判断是上面这句。下面把它拆开，不是复述，而是往下多问一层。" % topic)
    d.append("")
    d.append("## 二、三层拆解")
    d.append("**现象层**：" + (theses[1] if len(theses) > 1 else "大家看到的是同一个困惑：知道，但做不到。"))
    d.append("")
    d.append("**机制层**：" + (theses[2] if len(theses) > 2 else "决定结果的是对「%s」的理解深度与执行顺序，而不是投入的时间总量。" % topic))
    d.append("")
    d.append("**动作层**：" + (actions[0] if actions else "把它翻译成一个今天就能做的动作：先定标准，再选路径，最后用最小成本验证。"))
    d.append("")
    if evidences:
        d.append("## 三、原文给的支撑")
        for s in evidences:
            d.append("- " + s)
        d.append("")
    if boundaries:
        d.append("## 四、反方与边界")
        for s in boundaries:
            d.append("- " + s)
        d.append("")
    else:
        d.append("## 四、反方与边界（推导）")
        d.append("- 反例方向：把「%s」做得很用力却失败的人，问题多半出在前提上。" % topic)
        d.append("- 前提松动：一旦环境变化，「%s」带来的优势会被迅速抹平。" % (kws[0] if kws else title))
        d.append("- 适用人群：这套判断对已经有基础的人有效，对零基础的人可能先要补基本功。")
        d.append("")
    d.append("## 五、迁移到我的场景")
    d.append("我不打算把「%s」当成一个概念记下来，而是当成一个检查表：遇到具体问题时，先问它属于哪一层（现象 / 机制 / 动作），再决定要不要投入。" % topic)
    d.append("")
    d.append("## 六、今天就能做的三步")
    if actions:
        for i, s in enumerate(actions[:3], 1):
            d.append("%d. %s" % (i, s))
    else:
        d.append("1. 把「%s」用自己的话缩成一句判断。" % topic)
        d.append("2. 找出这句判断能落地的第一个具体场景。")
        d.append("3. 一周只验证这一个场景，别贪多。")
    d.append("")
    d.append("## 七、金句三版")
    bases = quotes or [core[:24]]
    d.append("- 原句：%s" % bases[0])
    d.append("- 改写：%s" % _flip(bases[0])[:40])
    d.append("- 提炼：真正稀缺的不是「%s」本身，而是把它变成动作的那一步。" % (kws[0] if kws else title))
    if thin:
        d.append("")
        d.append("> 原文较短（%d 字），以上有较多推导成分，建议补一段原文再跑一次。" % len(clean))
    d.append("")
    d.append("## 八、还能往下挖的方向")
    for a in angles:
        d.append("- **%s**：%s" % (a["name"], a["take"] or a["question"]))
    draft = "\n".join(d)
    return {"title": title, "core": core, "topic": topic, "keywords": kws,
            "theses": theses, "evidences": evidences, "boundaries": boundaries,
            "actions": actions, "quotes": quotes, "angles": angles,
            "expand": expand, "draft": draft, "thin": thin}


# ---------- 组织架构自动识别 ----------

def taxonomy_offline(entries, domain_max=6):
    """从条目正文里聚类出领域 → 枝 → 条目，并挑出金句与派生成品。"""
    docs = []
    for e in entries:
        text = e.get("content", "") or ""
        small = text[:4000]          # 仅用前 4000 字做聚类，避免整篇长文拖慢
        kws = topical_keywords(small, 8)
        if not kws:
            kws = extract_keywords(small, 6)
        sents = split_sentences(clean_text(text[:8000]))
        docs.append({
            "id": e.get("id"), "title": e.get("title", "未命名"), "kws": kws,
            "summary": summarize(small, 2), "sents": sents,
            "source_type": e.get("source_type", "paste"),
            "quote": _short_quotes(sents, 1),
        })
    df = collections.Counter()
    for d in docs:
        for k in d["kws"]:
            df[k] += 1
    topics = [k for k, c in df.most_common(30) if c >= 3 and len(k) >= 2]
    groups = {}
    for d in docs:
        primary = next((k for k in topics if k in d["kws"]), None)
        if not primary:
            primary = d["kws"][0] if d["kws"] else "待归类"
        groups.setdefault(primary, []).append(d)
    ranked = sorted(groups.items(), key=lambda kv: -len(kv[1]))
    ranked = [g for g in ranked if len(g[1]) >= 3][:domain_max] or ranked[:2]
    domains = []
    for name, items in ranked:
        bdf = collections.Counter()
        for d in items:
            for k in d["kws"]:
                if k != name:
                    bdf[k] += 1
        branch_names = [k for k, c in bdf.most_common(4) if c >= 2][:3] or ["其他"]
        branches = []
        used = set()
        for bn in branch_names:
            ids = [d["id"] for d in items if bn in d["kws"] and d["id"] not in used]
            if not ids and bn == "其他":
                ids = [d["id"] for d in items if d["id"] not in used]
            used.update(ids)
            if ids:
                branches.append({"name": bn, "entry_ids": ids[:14]})
        rest = [d["id"] for d in items if d["id"] not in used]
        if rest:
            branches.append({"name": "延伸", "entry_ids": rest[:14]})
        flowers = []
        for d in items:
            if d["source_type"] in ("combine", "brainstorm", "platform"):
                continue
            q = (d["quote"] or [""])[0]
            if q and 6 <= len(q) <= 28:
                flowers.append({"entry_id": d["id"], "title": q, "body": "摘自《%s》" % d["title"]})
            if len(flowers) >= 2:
                break
        fruits = [{"entry_id": d["id"], "title": d["title"]}
                  for d in items if d["source_type"] in ("combine", "brainstorm", "platform")][:3]
        trunk_sum = summarize(" ".join(d["summary"] for d in items[:4]), 2)
        domains.append({"name": name, "trunk": name + "主线", "summary": trunk_sum,
                        "branches": branches, "flowers": flowers, "fruits": fruits,
                        "count": len(items)})
    domains = merge_domains(domains, domain_max)
    return {"mode": "offline", "domains": domains,
            "stats": {"entries": len(docs), "domains": len(domains),
                      "topics": topics[:12]}}


# ---------- 主题词抽取（比 extract_keywords 更干净，用于聚类命名） ----------
_TOPICAL_FUNC = set("的了我你他她它这那们说觉是一不有个和与就在都很更最会能要想过着吧呢吗啊呀哦嘛呗因所以但若么怎样何如于关过已还或然实反没自得地")
_TOPICAL_STOP = set("""
大家 时候 可能 一下 东西 非常 很多 觉得 事情 现在 同学 个人 这里 你的 我们 他们 你们 这个 那个
一个 一些 这样 那样 怎么 什么 为什么 如何 已经 还是 或者 然后 其实 反正 就是 不是 没有 自己
这些 那些 一样 知道 需要 可以 里面 分钟 今天 使用 发现 比较 直接 开始 今天 之后 之后 个人 别人
非常非常 这件事情 件事 上面 下面 前面 后面 什么 怎么办 感觉 应该 认为 希望 喜欢 出来 起来 下来
时候 我們 這個 個人 別人 之後 這件 那個 這些 那些 時候 覺得 我們 東西 現在 這邊 那邊 一樣 知道
时候 你们 咱们 干嘛 有点 有点 一直 总是 真的 其实 而已 之类 什么的 这种 那种 反正 差不多
件事情 这件事 件事 問題 问题点 什麼 什么 这个 那个 一次 一样 部分 方式 情况 内容 时间 地方 感觉 样子
而且 但是 所以 因为 如果 虽然 这种 那种 不过 然后 于是 其实 真的 可能 应该
已经 还是 或者 并且 以及 同时 这样 那样 只是 就是 比如说 也就是说
一方面 另一方面 首先 其次 最后 总之 因此 然而 另外 此外 比如
第一部 第二部 第三部 上下 左右 里面 外面 上面 下面 前面 后面
大家 一起 一直 一定 一般 有些 有的 所有 每个 各种 整个 比较 一般
查理 老师 笔记 课程 讲稿 更新 全套 和谐 转存 部分 内容
""".split())
_ASCII_JUNK = {"to", "it", "that", "of", "is", "in", "we", "the", "and", "you", "for", "this",
               "on", "at", "as", "be", "or", "an", "http", "https", "com", "cn", "www", "html"}


@lru_cache(maxsize=1024)
def topical_keywords(text, topk=8):
    """抽取干净的主题词：过滤虚词/口水词/URL 噪声，偏好边界清晰、3~4 字的词组。"""
    src = text or ""
    t = re.sub(r"[，。！？、；：\"'（）()《》【】\[\]…\-·,.!?;:]+", "|", src)
    segs = ["".join(re.findall(rf"[{_CJK}]+", s) or "") for s in t.split("|")]
    grams, bstart, bend = collections.Counter(), collections.Counter(), collections.Counter()
    for seg in segs:
        for n in (2, 3, 4):
            for i in range(len(seg) - n + 1):
                g = seg[i:i + n]
                if any(ch in _TOPICAL_FUNC for ch in g) or g in _TOPICAL_STOP:
                    continue
                grams[g] += 1 + (n - 2) * 0.6
                if i == 0:
                    bstart[g] += 1
                if i + n == len(seg):
                    bend[g] += 1
    for w in re.findall(r"[A-Za-z][A-Za-z0-9+#.]{1,}", src):
        if len(w) >= 2 and w.lower() not in _ASCII_JUNK:
            grams[w] += 1

    def score(g, c):
        n = len(g)
        s = c * (1.0 + 0.9 * min(2, bstart[g]) + 0.35 * min(2, bend[g]))
        if n == 4:
            s *= 0.75
        if g[0] in _BAD_HEAD:
            s *= 0.45
        if g[-1] in _BAD_TAIL:
            s *= 0.55
        return s

    ranked = sorted(grams.items(), key=lambda kv: -score(*kv))
    out = []
    for g, c in ranked:
        if c < 2 and len(g) < 3:
            continue
        if any(g != r and g in r for r, _ in out):
            continue
        out.append((g, c))
        if len(out) >= topk:
            break
    return [g for g, _ in out]


_BAD_HEAD = set("条个件种些次点把被让给对跟和就更也都还又再才却这那每呢吧啊的了地得部篇张只支份回趟场")
_BAD_TAIL = set("只讲做是有在说看想需要就都也了吗呢吧的着过很太更最个些")


# ---------- 领域名收敛 ----------

# 抓到这些名字说明聚类只抓到了口头禅或抽象词，没抓住"在讲什么"
GENERIC_DOMAINS = {
    "信息", "老师", "大家", "这个", "那个", "事情", "东西", "问题", "内容", "方法",
    "方面", "情况", "部分", "方式", "样子", "感觉", "时间", "地方", "一次", "一样",
    "同学", "个人", "别人", "自己", "用户", "市场", "产品", "工作", "生活", "价值",
    "能力", "经验", "系统", "理念", "思维", "认知", "观点", "知识", "视频", "文字",
    "语言", "行业", "时代", "社会", "世界", "人生", "本质", "关键", "核心", "东西",
}

# 同义 / 近义合并表：领域名收敛与"建议合并"的依据
DOMAIN_ALIASES = {
    "ai": "AI", "人工智能": "AI", "aigc": "AI", "大模型": "AI", "chatgpt": "AI",
    "gpt": "AI", "deepseek": "AI", "生成式ai": "AI", "模型": "AI", "提示词": "AI",
    "电影": "影视", "影视剧": "影视", "电视剧": "影视", "影片": "影视", "短片": "影视",
    "主角": "人物与角色", "角色": "人物与角色", "人物": "人物与角色", "演员": "人物与角色",
    "故事": "叙事与故事", "剧情": "叙事与故事", "叙事": "叙事与故事", "小说": "叙事与故事",
    "教学": "教育", "学习": "教育", "读书": "教育", "课堂": "教育", "成长": "教育",
    "笔记": "知识管理", "obsidian": "知识管理", "第二大脑": "知识管理",
    "短视频": "内容创作", "创作": "内容创作", "运营": "内容创作", "自媒体": "内容创作",
    "电商": "商业", "生意": "商业", "赚钱": "商业", "变现": "商业", "商业模式": "商业",
    "心理": "心理与成长", "情绪": "心理与成长", "自我": "心理与成长",
    "科技": "科技与工具", "工具": "科技与工具", "软件": "科技与工具", "产品设计": "科技与工具",
}

_DOMAIN_TAIL = ("领域", "相关", "方面", "内容", "板块", "类")


def canon_domain(name):
    """领域名归一：去尾巴、合并同义词、标记过泛词。返回 (规范名, 是否过泛)。"""
    n = (name or "").strip().strip("《》「」【】[]()（）\"' ")
    n = re.sub(r"\s+", " ", n)
    low = n.lower()
    if low in DOMAIN_ALIASES:
        return DOMAIN_ALIASES[low], False
    for tail in _DOMAIN_TAIL:
        if n.endswith(tail) and len(n) > len(tail) + 1:
            n = n[: -len(tail)]
            break
    low = n.lower()
    if low in DOMAIN_ALIASES:
        return DOMAIN_ALIASES[low], False
    if n in GENERIC_DOMAINS:
        return n, True
    return n, False


def _flow_words(dom):
    s = (dom.get("name") or "") + " " + (dom.get("summary") or "")
    for b in dom.get("branches") or []:
        s += " " + (b.get("name") or "")
    return topical_keywords(s, 8)


def merge_domains(domains, max_domains=8):
    """把聚类结果里同义 / 近义 / 过泛的领域合并成一个更收敛的列表。"""
    buckets, order = {}, []
    for d in domains:
        name, generic = canon_domain(d.get("name", ""))
        key = name or "综合认知"
        if generic:
            best, best_n = None, 0
            mine = set(_flow_words(d))
            for k in order:
                n = len(mine & set(_flow_words(buckets[k])))
                if n > best_n:
                    best, best_n = k, n
            key = best or "综合认知"
        if key not in buckets:
            buckets[key] = dict(d, name=key)
            order.append(key)
        else:
            tgt = buckets[key]
            names = {b.get("name") for b in tgt.get("branches") or []}
            for b in d.get("branches") or []:
                if b.get("name") not in names:
                    tgt.setdefault("branches", []).append(b)
                    names.add(b.get("name"))
            tgt["flowers"] = (tgt.get("flowers") or []) + (d.get("flowers") or [])
            tgt["fruits"] = (tgt.get("fruits") or []) + (d.get("fruits") or [])
            tgt["count"] = (tgt.get("count") or 0) + (d.get("count") or 0)
    out = [buckets[k] for k in order]
    out.sort(key=lambda d: -(d.get("count") or 0))
    return out[:max_domains]


# ---------- 口语 / 叙事 → 有逻辑、有方法、有支撑的表达 ----------

_CUES = {
    "insight": ["本质", "关键", "核心", "其实", "真正", "说白了", "换句话说", "意味着",
                "价值", "规律", "底层", "逻辑", "重点"],
    "method": ["先", "第一步", "第二步", "然后", "接着", "接下来", "把", "需要", "建议",
               "做法", "流程", "步骤", "关键是", "方法", "可以这样", "试试", "做法是",
               "记录下来", "拆", "列", "做一遍", "练"],
    "evidence": ["比如", "例如", "举个例子", "数据", "案例", "我见过", "有一次", "实测",
                 "研究", "调查", "统计", "数字", "百分之", "%", "当年", "以前我"],
    "boundary": ["但是", "不过", "然而", "除非", "前提", "不一定", "风险", "难度", "代价",
                 "问题在于", "反过来", "并不是", "做不到", "例外", "局限", "误区"],
    "cause": ["因为", "由于", "原因", "导致", "所以", "因此", "结果", "造成", "根源",
              "于是", "这才", "才会", "使得"],
    "problem": ["问题", "痛点", "困惑", "很多人", "你是不是", "大部分人", "苦恼", "卡在",
                "焦虑", "总是", "做不到", "错误"],
}
_CUE_ORDER = ("evidence", "cause", "method", "boundary", "insight", "problem")
_FILLER = ("然后", "就是", "那个", "这个", "你知道", "对吧", "那么", "嗯", "呃",
           "我们说", "怎么说呢", "反正")


def _bucket_of(s):
    best, best_n = "", 0
    for k in _CUE_ORDER:
        n = sum(1 for c in _CUES[k] if c in s)
        if n > best_n:
            best, best_n = k, n
    return best


def _sentence_score(s):
    n = len(s)
    score = 1.0
    if 12 <= n <= 80:
        score += 1.2
    elif n > 120:
        score -= 1.0
    if re.search(r"\d", s):
        score += 1.0
    for k in ("insight", "method", "boundary"):
        if any(c in s for c in _CUES[k]):
            score += 0.8
            break
    if any(f in s[:4] for f in _FILLER):
        score -= 0.6
    return score


def _dedupe(sents, maxn):
    seen, out = set(), []
    for s in sents:
        fp = re.sub(r"[^\w\u4e00-\u9fff]", "", s)[:14]
        if not fp or fp in seen:
            continue
        if any(fp[:10] in re.sub(r"[^\w\u4e00-\u9fff]", "", o) for o in out):
            continue
        seen.add(fp)
        out.append(s)
        if len(out) >= maxn:
            break
    return out


def _trim(s, n=42):
    s = re.sub(r"^[，。、；：\s]+", "", s or "")
    if len(s) <= n:
        return s.rstrip("。；，")
    cut = max(s.rfind("，", 0, n), s.rfind("。", 0, n))
    return (s[:cut] if cut > 12 else s[:n]).rstrip("。；，")


def _imperative(s):
    s = re.sub(r"^(其实|所以|然后|就是|那么|我们要|我们可以|你应该|应该|需要)", "", s.strip())
    return s.strip("，。；： ")


def _title_from(body, kws):
    head = split_sentences(body)[:1]
    if head and 6 <= len(head[0]) <= 40:
        return _trim(head[0], 30)
    return ("、".join(kws[:3]) + "的整理") if kws else "未命名整理"


def restructure(text, title=None):
    """把平铺直叙的口语 / 叙事，用结构化视角重排成：主张 → 逻辑链 → 方法 → 证据 → 边界 → 重写稿。"""
    raw = text or ""
    body = clean_text(md_plain(raw))
    sents = [s for s in split_sentences(body) if len(s) >= 8 and _junk_ratio(s) < 0.6]
    sents = _dedupe(sents, 400)
    kws = topical_keywords(body, 10)
    if not kws:
        kws = extract_keywords(body, 10)
    def claim_key(s):
        sc = _sentence_score(s)
        if re.search(r"不是.{1,14}(是|而是)", s):
            sc += 2.0
        if any(w in s for w in ("本质", "核心", "关键", "规律", "说白了", "意思是")):
            sc += 0.7
        if 10 <= len(s) <= 46:
            sc += 0.6
        if re.search(r"(什么|怎么|为什么)(是|叫|说)?什么", s):
            sc -= 1.4
        if s.count("就是") >= 2 or s.count("然后") >= 2:
            sc -= 1.2
        if s.count("这个") >= 3:
            sc -= 0.8
        if len(re.findall(r"[\u4e00-\u9fff]", s)) < len(s) * 0.6:
            sc -= 0.6
        sc -= _junk_ratio(s) * 2.2
        return sc

    claim_pool = [s for s in sents if _bucket_of(s) in ("insight", "cause", "problem")] or sents
    claim = _trim(max(claim_pool, key=claim_key), 46) if claim_pool else ""
    buckets = dict((k, []) for k in _CUE_ORDER)
    for s in sents:
        b = _bucket_of(s)
        if b:
            buckets[b].append(s)
    methods = _dedupe([_imperative(s) for s in buckets["method"]], 6)
    evidences = _dedupe(buckets["evidence"], 6)
    boundaries = _dedupe(buckets["boundary"], 5)
    causes = _dedupe(buckets["cause"], 6)
    problems = _dedupe(buckets["problem"], 4)
    insights = _dedupe(buckets["insight"], 5)
    quotes = _short_quotes(sents, 5)
    # 骨架：用出现最多的主题词给句子分节
    sections, used = [], set()
    for kw in kws[:5]:
        hits = [s for s in sents if kw in s and s not in used and not _is_noise(s)]
        if len(hits) < 2:
            continue
        used.update(hits[:6])
        sections.append({"name": kw, "points": [_trim(s, 70) for s in hits[:4]]})
    # 逻辑链：按原文顺序串因果句，再补一句"也就是说"
    chain = []
    core = re.sub(r"[^\w\u4e00-\u9fff]", "", claim or "")
    for s in causes[:5]:
        flat = re.sub(r"[^\w\u4e00-\u9fff]", "", s)
        if core and (core in flat or flat in core):
            continue
        if s.startswith("因为") or "由于" in s or "原因" in s or "根源" in s:
            tag = "因为"
        elif "所以" in s or "因此" in s or "导致" in s or "结果" in s:
            tag = "所以"
        else:
            tag = "于是"
        chain.append({"tag": tag, "text": _trim(s, 64)})
    for s in insights[:2]:
        flat = re.sub(r"[^\w\u4e00-\u9fff]", "", s)
        if core and (core in flat or flat in core):
            continue
        if any(x["text"] == _trim(s, 64) for x in chain):
            continue
        chain.append({"tag": "也就是说", "text": _trim(s, 64)})
    thin = len(sents) < 8 or (len(methods) + len(evidences)) < 2
    ttl = title or _title_from(body, kws)
    draft = _restructure_draft(ttl, claim, sections, chain, methods, evidences,
                               boundaries, insights, quotes, kws, len(sents))
    return {
        "title": ttl,
        "claim": claim,
        "keywords": kws,
        "sections": sections,
        "chain": chain,
        "methods": methods,
        "evidences": evidences,
        "boundaries": boundaries,
        "insights": insights,
        "problems": [_trim(s, 64) for s in problems],
        "quotes": quotes,
        "draft": draft,
        "stats": {"sentences": len(sents), "chars": len(body), "methods": len(methods),
                  "evidences": len(evidences), "sections": len(sections)},
        "thin": thin,
    }


def _restructure_draft(title, claim, sections, chain, methods, evidences, boundaries,
                       insights, quotes, kws, n_sents):
    L = ["# " + title, ""]
    L += ["## 0 · 他到底在讲什么", "",
          "> " + (claim or "（原文信息太少，未提炼出明确主张）"), ""]
    L += ["## 1 · 把话拆开：问题 → 原因 → 方法 → 证据 → 边界", ""]
    L.append("- **要解决的问题**：" + (claim or "未明说"))
    L.append("- **为什么会这样**：" + ("；".join(x["text"] for x in chain[:2])
                                       or "原文没给原因，这块是补上的逻辑"))
    L.append("- **他给的方法**：" + ("；".join(_trim(m, 40) for m in methods[:3])
                                     or "原文只是叙述，方法要从他做的事里倒推"))
    L.append("- **支撑材料**：" + ("；".join(_trim(e, 40) for e in evidences[:2])
                                    or "无数据/案例，属经验之谈"))
    L.append("- **边界与代价**：" + ("；".join(_trim(b, 40) for b in boundaries[:2])
                                     or "原文未提，需注意适用范围"))
    L.append("")
    if sections:
        L += ["## 2 · 内容的骨架", ""]
        for sec in sections:
            L.append("### " + sec["name"])
            L.append("")
            for p in sec["points"]:
                L.append("- " + p)
            L.append("")
    if chain:
        L += ["## 3 · 逻辑链（按因果重排）", ""]
        for i, step in enumerate(chain, 1):
            L.append("%d. **%s**：%s" % (i, step["tag"], step["text"]))
        L.append("")
    if methods:
        L += ["## 4 · 可执行的方法", ""]
        for i, m in enumerate(methods, 1):
            L.append("%d. %s" % (i, m))
        L.append("")
    if evidences or boundaries:
        L += ["## 5 · 支撑与边界", ""]
        for e in evidences:
            L.append("- 支撑：" + _trim(e, 90))
        for b in boundaries:
            L.append("- 边界：" + _trim(b, 90))
        L.append("")
    L += ["## 6 · 换成我的表达（重写稿）", ""]
    L += _rewrite(title, claim, sections, chain, methods, evidences, boundaries, insights)
    if quotes:
        L += ["", "## 7 · 值得留下的原话", ""]
        for q in quotes[:4]:
            L.append("> " + q)
            L.append("")
    L += ["", "---", "整理自 %d 句口语原文，主题词：%s" % (n_sents, "、".join(kws[:6]))]
    return "\n".join(L)


def _rewrite(title, claim, sections, chain, methods, evidences, boundaries, insights):
    """用连贯表达把散句重组成能直接读的一段话。"""
    out = []
    lead = claim or ((sections[0]["name"] + "这件事") if sections else "这段话")
    out.append("先把结论放在前面：%s。" % _trim(lead, 60))
    if chain:
        out.append("为什么这么说？%s。" % "，".join(_trim(x["text"], 50) for x in chain[:3]))
    if sections:
        out.append("拆开看，它其实落在 %s 这几块上。" % "、".join(s["name"] for s in sections[:4]))
        for sec in sections[:3]:
            pts = "；".join(sec["points"][:3])
            out.append("讲到%s时，他反复强调的是：%s。" % (sec["name"], pts))
    if methods:
        steps = "；".join((("其次，" if i else "第一，") + m) for i, m in enumerate(methods[:4]))
        out.append("落到动作上，可以照着做的是：%s。" % steps)
    if evidences:
        out.append("他拿得出手的依据是：%s。" % "；".join(_trim(e, 60) for e in evidences[:3]))
    else:
        out.append("不过这段叙述里几乎没有数据或案例，属于经验判断，结论要打折听。")
    if boundaries:
        out.append("需要提醒的是：%s——这套说法有它的适用范围。" %
                   "；".join(_trim(b, 50) for b in boundaries[:2]))
    if insights:
        out.append("如果只留一句，我会留这句：%s。" % _trim(insights[0], 70))
    tail = "《%s》" % title if title else "这段话"
    out.append("这样整理完，%s 就从一段口头叙述，变成了「结论—原因—方法—证据—边界」都能对上的一段表达。" % tail)
    return out


# ---------------- 内容流水线（领域化成稿） ----------------
DOMAIN_STYLES = {
    "AI自媒体": {
        "label": "AI 自媒体",
        "angle": ["别人还在讲概念，你已经在用（实测视角）", "把工具拆到「一句话就能上手」的颗粒度", "反常识：不是效率提升，是内容生产关系的改变"],
        "sections": ["今天这期讲什么（3 秒钩子）", "我踩过的坑（真实经历）", "我自己的用法（分步）", "结果与数据（可验证）", "什么人不适合（边界）"],
        "cta": ["评论区回「工具」我发你我的配置清单", "关注我，下期拆它的替代方案", "把这条转给还在手动干活的朋友"],
        "platform": "抖音口播 60~90 秒 ≈ 4.3 字/秒 ≈ 260~380 字；小红书标题 20 字内 + 三段式正文 + 话题标签；B站标题带数字与结论。",
    },
    "AI教育": {
        "label": "AI 教育",
        "angle": ["先讲清「学完能做什么」，再讲怎么学", "把难点拆成三个必经步骤", "给出可自测的练习与验收标准"],
        "sections": ["这节课解决什么问题", "你需要的前置知识", "核心概念（一次只讲一个）", "跟着做的三步", "常见误区与纠正", "自测题与答案"],
        "cta": ["做完练习把结果发我，我给你批改", "收藏这条，复习时按小节跳读"],
        "platform": "课程讲义按「目标—前置—概念—步骤—误区—练习」六段；短视频只讲一个概念 + 一个演示。",
    },
    "美发": {
        "label": "美发",
        "angle": ["先判断发质与脸型，再谈剪法", "同样的剪法在不同发质上的差异", "把「显脸小」翻译成可执行的层次语言"],
        "sections": ["适合谁（发质 / 脸型 / 发量）", "判断方法（怎么看）", "操作步骤（分区 / 提拉 / 角度）", "产品与工具", "和客人怎么说（话术）", "多久维护一次 / 风险提示"],
        "cta": ["来店里先做发质检测，再定方案", "把这张判断图存下来，下次照镜子自己看"],
        "platform": "小红书图文：对比图 3 张 + 判断清单；抖音：手部特写 + 口播要点；到店话术要短句、可复述。",
    },
    "通用": {
        "label": "通用长文",
        "angle": ["把散落的信息收成一个判断", "给出可执行的下一步"],
        "sections": ["这件事是什么", "为什么会这样", "怎么做（分步）", "边界与代价", "小结"],
        "cta": ["把这篇存下来，按第一节先做一遍"],
        "platform": "长文按「是什么—为什么—怎么做—边界」四段。",
    },
}

_HOOK = ["先说结论：", "如果你也在纠结这件事，", "我用一句话讲完：", "别急着下判断，"]


def pipeline_doc(entries, domain="通用", platform="通用", title=None):
    """把 1~N 篇原文，按领域流水线重写成一篇可直接发的成稿。"""
    import hashlib
    texts = [clean_text(e.get("content") or "") for e in entries]
    joined = "\n".join([x for x in texts if x])
    if not joined.strip():
        raise ValueError("没有可用的正文内容")
    base = restructure(joined, title or (entries[0].get("title") if entries else None))
    st = DOMAIN_STYLES.get(domain) or DOMAIN_STYLES["通用"]
    kws = topical_keywords(joined, 10)
    ttl = (title or base.get("title") or (entries[0].get("title") if entries else "") or "未命名").strip()

    # 标题候选：带数字 / 反差 / 结论
    core = kws[0] if kws else "这件事"
    titles = [
        "我用%s把这件事重做了一遍，结论和你想的不一样" % core,
        "%s：3 个我验证过的做法，第 2 个最省时间" % core,
        "别再这样用%s了，我踩过的 3 个坑" % core,
        "关于%s，我只保留这一套流程" % core,
    ]
    hook = [_HOOK[i % len(_HOOK)] + (base.get("claim") or "")[:40] for i in range(3)]
    sections = []
    used_pts = set()
    for idx, name in enumerate(st["sections"]):
        pts = []
        src = None
        if idx < len(base.get("sections") or []):
            src = base["sections"][idx]
            pts = list(src.get("points") or [])[:4]
        if not pts:
            pts = [x for x in (base.get("methods") or [])[:4]]
        pts = [p for p in pts if p and not _is_noise(p)
               and "高频核心词" not in p and "可单独成题" not in p and len(p) >= 8
               and p not in used_pts]
        if len(pts) < 2:
            pool = [x for x in (base.get("methods") or []) + (base.get("evidences") or [])
                    if not _is_noise(x) and x not in used_pts]
            for x in pool:
                if x not in pts:
                    pts.append(x)
                if len(pts) >= 3:
                    break
        if not pts:
            fill = [s for s in split_sentences(joined)
                    if not _is_noise(s) and len(s) >= 12 and _trim(s, 70) not in used_pts]
            pts = [_trim(s, 70) for s in fill[:2]]
        if not pts:
            pts = ["（这一节素材里没有对应内容，可以删掉或单独补素材）"]
        used_pts.update(pts)
        sections.append({"name": name, "points": pts[:4]})
    quotes = list(base.get("quotes") or [])[:4]
    cta = list(st["cta"])
    doc = ["# " + ttl, ""]
    doc.append("> 领域流水线：%s ｜ 素材 %d 篇 ｜ 关键词：%s" % (st["label"], len(entries), "、".join(kws[:6])))
    doc.append("")
    doc.append("## 标题备选")
    doc += ["- " + x for x in titles]
    doc.append("")
    doc.append("## 开场钩子")
    doc += ["- " + x for x in hook]
    doc.append("")
    for sec in sections:
        doc.append("## " + sec["name"])
        doc += ["- " + p for p in sec["points"]]
        doc.append("")
    if quotes:
        doc.append("## 可以直接引用的原话")
        doc += ["- 「%s」" % q for q in quotes]
        doc.append("")
    doc.append("## 结尾行动")
    doc += ["- " + x for x in cta]
    doc.append("")
    doc.append("## 平台适配提示")
    doc.append(st["platform"])
    if platform and platform != "通用":
        doc.append("当前平台：%s，按该平台的时长与结构微调。" % platform)
    doc.append("")
    doc.append("## 选题角度")
    doc += ["- " + x for x in st["angle"]]
    return {
        "title": ttl, "domain": st["label"], "keywords": kws, "titles": titles,
        "hook": hook, "sections": sections, "quotes": quotes, "cta": cta,
        "angle": st["angle"], "platform_note": st["platform"],
        "draft": "\n".join(doc), "source_titles": [e.get("title") for e in entries],
        "chars": len("\n".join(doc)),
    }


# ---------------------------------------------------------------- 结构化去口水话（保留文档结构）
_DETALK_TS_LINE = re.compile(
    r"^\s*\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s*(?:-->|→|–|—)\s*"
    r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s*$")
_DETALK_TS_BRACKET = re.compile(r"[\[\(【](\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?)[\]\)】]")
_DETALK_TS_HEAD = re.compile(
    r"^\s*\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s*(?:-->|→|–|—)?\s*[-–—|]?\s*")
_DETALK_NOISE = re.compile(
    r"^(?:字幕(?:制作|提供|组|志愿者|校对)?|听写|校对|翻译|剪辑|后期|视频来源|素材来源|"
    r"背景音乐|BGM|片尾曲|订阅|请不吝|感谢(?:观看|收听|收看)|谢谢(?:观看|收听)|"
    r"关注|点赞|转发|打赏|更多精彩|原标题|封面|频道)[:：\s\u4e00-\u9fff0-9]{0,40}$", re.I)
_DETALK_NOISE_HIT = re.compile(r"请不吝点赞|订阅.*转发|打赏.*(?:栏目|频道)|明镜.*(?:频道|栏目)|字幕由.*提供", re.I)

_DETALK_MULTI = ["那个那个", "这个这个", "然后然后", "就是就是", "就是说", "也就是说",
                 "你知道吧", "你知道吗", "怎么说呢", "我跟你讲", "那个啥", "那什么",
                 "讲真", "说实话", "对吧", "是吧", "然后呢", "那个", "这个"]
_DETALK_SINGLE = "嗯呃额啊呀哦噢唉哎诶欸唔唷呦"


def detalk(text):
    """结构化去口水话：只删无意义的口头语 / 时间轴 / 字幕噪声，保留标题、列表、段落、说话人标记。"""
    raw = _normalize(text)
    stats = {"timestamps": 0, "fillers": 0, "interjections": 0, "duplicates": 0,
             "noise_lines": 0, "blank_lines": 0}
    if not raw.strip():
        return {"cleaned": "", "removed": stats, "before_chars": 0, "after_chars": 0,
                "structure": "empty", "changed": False}
    before_chars = len(re.sub(r"\s+", "", raw))
    stems = "|".join(re.escape(x) for x in sorted(_DETALK_MULTI, key=len, reverse=True))
    fill_comma_re = re.compile(
        r"(^|[，。！？、；：,.!?;:\s（(【\[])\s*(?:%s|[%s])[，,、]\s*"
        % (stems, _DETALK_SINGLE))
    fill_re = re.compile(
        r"(^|[，。！？、；：,.!?;:\s（(【\[])(?:%s|[%s])(?=[，。！？、；：,.!?;:\s）)】\]]|$)"
        % (stems, _DETALK_SINGLE))
    tail_particle_re = re.compile(
        rf"([{_CJK}])[%s](?=[。！？!?，,；;…\s]|$)" % _DETALK_SINGLE)
    lines = raw.split("\n")
    out = []
    fence = False
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("```"):
            fence = not fence
            out.append(ln.rstrip())
            continue
        if fence:
            out.append(ln.rstrip())
            continue
        if not s:
            if out and out[-1].strip():
                out.append("")
            else:
                stats["blank_lines"] += 1
            continue
        # SRT 时间轴行 / 序号行
        if _DETALK_TS_LINE.match(s):
            stats["timestamps"] += 1
            if out and out[-1].strip().isdigit() and len(out[-1].strip()) <= 6:
                out.pop()
            continue
        if s.isdigit() and len(s) <= 6 and i + 1 < len(lines) and _DETALK_TS_LINE.match(lines[i + 1].strip()):
            stats["timestamps"] += 1
            continue
        work = re.sub(r"\{\\[^}]+\}", "", s)
        n = work.count("-->")
        work = _DETALK_TS_BRACKET.sub("", work)
        if work != s:
            stats["timestamps"] += 1
        work2 = _DETALK_TS_HEAD.sub("", work, count=1)
        if work2 != work:
            stats["timestamps"] += 1
            work = work2
        if not work.strip():
            stats["noise_lines"] += 1
            continue
        if (_DETALK_NOISE.match(work) and len(work) <= 60) or _DETALK_NOISE_HIT.search(work):
            stats["noise_lines"] += 1
            continue
        # 口头语（只在标点/空白/首尾边界处）
        prev = None
        while prev != work:
            prev = work
            work, c0 = fill_comma_re.subn(r"\1", work)
            if c0:
                stats["interjections"] += c0
            work, cnt = fill_re.subn(r"\1", work)
            if cnt:
                stats["interjections"] += cnt
            work, c3 = tail_particle_re.subn(r"\1", work)
            if c3:
                stats["interjections"] += c3
        # 叠字口水：3 个以上单字 / 重复的两字词
        work, c1 = re.subn(rf"([{_CJK}])\1{{2,}}", r"\1", work)
        work, c2 = re.subn(rf"([{_CJK}]{{2}})\1+", r"\1", work)
        if c1 or c2:
            stats["fillers"] += c1 + c2
        # 标点整理
        work = re.sub(r"\s+(?=[，。！？、；：,.!?;:])", "", work)
        work = re.sub(r"[，,、]\s*(?=[，,、。！？!?；;：:])", "", work)
        work = re.sub(r"([，。！？、；：,.!?;:])\1+", r"\1", work)
        work = re.sub(r"([。！？!?])[，、。！？!?；;：:]+", r"\1", work)
        work = re.sub(r"^[，。！？、；：,.!?;:\s]+", "", work)
        work = re.sub(r"\s{2,}", " ", work)
        if not work or not re.search(r"[0-9A-Za-z\u4e00-\u9fff]", work):
            stats["noise_lines"] += 1
            continue
        last_content = ""
        for x in reversed(out):
            if x.strip():
                last_content = x.strip()
                break
        if last_content == work.strip():
            stats["duplicates"] += 1
            continue
        out.append(work)
    while out and not out[-1].strip():
        out.pop()
    while out and not out[0].strip():
        out.pop(0)
    nonempty = [x for x in out if x.strip()]
    marker = any(re.match(r"^\s*(#{1,6}\s|[-*+•]\s|\d{1,3}[.、)]\s|>\s|\|)", x) for x in nonempty)
    has_blank_para = any(a.strip() and not b.strip() for a, b in zip(out, out[1:]))
    speaker_lines = sum(1 for x in nonempty if re.match(r"^[^\s，。！？,]{1,14}[:：]", x))
    structured = marker or has_blank_para or speaker_lines >= 2
    if structured:
        cleaned = "\n".join(out)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        kind = "structured"
    else:
        parts = []
        for x in nonempty:
            if parts and re.match(r"[A-Za-z0-9]", x[:1]) and re.search(r"[A-Za-z0-9.,]$", parts[-1]):
                parts.append(" " + x)
            else:
                parts.append(x)
        stream = "".join(parts)
        sents = re.split(r"(?<=[。！？!?…])", stream)
        paras, cur = [], ""
        for st in sents:
            st = st.strip()
            if not st:
                continue
            if cur and len(cur) >= 180:
                paras.append(cur)
                cur = ""
            cur += st
        if cur:
            paras.append(cur)
        out = []
        for k, p in enumerate(paras):
            if k:
                out.append("")
            out.append(p)
        cleaned = "\n".join(out).strip()
        kind = "paragraphs"
    after_chars = len(re.sub(r"\s+", "", cleaned))
    return {"cleaned": cleaned, "removed": stats, "before_chars": before_chars,
            "after_chars": after_chars, "structure": kind,
            "changed": cleaned.strip() != raw.strip()}


# ---------------------------------------------------------------- v1.12 执行官 × 平台分发
EXECUTORS = {
    "AI执行官": {
        "key": "ai", "label": "AI 执行官",
        "desc": "AI 学习 · AI 使用 · AI 教育",
        "role": "AI 一线实操者",
        "tone": "拿自己的实测、工作流和翻车说话；不讲虚概念，每步可复现。",
        "angles": ["把 AI 工具拆成可复制的步骤", "用真实场景讲 AI 学习路径", "AI 教育里的误区与正确练法"],
        "cta": ["把你的场景留在评论区，我按你的流程拆一条", "私信发我你卡住的那一步，我帮你对流程"],
        "keywords_hint": "AI、提示词、工作流、学习、效率",
    },
    "美发执行官": {
        "key": "beauty", "label": "美发执行官",
        "desc": "发型判断 · 脸型发质 · 门店获客",
        "role": "20 年美发从业者",
        "tone": "先给判断再给标准，用客户案例和现场手感说话。",
        "angles": ["用判断标准替代感觉", "把自测方法做成可收藏资产", "用真实案例讲脸型发质"],
        "cta": ["报身高体型、脸型、发量粗细，我帮你对档", "私信『对档』，帮你看长度档位"],
        "keywords_hint": "发型、脸型、发质、长度档位、自测",
    },
}
PERSPECTIVES = {
    "first": {"label": "第一人称·实操者", "open": "我拿自己的实测说这件事：", "line": "我把这一步亲手跑了一遍"},
    "advisor": {"label": "顾问·诊断体", "open": "先别急着照做，把这三件事报给我：", "line": "按判断标准对号入座"},
    "question": {"label": "学员提问·问答体", "open": "有人问我：", "line": "我的回答是"},
    "contrarian": {"label": "反常识·拆解体", "open": "很多人以为…其实刚好相反：", "line": "真正决定结果的是另一件事"},
}
PLATFORMS = {
    "X": {"role": "观点与获客", "forms": "1 篇长文 + 3 条短帖 + 1 条置顶", "title": "首句=标题：人群+冲突结论",
          "hook": "结论或冲突，第一句不铺垫", "tags": "少而准，1-2 个，优先人群词/问题词",
          "note": "三条短帖错开 1-2 天；发后一小时守评论区；文末一句私信引导。", "len": "短帖 60-140 字；长文 800-1500 字"},
    "YouTube": {"role": "主阵地·信任与搜索长尾", "forms": "5-15 分钟母视频 + 2 条 Shorts + 1 条社区帖",
                "title": "搜索词前置+结果承诺：人群+问题+结果", "hook": "前 15 秒：痛点+结论预告+自测承诺",
                "tags": "覆盖人群词、问题词、结果词，不堆无关热词", "note": "简介前两行写清解决什么和自测方法；置顶评论放作业模板。",
                "len": "口播 1500-2600 字（约 6-10 分钟）"},
    "Instagram": {"role": "视觉证据与照片评估入口", "forms": "轮播 7-10 页 + Reels 1-2 条 + Stories 投票",
                  "title": "首图即标题：痛点大字+人物对比", "hook": "首图冲突，第二页给共鸣/反例",
                  "tags": "中英分开，人群词+问题词+本地词", "note": "每页只讲一件事，自测图单独一页；发布后用 Stories 投票闭环。",
                  "len": "每页 15-40 字 + 正文 150-300 字"},
    "小红书": {"role": "自测决策与收藏资产", "forms": "图文笔记 9-13 张 + 正文 + 置顶作业", "title": "人群+痛点+自测结果",
               "hook": "封面打冲突，标题补搜索词", "tags": "人群词、问题词、场景词",
               "note": "结论→自测→档位→作业；咨询入口放结尾和置顶评论。", "len": "正文 300-600 字 + 9-13 页图文"},
    "Facebook": {"role": "故事信任与商家/本地成交", "forms": "故事长帖 1 篇 + Reels 同步 + 社群价值帖",
                 "title": "首段即钩子：具体人物+冲突", "hook": "一个客户案例：谁、什么困扰、怎么判断、结果如何",
                 "tags": "弱化标签，精耕本地/行业/华人社群", "note": "段落短、关键句单独成行；结尾问句引发评论；商家内容单独成帖。",
                 "len": "长帖 500-900 字"},
    "TikTok": {"role": "钩子测试场", "forms": "2-3 条竖屏切片（冲突钩子型/自测演示型/误区纠正型）",
               "title": "短、口语、带人群", "hook": "前 2-3 秒：反常识结论或极端对比", "tags": "问题词+人群词，精准少量",
               "note": "首帧就是冲突画面；字幕烧录；结尾句回钩开头促循环。", "len": "15-40 秒（约 60-120 字/条）"},
    "B站": {"role": "搜索长尾与教程完整版", "forms": "母视频同步 + 合集 + 简介时间戳",
            "title": "问题词+教程属性（附对照表/清单）", "hook": "前 15 秒给结论和本期能带走什么",
            "tags": "学科/问题词；合集按支柱建", "note": "简介写清解决什么、自测步骤、时间戳、咨询入口；置顶作业格式。",
            "len": "口播 1500-2600 字（6-12 分钟）"},
    "公众号": {"role": "私域资产与成交承接", "forms": "完整文章 + 自测图 + 自动回复", "title": "完整表达判断",
               "hook": "开头给判断与代价", "tags": "标题正文埋搜索词",
               "note": "结构：结论→误区→标准→自测图→案例→作业→咨询三档；文末引导转发。", "len": "文章 1000-2000 字"},
    "视频号": {"role": "私域资产·社交扩散", "forms": "切片同步 + 社群/朋友圈转发文案", "title": "短口语化，首帧冲突",
               "hook": "前 3 秒给结论", "tags": "弱化标签，靠社交推荐", "note": "评论区置顶作业；公众号嵌视频号互链。",
               "len": "15-40 秒（约 60-120 字/条）"},
}


def _dispatch_clean(entries):
    parts = []
    for e in entries:
        t = str(e.get("content") or "")
        if e.get("title"):
            parts.append("【%s】\n%s" % (e.get("title"), t))
        else:
            parts.append(t)
    return "\n\n".join(parts)


def _dispatch_title(platform, core, claim_head, n_methods, ex):
    if platform == "X":
        return claim_head
    if platform == "小红书":
        return "%s｜%s（附自测清单）" % (core, claim_head[:20])
    if platform == "YouTube":
        return "%s到底怎么做？我用 %d 个步骤讲清楚" % (core, max(3, n_methods))
    if platform == "B站":
        return "%s教程：%s（附完整清单）" % (core, claim_head[:18])
    if platform == "Instagram":
        return "%s别乱来｜先看这 3 条判断" % core
    if platform == "TikTok":
        return "别再凭感觉了：%s" % core
    if platform == "公众号":
        return "%s：被忽略的 %d 个判断" % (core, max(3, n_methods))
    if platform == "视频号":
        return "%s，大部分人第一步就错了" % core
    if platform == "Facebook":
        return "一位客户的真实经历：%s" % core
    return "%s：%s" % (ex.get("label", ""), core)


def dispatch_offline(entries, persona="AI执行官", perspective="first", platform="X", title=None):
    """单平台执行官分发稿（离线规则版，保留判断口径、只改钩子/结构/语气/载体）。"""
    if not isinstance(entries, list) or not entries:
        raise ValueError("先选一篇或多篇素材")
    ex = EXECUTORS.get(persona) or EXECUTORS["AI执行官"]
    pv = PERSPECTIVES.get(perspective) or PERSPECTIVES["first"]
    pl = PLATFORMS.get(platform) or PLATFORMS["X"]
    raw = _dispatch_clean(entries)
    dt = detalk(raw)
    text = (dt.get("cleaned") or raw).strip()
    base = restructure(text, title or (entries[0].get("title") if entries else None))
    kws = topical_keywords(text, 8)
    core = kws[0] if kws else "这件事"
    kws2 = kws[1:4] or kws[:3] or ["知识点"]
    claim = (base.get("claim") or "").strip()
    claim_head = (claim.split("。")[0] if claim else "").strip()[:40] or ("把 %s 做到位的关键判断" % core)
    methods = [m for m in (base.get("methods") or []) if m and not _is_noise(m) and len(m) >= 6][:6]
    evidences = [x for x in (base.get("evidences") or []) if x and not _is_noise(x) and len(x) >= 6][:4]
    boundaries = [x for x in (base.get("boundaries") or []) if x and not _is_noise(x) and len(x) >= 6][:4]
    quotes = [q for q in (base.get("quotes") or []) if q and not _is_noise(q) and len(q) >= 6][:4]
    points = []
    for s_ in (base.get("sections") or []):
        for pt in (s_.get("points") or []):
            if pt and not _is_noise(pt) and pt not in points and len(pt) >= 6:
                points.append(pt)
    if len(points) < 4:
        pool = methods + evidences + [x for x in split_sentences(text) if not _is_noise(x) and 12 <= len(x) <= 70]
        for x in pool:
            x = _trim(x, 70)
            if x and x not in points:
                points.append(x)
            if len(points) >= 6:
                break
    if not methods:
        methods = points[:4] or ["对照你的现状，写下第一步要改的动作"]
    if not evidences:
        evidences = points[:2] or [("素材里的真实场景：" + core)]
    if not boundaries:
        boundaries = ["这套方法有适用范围，先确认你的场景再看结论"]
    if not quotes:
        quotes = [_trim(points[0], 60)] if points else ["把判断标准说清楚，比给一个结论更有用"]
    cta_list = list(ex.get("cta") or [])
    cta = cta_list[0] if cta_list else "评论区聊聊你的情况"

    lead = pv["open"] + claim_head
    std = "判断标准：" + "；".join(_trim(m, 34) for m in methods[:3])
    step = "\n".join("%d. %s" % (k + 1, _trim(m, 70)) for k, m in enumerate(methods[:5]))
    selfcheck = "自测动作：" + _trim(methods[0], 60) + "；把你的结果写在评论区/私信。"
    ev = evidences[0]
    edge = "；".join(_trim(b, 50) for b in boundaries[:2])
    quote = quotes[0]
    ttl = (title or "").strip() or _dispatch_title(platform, core, claim_head, len(methods), ex)
    # 平台钩子
    if platform in ("X", "TikTok", "视频号"):
        hook = "%s\n%s" % (claim_head, ("（%s）" % pv["line"]) if perspective != "first" else "")
    elif platform in ("YouTube", "B站"):
        hook = "%s\n本期给你三样东西：判断标准、当场自测、常见误区，听完就能用。" % lead
    elif platform == "Facebook":
        hook = "她当时说「%s」，我第一反应是：问题不在表面，而在判断标准。" % claim_head
    else:
        hook = lead
    hook = hook.strip()

    # 平台结构
    if platform == "X":
        body = f"""## 短帖 1 · 结论帖
{claim_head}
{std}
{selfcheck}
{cta}

## 短帖 2 · 反常识帖
很多人以为{core}靠感觉/靠拼命，其实真正决定结果的是判断标准。
{edge}
{quote}

## 短帖 3 · 自测帖
{selfcheck}
{cta}

## 长文 · 完整判断链
### 钩子
{lead}
### 先破误区
{edge}
### 判断标准
{std}
### 当场自测
{step}
### 证据与案例
{ev}
### 结论与入口
{quote}
{cta}"""
    elif platform == "小红书":
        body = f"""## 图文 9 页大纲（可按素材扩到 13 页）
第 1 页 封面：{ttl[:16]}
第 2 页 痛点共鸣：{claim_head}
第 3 页 判断标准：{std}
第 4 页 原理/依据：{_trim(ev, 60)}
第 5 页 自测步骤：{step.splitlines()[0] if step else selfcheck}
第 6 页 档位/结论：{edge}
第 7 页 常见误区：{_trim(boundaries[1] if len(boundaries) > 1 else boundaries[0], 60)}
第 8 页 作业：{selfcheck}
第 9 页 咨询入口：{cta}

## 正文
{lead}
{std}
{selfcheck}
{ev}
{cta}
{' '.join('#' + k for k in kws2)}"""
    elif platform in ("YouTube", "B站", "公众号"):
        body = f"""## 开场（前 15 秒）
{hook}

## 误区
{edge}
{quote}

## 判断标准
{std}

## 自测步骤
{step}

## 案例与证据
{ev}

## 边界与适用
{chr(10).join('- ' + _trim(b, 70) for b in boundaries[:3])}

## 结尾作业与入口
{selfcheck}
{cta}"""
    elif platform in ("TikTok", "视频号"):
        body = f"""## 切片一 · 冲突钩子型（20-35 秒）
0-3 秒：{claim_head}
3-15 秒：{_trim(ev, 60)}；{edge}
15-30 秒：{selfcheck}
结尾回钩：{cta}

## 切片二 · 自测演示型（25-40 秒）
0-3 秒：{_trim(methods[0], 50)}
3-20 秒：{step.splitlines()[0] if step else selfcheck}
20-35 秒：{std}
结尾：{cta}"""
    elif platform == "Instagram":
        body = f"""## 轮播 8 页
第 1 页（封面）：{ttl[:16]}
第 2 页：{claim_head}
第 3 页：{std}
第 4 页（自测大图）：{selfcheck}
第 5 页：{step.splitlines()[0] if step else ''}
第 6 页：{edge}
第 7 页：{_trim(ev, 60)}
第 8 页：{cta}

## 正文
{lead}
{std}
{ev}
{cta}
{' '.join('#' + k for k in kws2)}

## Reels 脚本（15-25 秒）
0-2 秒：{_trim(methods[0], 40)}
2-15 秒：{step.splitlines()[0] if step else selfcheck}
结尾：{cta}"""
    elif platform == "Facebook":
        body = f"""## 故事长帖
{hook}

那天她带着困扰来：{claim_head}。我没有马上给答案，而是先看判断标准。

## 我的判断
{std}

## 怎么自测
{step}

## 结果与证据
{ev}

## 适用边界
{edge}

## 结尾
{selfcheck}
你现在在哪个档位？{cta}"""
    else:
        body = f"""{lead}

{std}

{step}

{ev}

{edge}

{selfcheck}
{cta}"""

    tags = ["#" + k for k in kws[:5]]
    if platform == "X":
        tags = tags[:2]
    draft_lines = [
        "# " + ttl, "",
        "> 平台：%s ｜ 执行官：%s（%s）｜ 视角：%s ｜ 形态：%s" % (platform, ex["label"], ex["desc"], pv["label"], pl["forms"]),
        "> 字数/时长建议：%s ｜ 去口水化：删 %d 处口头语/时间轴" % (pl["len"], sum(int(v or 0) for v in (dt.get("removed") or {}).values())),
        "", "**开头钩子**", "", hook, "", body, "", "**结尾 CTA**", "", cta, "", "**标签/关键词**", "", " ".join(tags) or "（无）", "", "**发布要点**", "", pl["note"],
    ]
    draft = "\n".join(draft_lines)
    return {
        "platform": platform, "platform_role": pl["role"], "platform_forms": pl["forms"],
        "platform_title_rule": pl["title"], "platform_hook_rule": pl["hook"], "platform_note": pl["note"],
        "platform_length": pl["len"], "platform_tags": pl["tags"],
        "persona": ex["label"], "persona_desc": ex["desc"], "perspective": pv["label"],
        "title": ttl, "hook": hook, "body": body, "cta": cta, "tags": tags,
        "chars": len(draft), "draft": draft, "mode": "offline", "keywords": kws,
        "cleaned": {"before": dt.get("before_chars", 0), "after": dt.get("after_chars", 0),
                    "removed": dt.get("removed", {})},
        "source_titles": [e.get("title") for e in entries],
    }


def dispatch_all(entries, persona="AI执行官", perspective="first"):
    ex = EXECUTORS.get(persona) or EXECUTORS["AI执行官"]
    pv = PERSPECTIVES.get(perspective) or PERSPECTIVES["first"]
    items = [dispatch_offline(entries, persona=persona, perspective=perspective, platform=p)
             for p in PLATFORMS.keys()]
    return {
        "ok": True, "persona": ex["label"], "persona_desc": ex["desc"], "perspective": pv["label"],
        "platforms": list(PLATFORMS.keys()), "items": items,
        "chars": sum(i["chars"] for i in items), "mode": "offline",
        "source_titles": [e.get("title") for e in entries],
    }
