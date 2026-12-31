# -*- coding: utf-8 -*-
"""doc_categorizer：把「原文条目」按内容归到 6 个分类里（分类分布不再全是未分类）。

用户原始分类：思想源流 / 思维模型 / 商业洞察 / 自媒体方法 / 个人表达 / 待整理。
做法：每批 24 篇，只给标题+摘要前 60 字，LLM 一次性返回 [{id:分类名}]，失败重试一次；
LLM 不可用时关键词规则兜底（保守：明显命中的才归，归不了的留空）。
"""
import json
import re
import threading
import time

import db
import llm

CLASSIFY_SYS = "你是知识库分类编辑，只输出合法 JSON，不解释。"

_RULE_CATS = [
    ("思想源流", ["费曼", "达尔文", "经典", "原著", "思想史", "哲学家", "毛选", "论语", "心学", "王阳明", "维特根斯坦", "进化论", "马斯克", "乔布斯", "传记"]),
    ("思维模型", ["模型", "框架", "心智", "第一性原理", "系统思维", "复利", "反脆弱", "认知", "底层逻辑", "元认知", "方法论", "漏斗", "PDCA", "SWOT"]),
    ("商业洞察", ["商业", "变现", "盈利", "增长", "公司", "创业", "投资", "商业模式", "流量池", "私域", "销售", "成交", "客单价", "运营", "电商", "品牌", "现金流", "融资"]),
    ("自媒体方法", ["抖音", "短视频", "推文", "推特", "油管", "YouTube", "口播", "文案", "选题", "钩子", "涨粉", "爆款", "剪辑", "拍摄", "账号", "直播", "小红书", "B站", "公众号", "脚本", "标题", "短视频运营"]),
    ("个人表达", ["表达", "演讲", "写作", "沟通", "阅读", "学习法", "笔记", "思考", "复盘", "访谈", "终身成长", "人生", "感悟", "日记", "总结"]),
]


def _cats(conn):
    return [dict(r) for r in conn.execute("SELECT id,name,description FROM categories ORDER BY COALESCE(sort,0), id").fetchall()]


def _pick_rule(text):
    best, score = "", 0
    for name, kws in _RULE_CATS:
        s = sum(1 for k in kws if k.lower() in text.lower())
        if s > score:
            score, best = s, name
    return best if score >= 2 else ""


def _json_array(out):
    """取模型返回的 JSON 数组（llm._extract_json 只认对象）。"""
    if not out:
        return None
    s = out.strip()
    if "```" in s:
        s = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", s.strip()).strip()
    a, b = s.find("["), s.rfind("]")
    if a < 0 or b <= a:
        return None
    for cand in (s[a:b + 1], s[a:b + 1].replace("，", ",").replace("：", ":")):
        try:
            v = json.loads(cand)
            if isinstance(v, list):
                return v
        except Exception:
            continue
    return None


def _call(cfg, batch, cats):
    lines = []
    for e in batch:
        t = (e["title"] or "").strip()[:60]
        sm = (e["summary"] or "").strip()[0:70]
        lines.append("#%d %s%s" % (e["id"], t, (" ｜" + sm) if sm else ""))
    cat_lines = "\n".join("- %s：%s" % (c["name"], (c["description"] or "") or c["name"]) for c in cats)
    prompt = (
        "下面是文本库里的文章（#id 标题 ｜摘要）。请把每篇归到下面 6 个分类之一。\n"
        "分类：\n%s\n\n"
        "规则：按内容主题归，不要按出现频率；确实分辨不清的归「待整理」。"
        "只输出 JSON 数组，每项 {\"id\":数字,\"cat\":\"分类名\"}，不要遗漏，不要解释。\n\n文章：\n%s"
        % (cat_lines, "\n".join(lines)))
    out = llm.chat(cfg, [{"role": "system", "content": CLASSIFY_SYS}, {"role": "user", "content": prompt}],
                   max_tokens=1200, temperature=0.2)
    data = _json_array(out) if out else None
    if not isinstance(data, list):
        return {}
    res = {}
    for x in data:
        if isinstance(x, dict) and x.get("id") is not None and x.get("cat"):
            res[int(x["id"])] = str(x["cat"]).strip()
    return res


def classify_entries(conn, batch_size=24, use_ai=True, progress=None, limit=0, dry_run=False):
    """给所有 category_id 为空的原文条目归类。返回统计。"""
    cfg = db.get_settings(conn)
    cats = _cats(conn)
    by_name = {c["name"]: c["id"] for c in cats}
    rows = conn.execute(
        "SELECT id,title,summary,word_count FROM entries WHERE status='active' AND is_derived=0 "
        "AND (category_id IS NULL OR category_id='') ORDER BY id").fetchall()
    if limit:
        rows = rows[:limit]
    total = len(rows)
    res = {"total": total, "updated": 0, "unchanged": 0, "failed": 0, "mode": "ai" if (use_ai and llm.is_configured(cfg)) else "rule"}
    if not total:
        return res
    if not (use_ai and llm.is_configured(cfg)):
        res["mode"] = "rule"
        for e in rows:
            cname = _pick_rule((e["title"] or "") + " " + (e["summary"] or ""))
            if cname and cname in by_name:
                if not dry_run:
                    conn.execute("UPDATE entries SET category_id=? WHERE id=?", (by_name[cname], e["id"]))
                res["updated"] += 1
            else:
                res["unchanged"] += 1
        if not dry_run:
            conn.commit()
        return res
    for i in range(0, total, batch_size):
        batch = rows[i:i + batch_size]
        mapping = {}
        for attempt in range(2):
            try:
                mapping = _call(cfg, batch, cats)
            except Exception as ex:  # noqa: BLE001
                print("[categorize] batch 失败:", ex)
                mapping = {}
            if mapping:
                break
        for e in batch:
            cname = mapping.get(e["id"], "")
            if not cname:
                cname = _pick_rule((e["title"] or "") + " " + (e["summary"] or ""))
            if cname in by_name and cname != "待整理":
                if not dry_run:
                    conn.execute("UPDATE entries SET category_id=? WHERE id=?", (by_name[cname], e["id"]))
                res["updated"] += 1
            else:
                res["unchanged"] += 1
        if not dry_run:
            conn.commit()
        if progress:
            try:
                progress({"done": min(total, i + batch_size), "total": total})
            except Exception:
                pass
    return res
