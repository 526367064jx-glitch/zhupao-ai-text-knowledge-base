#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识树引擎（KnowTree · v1.24）

目标（对应用户需求）：
- 把每一篇文档「穿透」成若干条**原子知识点**：每条含标题 / 一句话主张(thesis) /
  穿透解析(body) / 原文证据(evidence) / 标签 / 重要度。
- 知识点按「领域 → 主题 → 知识点」三层挂到知识树上，多个来源的同类知识自动并到同一主题，
  于是每个主题天然带了「文章范围」（它来自哪些文档）。
- 提供三级浏览数据：
    1. 总览：领域 / 主题 / 知识点计数与分布；
    2. 某主题/知识点的「具体知识内容」；
    3. 某个知识点的「知识脉络」（父路径 + 同主题兄弟 + 标签相关知识点）与「文章范围」（来源文章清单）。
- 主题可再「综合」成一段融合多来源观点的知识脉络（synthesis）+ 可发散的问题，缓存复用。

设计沿用现有工程约定：纯标准库；LLM 未配置/失败时回落离线抽取，保证永远可用；
所有写入只新增 kt_* 表，绝不改动 entries 母本。
"""
import os
import re
import json
import difflib
import threading
import datetime
import hashlib

import db
import llm

# 串行化所有知识点写入：同一 entry 的派生/重采/后台穿透可能来自不同请求线程，
# 用一个进程级写锁避免「先删后写」互相 purge/insert 打架。
_WRITE_LOCK = threading.Lock()

# ------------------------------------------------------------------ 建表
KT_DDL = """
CREATE TABLE IF NOT EXISTS kt_docs (
  entry_id INTEGER PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '',
  domain TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',
  takeaways TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'pending',
  point_count INTEGER NOT NULL DEFAULT 0,
  model TEXT NOT NULL DEFAULT '',
  error TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kt_points (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uid TEXT UNIQUE NOT NULL,
  entry_id INTEGER NOT NULL DEFAULT 0,
  domain TEXT NOT NULL DEFAULT '',
  topic TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  thesis TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL DEFAULT '',
  evidence TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]',
  questions TEXT NOT NULL DEFAULT '[]',
  importance INTEGER NOT NULL DEFAULT 3,
  source_count INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'active',
  mode TEXT NOT NULL DEFAULT 'ai',
  sort INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kt_sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  point_id INTEGER NOT NULL,
  entry_id INTEGER NOT NULL,
  quote TEXT NOT NULL DEFAULT '',
  weight REAL NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  UNIQUE(point_id, entry_id)
);

CREATE TABLE IF NOT EXISTS kt_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  src_id INTEGER NOT NULL,
  dst_id INTEGER NOT NULL,
  relation TEXT NOT NULL DEFAULT 'related',
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kt_topic_synth (
  domain TEXT NOT NULL,
  topic TEXT NOT NULL,
  synthesis TEXT NOT NULL DEFAULT '',
  questions TEXT NOT NULL DEFAULT '[]',
  model TEXT NOT NULL DEFAULT '',
  point_count INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(domain, topic)
);

CREATE TABLE IF NOT EXISTS kt_branches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  domain TEXT NOT NULL,
  topic TEXT NOT NULL,
  color TEXT NOT NULL DEFAULT '',
  is_custom INTEGER NOT NULL DEFAULT 0,
  sort INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(domain, topic)
);

CREATE INDEX IF NOT EXISTS idx_kt_points_dom ON kt_points(domain, topic);
CREATE INDEX IF NOT EXISTS idx_kt_points_entry ON kt_points(entry_id);
CREATE INDEX IF NOT EXISTS idx_kt_sources_point ON kt_sources(point_id);
CREATE INDEX IF NOT EXISTS idx_kt_sources_entry ON kt_sources(entry_id);
"""

_ENSURED = False
_ensure_lock = threading.Lock()


def ensure(conn):
    global _ENSURED
    with _ensure_lock:
        if _ENSURED:
            return
        conn.executescript(KT_DDL)
        # 迁移：给 kt_docs 增加 doc_hash（原文内容指纹），用于「增量记忆」——只重拆新增/改动文档。
        cols = [r[1] for r in conn.execute("PRAGMA table_info(kt_docs)").fetchall()]
        if "doc_hash" not in cols:
            conn.execute("ALTER TABLE kt_docs ADD COLUMN doc_hash TEXT NOT NULL DEFAULT ''")
            # 回填已有 done 文档的 doc_hash，升级后不会把整库当成"已改动"重拆一遍。
            rows = conn.execute(
                "SELECT d.entry_id AS eid,e.title AS title,e.content AS content FROM kt_docs d "
                "JOIN entries e ON e.id=d.entry_id WHERE d.status='done'").fetchall()
            for r in rows:
                conn.execute("UPDATE kt_docs SET doc_hash=? WHERE entry_id=?",
                             (_content_hash({"title": r["title"], "content": r["content"]}), r["eid"]))
        conn.commit()
        _ENSURED = True


def now():
    return db.now_iso()


def _content_hash(entry):
    """原文内容指纹（标题+正文的 sha1），用于判断文档是否改动、能否复用已有知识点。"""
    t = (entry.get("title") or "") + "\n" + (entry.get("content") or "")
    return hashlib.sha1(t.encode("utf-8", "ignore")).hexdigest()


# ------------------------------------------------------------------ 文本准备
def _clip(text, limit=10000):
    t = (text or "").strip()
    if len(t) <= limit:
        return t
    head = int(limit * 0.72)
    tail = limit - head - 10
    return t[:head] + "\n……（略）……\n" + t[-tail:]


def _existing_domains(conn, limit=24):
    rows = conn.execute(
        "SELECT domain, COUNT(*) c FROM kt_points WHERE status='active' AND domain<>'' "
        "GROUP BY domain ORDER BY c DESC LIMIT ?", (limit,)).fetchall()
    return [r["domain"] for r in rows]


def _existing_topics(conn, limit=60):
    rows = conn.execute(
        "SELECT topic, COUNT(*) c FROM kt_points WHERE status='active' AND topic<>'' "
        "GROUP BY topic ORDER BY c DESC LIMIT ?", (limit,)).fetchall()
    return [r["topic"] for r in rows]


ANALYZE_SYS = "你是知识炼金术士，只输出合法 JSON，不解释。你把长文拆成可复用、可迁移的原子知识。"


def _build_prompt(entry, domains, topics=None):
    title = entry.get("title") or "未命名"
    content = _clip(entry.get("content") or "")
    dom_hint = ("可优先复用这些已有领域（若确实契合）：" + "、".join(domains)) if domains else ""
    topic_hint = ("可优先复用这些已有主题（同一主题的知识点会被并到一起）：" + "、".join(topics)) if topics else ""
    return f"""阅读下面这篇文章，把它穿透拆解成若干【原子知识点】。

要求：
1. 每条知识点是一个独立可复用、可迁移的洞见（不是章节标题、不是复述原文）。
2. thesis 是一句话结论（≤40字，有判断力，不要空话）。
3. body 是穿透解析（80~160字）：这知识讲什么 / 为什么成立 / 怎么用 / 边界或反例。
4. evidence 是支撑它的原文摘录（尽量原样截取 1~3 句，不要改写、不要编造；找不到就给空串）。
5. domain 是所属大领域（4~10字，宏观、稳定，如「认知方法」「商业增长」「内容创作」「AI 应用」「工程实践」「叙事写作」等）；{dom_hint}
6. topic 是该领域下的主题（3~8字，用于聚类；同一主题的知识点会被并到一起）。{topic_hint}
   注意：一篇文章可能同时包含多个领域的内容（如既有思维模型、又有商业洞察），此时不同知识点应给出各自的 domain，不必强行统一。
7. importance 取 1~5，整数，越核心越高。
8. questions 给 1~3 个可以继续深挖/发散的问题。
9. 文章短则 1~3 条知识点，长文最多 8 条；宁缺毋滥，抓真正有价值的知识。
10. 另外给整篇文章一句穿透级 summary（≤120字，提炼真判断，不是复述）与 2~4 条 takeaways（关键结论，各≤30字）。

只输出 JSON：
{{"domain":"","summary":"","takeaways":[""],"points":[{{"domain":"","title":"","topic":"","thesis":"","body":"","evidence":"","tags":[""],"importance":3,"questions":[""]}}]}}

标题：{title}
正文：
{content}"""


def _norm_points(data, entry):
    """把 LLM/离线输出归一化成 (doc_domain, summary, takeaways, [point...])。"""
    if not isinstance(data, dict):
        return "", "", [], []
    domain = re.sub(r"\s+", "", str(data.get("domain") or ""))[:16]
    summary = str(data.get("summary") or "").strip()[:400]
    takeaways = [str(x).strip()[:80] for x in (data.get("takeaways") or []) if str(x).strip()][:6]
    pts = []
    for p in (data.get("points") or [])[:10]:
        if not isinstance(p, dict):
            continue
        title = str(p.get("title") or "").strip()[:60]
        if not title:
            continue
        try:
            imp = int(p.get("importance") or 3)
        except Exception:
            imp = 3
        imp = max(1, min(5, imp))
        pts.append({
            "domain": re.sub(r"\s+", "", str(p.get("domain") or ""))[:16],
            "title": title,
            "topic": re.sub(r"\s+", "", str(p.get("topic") or "综合"))[:24] or "综合",
            "thesis": str(p.get("thesis") or "").strip()[:200],
            "body": str(p.get("body") or "").strip()[:1200],
            "evidence": str(p.get("evidence") or "").strip()[:800],
            "tags": [str(t).strip()[:16] for t in (p.get("tags") or []) if str(t).strip()][:8],
            "importance": imp,
            "questions": [str(q).strip()[:120] for q in (p.get("questions") or []) if str(q).strip()][:4],
        })
    return domain, summary, takeaways, pts


def _offline_points(entry):
    """无 LLM 时的离线兜底：按句子粗切，取前几条作为知识点。"""
    text = re.sub(r"\s+", " ", entry.get("content") or "").strip()
    title = entry.get("title") or "未命名"
    sents = [s.strip() for s in re.split(r"[。！？!?；;\n]+", text) if len(s.strip()) >= 12]
    if not sents:
        return "", text[:120], [], []
    summary = " ".join(sents[:2])[:120]
    pts = []
    for s in sents[:4]:
        pts.append({
            "title": s[:24],
            "topic": "待归档",
            "thesis": s[:80],
            "body": s[:200],
            "evidence": s[:200],
            "tags": [],
            "importance": 3,
            "questions": [],
        })
    return "未分类", summary, sents[:3], pts


# ------------------------------------------------------------------ 单篇穿透
def _extract(entry, cfg, domains, topics, use_ai=True):
    """纯 LLM/离线抽取，不碰数据库（可并发）。返回 (mode, doc_domain, summary, takeaways, pts)。"""
    data = None
    mode = "offline"
    if use_ai and llm.is_configured(cfg):
        try:
            out = llm.chat(cfg, [
                {"role": "system", "content": ANALYZE_SYS},
                {"role": "user", "content": _build_prompt(entry, domains or [], topics or [])},
            ], max_tokens=7000, temperature=0.4)
            data = llm._extract_json(out) if out else None
            if data and isinstance(data.get("points"), list) and data["points"]:
                mode = "ai"
        except Exception as e:  # noqa: BLE001
            print("[knowtree] LLM 抽取失败，回落离线:", e)
            data = None
    if not data:
        doc_domain, summary, takeaways, pts = _offline_points(entry)
    else:
        doc_domain, summary, takeaways, pts = _norm_points(data, entry)
    return mode, doc_domain, summary, takeaways, pts


def _write_doc(conn, entry, cfg, mode, doc_domain, summary, takeaways, pts):
    """把一篇的抽取结果写入 kt_docs / kt_points / kt_sources（调用方负责加锁串行化）。"""
    ensure(conn)
    eid = entry["id"]
    title = entry.get("title") or "未命名"
    ts = now()
    touched = []
    n = 0
    # 「删旧点 + 写新点 + 写 kt_docs」必须原子：先删后写若中途失败，不能把旧点也弄丢。
    with _WRITE_LOCK:
        try:
            _purge_entry_points(conn, eid, do_commit=False)
            for i, p in enumerate(pts):
                dom = (p.get("domain") or "").strip() or doc_domain or "未分类"
                if dom in ("", "未分类"):
                    dom, _gt = _guess_domain_topic((p.get("title") or "") + " " + (p.get("thesis") or ""))
                dup = _bucket_dup(conn, dom, p["topic"], p["title"], p["thesis"], exclude_eid=eid)
                if dup is not None:
                    # 跨文档重复：不再新建知识点，只把本文档作为「又一来源」并入已有知识点
                    conn.execute(
                        "INSERT OR IGNORE INTO kt_sources(point_id,entry_id,quote,weight,created_at) VALUES(?,?,?,1,?)",
                        (dup["id"], eid, p["evidence"], ts))
                    touched.append(dup["id"])
                    n += 1
                    continue
                uid = "kt-%s-%d" % (eid, i)
                cur = conn.execute(
                    """INSERT INTO kt_points(uid,entry_id,domain,topic,title,thesis,body,evidence,tags,questions,
                         importance,source_count,status,mode,sort,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,1,'active',?,?,?,?)""",
                    (uid, eid, dom, p["topic"], p["title"], p["thesis"], p["body"], p["evidence"],
                     json.dumps(p["tags"], ensure_ascii=False), json.dumps(p["questions"], ensure_ascii=False),
                     p["importance"], mode, i, ts, ts))
                pid = cur.lastrowid
                conn.execute(
                    "INSERT OR IGNORE INTO kt_sources(point_id,entry_id,quote,weight,created_at) VALUES(?,?,?,1,?)",
                    (pid, eid, p["evidence"], ts))
                touched.append(pid)
                n += 1
            doc_hash = _content_hash(entry)
            conn.execute(
                """INSERT INTO kt_docs(entry_id,title,domain,summary,takeaways,status,point_count,model,error,doc_hash,updated_at)
                   VALUES(?,?,?,?,?,'done',?,?,'',?,?)
                   ON CONFLICT(entry_id) DO UPDATE SET title=excluded.title,domain=excluded.domain,
                     summary=excluded.summary,takeaways=excluded.takeaways,status='done',
                     point_count=excluded.point_count,model=excluded.model,error='',
                     doc_hash=excluded.doc_hash,updated_at=excluded.updated_at""",
                (eid, title, doc_domain, summary, json.dumps(takeaways, ensure_ascii=False), n,
                 cfg.get("llm", {}).get("model", "") if mode == "ai" else "offline", doc_hash, ts))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    rebuild_source_counts(conn, touched)
    return n


def decompose_entry(conn, entry, domains=None, use_ai=True, topics=None, force=False):
    """穿透单篇（同步）：LLM 抽取→归一化→写表。返回写入的知识点数。"""
    ensure(conn)
    # 派生文档（研究合成/思维风暴）本身是从已有知识点重组的成品，
    # 不应再被拆成碎片挂回知识树，否则会污染树。需要拆时显式传 use_ai=True 且 force=True。
    if entry.get("is_derived") and not force:
        return 0
    # 增量记忆：原文未改动且已拆过 → 直接复用已有知识点，不重复调用 LLM。
    if not force:
        row = conn.execute("SELECT status,doc_hash,point_count FROM kt_docs WHERE entry_id=?",
                           (entry["id"],)).fetchone()
        if row and row["status"] == "done" and (row["doc_hash"] or "") == _content_hash(entry):
            return row["point_count"]
    cfg = db.get_settings(conn)
    mode, doc_domain, summary, takeaways, pts = _extract(entry, cfg, domains, topics, use_ai)
    return _write_doc(conn, entry, cfg, mode, doc_domain, summary, takeaways, pts)


def _purge_entry_points(conn, eid, do_commit=True):
    ids = [r[0] for r in conn.execute("SELECT id FROM kt_points WHERE entry_id=? AND mode IN ('ai','offline')", (eid,))]
    if ids:
        q = ",".join("?" * len(ids))
        conn.execute("DELETE FROM kt_sources WHERE point_id IN (%s)" % q, ids)
        conn.execute("DELETE FROM kt_points WHERE id IN (%s)" % q, ids)
        if do_commit:
            conn.commit()


def rebuild_source_counts(conn, point_ids=None):
    """刷新知识点的来源计数（只更新本次涉及的 point，避免每次全表 O(N) 扫描）。"""
    if point_ids:
        ids = [int(x) for x in dict.fromkeys(point_ids)]
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            q = ",".join("?" * len(chunk))
            conn.execute(
                "UPDATE kt_points SET source_count = CAST((SELECT COUNT(*) FROM kt_sources s "
                "WHERE s.point_id=kt_points.id) AS INTEGER) WHERE id IN (%s)" % q, chunk)
    else:
        conn.execute(
            "UPDATE kt_points SET source_count = CAST((SELECT COUNT(*) FROM kt_sources s WHERE s.point_id=kt_points.id) AS INTEGER)")
    conn.commit()


# ------------------------------------------------------------------ 树 / 总览
def tree(conn):
    ensure(conn)
    meta = _branch_meta(conn)
    rows = conn.execute(
        "SELECT id,domain,topic,title,thesis,importance,source_count,tags "
        "FROM kt_points WHERE status='active' ORDER BY domain, topic, importance DESC, id").fetchall()
    doms = {}
    for r in rows:
        d = r["domain"] or "未分类"
        tp = r["topic"] or "综合"
        dm = doms.setdefault(d, {"domain": d, "point_count": 0, "topics": {}})
        tm = dm["topics"].setdefault(tp, {"topic": tp, "point_count": 0, "points": []})
        try:
            tags = json.loads(r["tags"] or "[]")
        except Exception:
            tags = []
        tm["points"].append({
            "id": r["id"], "title": r["title"], "thesis": r["thesis"],
            "importance": r["importance"], "source_count": r["source_count"], "tags": tags,
        })
        tm["point_count"] += 1
        dm["point_count"] += 1
    # 空的自定义分支也要出现在树上（挂到已有领域下；不新增领域）。
    for (bd, bt), m in meta.items():
        dm = doms.get(bd)
        if dm is None:
            continue
        tp = bt
        tm = dm["topics"].setdefault(tp, {"topic": tp, "point_count": 0, "points": []})
    for d in doms.values():
        for tp, tm in d["topics"].items():
            m = meta.get((d["domain"], tp))
            tm["color"] = (m["color"] if m else "") or ""
            tm["custom"] = bool(m["is_custom"]) if m else False
    out = []
    for d in sorted(doms.values(), key=lambda x: -x["point_count"]):
        topics = sorted(d["topics"].values(), key=lambda x: -x["point_count"])
        d["topic_count"] = len(topics)
        d["topics"] = topics
        out.append(d)
    return {"domains": out, "stats": stats(conn)}


def stats(conn):
    ensure(conn)
    g = lambda sql, a=(): conn.execute(sql, a).fetchone()[0]
    docs_total = g("SELECT COUNT(*) FROM entries WHERE status='active' AND is_derived=0 AND word_count>=40")
    docs_done = g("SELECT COUNT(*) FROM kt_docs WHERE status='done'")
    docs_changed = g("SELECT COUNT(*) FROM kt_docs d JOIN entries e ON e.id=d.entry_id "
                     "WHERE d.status='done' AND e.status='active' AND e.updated_at > d.updated_at")
    points = g("SELECT COUNT(*) FROM kt_points WHERE status='active'")
    domains = g("SELECT COUNT(DISTINCT domain) FROM kt_points WHERE status='active' AND domain<>''")
    topics = g("SELECT COUNT(*) FROM (SELECT DISTINCT domain,topic FROM kt_points WHERE status='active' "
               "UNION SELECT domain,topic FROM kt_branches b WHERE EXISTS "
               "(SELECT 1 FROM kt_points p WHERE p.status='active' AND p.domain=b.domain))")
    pending = max(0, docs_total - docs_done) + docs_changed
    unclassified = g("SELECT COUNT(*) FROM kt_points WHERE status='active' AND (domain IS NULL OR domain='' OR domain='未分类')")
    weak = g("SELECT COUNT(*) FROM kt_points WHERE status='active' AND (domain='综合归档' OR topic IN ('待细分','其他'))")
    topics_multi = g("SELECT COUNT(*) FROM (SELECT 1 FROM kt_points WHERE status='active' "
                     "GROUP BY domain,topic HAVING COUNT(*)>=3)")
    synth_topics = g("SELECT COUNT(*) FROM (SELECT s.domain,s.topic FROM kt_topic_synth s "
                     "JOIN kt_points p ON p.status='active' AND p.domain=s.domain AND p.topic=s.topic "
                     "GROUP BY s.domain,s.topic HAVING COUNT(*)>=3)")
    return {
        "docs_total": docs_total, "docs_done": docs_done, "docs_changed": docs_changed, "docs_pending": pending,
        "points": points, "domains": domains, "topics": topics,
        "unclassified": unclassified, "weak": weak,
        "topics_multi": topics_multi, "synth_topics": synth_topics,
        "synth_pending": max(0, topics_multi - synth_topics),
    }


# ------------------------------------------------------------------ 领域 / 主题 / 点
def _cat_name(conn, cid):
    if not cid:
        return "未分类"
    r = conn.execute("SELECT name FROM categories WHERE id=?", (cid,)).fetchone()
    return r["name"] if r else "未分类"


def _domain_sources(conn, domain, limit=200):
    """某领域下所有知识点来自的原文文件（去重），供“分类→文件→内容”跳转。"""
    rows = conn.execute(
        "SELECT DISTINCT e.id, e.title, e.category_id, e.word_count FROM kt_sources s "
        "JOIN entries e ON e.id=s.entry_id JOIN kt_points p ON p.id=s.point_id "
        "WHERE p.status='active' AND p.domain=? ORDER BY e.id LIMIT ?", (domain, limit)).fetchall()
    return [{"entry_id": r["id"], "title": r["title"],
             "category_name": _cat_name(conn, r["category_id"]), "word_count": r["word_count"]}
            for r in rows]


def domain_detail(conn, domain):
    ensure(conn)
    meta = _branch_meta(conn)
    rows = conn.execute(
        "SELECT topic, COUNT(*) c, COALESCE(SUM(importance),0) imp FROM kt_points "
        "WHERE status='active' AND domain=? GROUP BY topic ORDER BY c DESC, imp DESC", (domain,)).fetchall()
    topics = []
    for r in rows:
        first = conn.execute(
            "SELECT id,title FROM kt_points WHERE status='active' AND domain=? AND topic=? "
            "ORDER BY importance DESC, id LIMIT 1", (domain, r["topic"])).fetchone()
        src = conn.execute(
            "SELECT COUNT(DISTINCT s.entry_id) FROM kt_sources s JOIN kt_points p ON p.id=s.point_id "
            "WHERE p.status='active' AND p.domain=? AND p.topic=?", (domain, r["topic"])).fetchone()[0]
        topics.append({"topic": r["topic"], "point_count": r["c"], "source_count": src,
                       "lead_id": first["id"] if first else None,
                       "lead_title": first["title"] if first else ""})
    seen = set(t["topic"] for t in topics)
    has_domain = conn.execute("SELECT 1 FROM kt_points WHERE status='active' AND domain=? LIMIT 1",
                              (domain,)).fetchone()
    if has_domain:
        for (bd, bt), m in sorted(meta.items(), key=lambda kv: (kv[1]["sort"], kv[0][1])):
            if bd == domain and bt not in seen:
                topics.append({"topic": bt, "point_count": 0, "source_count": 0,
                               "lead_id": None, "lead_title": ""})
                seen.add(bt)
    for t in topics:
        m = meta.get((domain, t["topic"]))
        t["color"] = (m["color"] if m else "") or ""
        t["custom"] = bool(m["is_custom"]) if m else False
    topics.sort(key=lambda x: -x["point_count"])
    return {"domain": domain, "topics": topics,
            "point_count": sum(t["point_count"] for t in topics),
            "sources": _domain_sources(conn, domain)}


def topic_detail(conn, domain, topic):
    ensure(conn)
    rows = conn.execute(
        "SELECT id,title,thesis,body,evidence,tags,questions,importance,source_count,mode "
        "FROM kt_points WHERE status='active' AND domain=? AND topic=? "
        "ORDER BY importance DESC, id", (domain, topic)).fetchall()
    points = []
    for r in rows:
        points.append({
            "id": r["id"], "title": r["title"], "thesis": r["thesis"], "body": r["body"],
            "evidence": r["evidence"], "importance": r["importance"], "source_count": r["source_count"],
            "tags": json.loads(r["tags"] or "[]"), "questions": json.loads(r["questions"] or "[]"),
            "mode": r["mode"],
        })
    syn = conn.execute("SELECT synthesis,questions,updated_at FROM kt_topic_synth WHERE domain=? AND topic=?",
                       (domain, topic)).fetchone()
    source_rows = conn.execute(
        "SELECT DISTINCT s.entry_id, e.title, e.category_id, e.word_count FROM kt_sources s "
        "JOIN entries e ON e.id=s.entry_id JOIN kt_points p ON p.id=s.point_id "
        "WHERE p.status='active' AND p.domain=? AND p.topic=? ORDER BY e.id", (domain, topic)).fetchall()
    sources = [{"entry_id": r["entry_id"], "title": r["title"],
                "category_name": _cat_name(conn, r["category_id"]), "word_count": r["word_count"]}
               for r in source_rows]
    return {
        "domain": domain, "topic": topic, "points": points, "sources": sources,
        "synthesis": (json.loads(syn["synthesis"]) if syn and syn["synthesis"] else None),
        "synth_questions": (json.loads(syn["questions"] or "[]") if syn else []),
        "synth_updated_at": syn["updated_at"] if syn else "",
    }


def point_detail(conn, pid):
    ensure(conn)
    r = conn.execute(
        "SELECT id,entry_id,domain,topic,title,thesis,body,evidence,tags,questions,importance,"
        "source_count,mode,created_at FROM kt_points WHERE id=?", (pid,)).fetchone()
    if not r:
        return None
    point = {
        "id": r["id"], "entry_id": r["entry_id"], "domain": r["domain"], "topic": r["topic"], "title": r["title"],
        "thesis": r["thesis"], "body": r["body"], "evidence": r["evidence"],
        "tags": json.loads(r["tags"] or "[]"), "questions": json.loads(r["questions"] or "[]"),
        "importance": r["importance"], "source_count": r["source_count"], "mode": r["mode"],
        "created_at": r["created_at"],
    }
    # 同主题兄弟
    sib = conn.execute(
        "SELECT id,title,thesis,importance FROM kt_points WHERE status='active' AND domain=? AND topic=? "
        "AND id<>? ORDER BY importance DESC, id LIMIT 12", (point["domain"], point["topic"], pid)).fetchall()
    point["siblings"] = [dict(x) for x in sib]
    # 知识串联（跨文件、跨主题/跨领域，基于标签 + 主张关键词相似度）
    point["related"] = _related_points(conn, pid, point, limit=10)
    # 本文知识（同一篇原文被拆出的其他知识点，用于“一份文件含多类知识”的串联表达）
    point["doc_knowledge"] = _doc_points_brief(conn, r["entry_id"], exclude=pid) if r["entry_id"] else []
    # 文章范围
    srcs = conn.execute(
        "SELECT s.entry_id, s.quote, e.title, e.category_id, e.word_count, e.summary, e.created_at "
        "FROM kt_sources s JOIN entries e ON e.id=s.entry_id WHERE s.point_id=? ORDER BY e.id", (pid,)).fetchall()
    sources = []
    for s in srcs:
        sources.append({
            "entry_id": s["entry_id"], "title": s["title"], "quote": s["quote"],
            "category_name": _cat_name(conn, s["category_id"]), "word_count": s["word_count"],
            "summary": (s["summary"] or "")[:160], "created_at": s["created_at"],
        })
    point["sources"] = sources
    # 主题级知识脉络（第三层：点进来就能看到这个主题的整体脉络）
    syn = conn.execute("SELECT synthesis,questions,updated_at FROM kt_topic_synth WHERE domain=? AND topic=?",
                       (point["domain"], point["topic"])).fetchone()
    point["topic_synthesis"] = json.loads(syn["synthesis"]) if syn and syn["synthesis"] else ""
    point["topic_questions"] = json.loads(syn["questions"] or "[]") if syn else []
    point["topic_synth_at"] = syn["updated_at"] if syn else ""
    point["topic_point_count"] = conn.execute(
        "SELECT COUNT(*) FROM kt_points WHERE status='active' AND domain=? AND topic=?",
        (point["domain"], point["topic"])).fetchone()[0]
    # 原文定位（知识轮盘 v2）：在原文里找到证据引文所在段落，供正文阅读层高亮。
    # 全库抽样显示 ASR 转写文本常与引文有错字/空白差异，因此先归一化精确匹配，失败再做模糊定位。
    readings = []
    for s in sources:
        quote = (s.get("quote") or "").strip() or (point.get("evidence") or "").strip()
        loc = locate_quote(conn, s["entry_id"], quote)
        s["reading"] = loc
        if loc:
            readings.append(dict(loc, entry_id=s["entry_id"], title=s["title"]))
    point["readings"] = readings
    return point


# ------------------------------------------------------------------ 知识轮盘 v2：分支管理 / 连线 / 搜索 / 原文定位
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_TS_PREFIX = re.compile(
    r"^[ \t]*\[?\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s*(?:-->|->|→|–|-)\s*"
    r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\]?[ \t]*", re.M)


def _branch_meta(conn):
    """分支元数据：{(domain,topic): {color,is_custom,sort,...}}。"""
    try:
        rows = conn.execute("SELECT id,domain,topic,color,is_custom,sort,created_at,updated_at "
                            "FROM kt_branches").fetchall()
    except Exception:
        rows = []
    return {(r["domain"], r["topic"]): dict(r) for r in rows}


def _norm_topic(topic):
    t = re.sub(r"\s+", " ", (topic or "")).strip()
    if not t:
        raise ValueError("分支名称不能为空")
    if len(t) > 24:
        raise ValueError("分支名称最多 24 个字")
    return t


def _clean_color(color):
    c = (color or "").strip()
    if c and not _HEX_COLOR.match(c):
        raise ValueError("颜色需为 #RRGGBB 形式")
    return c.lower()


def _branch_exists(conn, domain, topic):
    if not domain or not topic:
        return False
    a = conn.execute("SELECT 1 FROM kt_points WHERE status='active' AND domain=? AND topic=? LIMIT 1",
                     (domain, topic)).fetchone()
    if a:
        return True
    return conn.execute("SELECT 1 FROM kt_branches WHERE domain=? AND topic=? LIMIT 1",
                        (domain, topic)).fetchone() is not None


def create_branch(conn, domain, topic, color=""):
    """在已有领域下新建一个分支（可空，后续把知识点移进来）。"""
    ensure(conn)
    domain = (domain or "").strip()
    topic = _norm_topic(topic)
    color = _clean_color(color)
    with _WRITE_LOCK:
        if not conn.execute("SELECT 1 FROM kt_points WHERE status='active' AND domain=? LIMIT 1",
                            (domain,)).fetchone():
            raise ValueError("领域不存在，不能在它下面新建分支")
        if _branch_exists(conn, domain, topic):
            raise ValueError("该领域下已有同名分支")
        ts = now()
        cur = conn.execute(
            "INSERT INTO kt_branches(domain,topic,color,is_custom,sort,created_at,updated_at) "
            "VALUES(?,?,?,1,0,?,?)", (domain, topic, color, ts, ts))
        conn.commit()
        return {"ok": True, "id": cur.lastrowid, "domain": domain, "topic": topic,
                "color": color, "custom": True, "point_count": 0}


def update_branch(conn, domain, topic, new_topic=None, color=None):
    """改分支颜色 / 改名（改名会连带该分支全部知识点与主题综合缓存）。"""
    ensure(conn)
    domain = (domain or "").strip()
    topic = (topic or "").strip()
    nt = _norm_topic(new_topic) if new_topic is not None else None
    col = _clean_color(color) if color is not None else None
    with _WRITE_LOCK:
        if not _branch_exists(conn, domain, topic):
            raise ValueError("分支不存在")
        meta = _branch_meta(conn)
        renaming = bool(nt and nt != topic)
        ts = now()
        if renaming:
            if _branch_exists(conn, domain, nt):
                raise ValueError("目标分支已存在，不能重名")
            conn.execute("UPDATE kt_points SET topic=?, updated_at=? "
                         "WHERE status='active' AND domain=? AND topic=?", (nt, ts, domain, topic))
            conn.execute("UPDATE kt_topic_synth SET topic=? WHERE domain=? AND topic=?", (nt, domain, topic))
        target_topic = nt if renaming else topic
        src_meta = meta.get((domain, topic))
        tgt_meta = meta.get((domain, target_topic))
        if renaming:
            if src_meta and not tgt_meta:
                # 连同用户设置的颜色/自定义标记一起搬到新名字
                if col is not None:
                    conn.execute("UPDATE kt_branches SET topic=?, color=?, updated_at=? "
                                 "WHERE domain=? AND topic=?", (target_topic, col, ts, domain, topic))
                else:
                    conn.execute("UPDATE kt_branches SET topic=?, updated_at=? "
                                 "WHERE domain=? AND topic=?", (target_topic, ts, domain, topic))
            elif src_meta and tgt_meta:
                conn.execute("DELETE FROM kt_branches WHERE domain=? AND topic=?", (domain, topic))
                if col is not None:
                    conn.execute("UPDATE kt_branches SET color=?, updated_at=? WHERE domain=? AND topic=?",
                                 (col, ts, domain, target_topic))
            elif not src_meta and tgt_meta:
                if col is not None:
                    conn.execute("UPDATE kt_branches SET color=?, updated_at=? WHERE domain=? AND topic=?",
                                 (col, ts, domain, target_topic))
            else:
                conn.execute(
                    "INSERT INTO kt_branches(domain,topic,color,is_custom,sort,created_at,updated_at) "
                    "VALUES(?,?,?,0,0,?,?)", (domain, target_topic, col or "", ts, ts))
        elif col is not None:
            if tgt_meta:
                conn.execute("UPDATE kt_branches SET color=?, updated_at=? WHERE domain=? AND topic=?",
                             (col, ts, domain, target_topic))
            else:
                conn.execute(
                    "INSERT INTO kt_branches(domain,topic,color,is_custom,sort,created_at,updated_at) "
                    "VALUES(?,?,?,0,0,?,?)", (domain, target_topic, col, ts, ts))
        conn.commit()
        return {"ok": True, "domain": domain, "topic": target_topic,
                "renamed": renaming, "old_topic": topic}


def delete_branch(conn, domain, topic):
    """删除一个空的自定义分支（有知识点的分支必须先移走/合并）。"""
    ensure(conn)
    domain = (domain or "").strip()
    topic = (topic or "").strip()
    with _WRITE_LOCK:
        n = conn.execute("SELECT COUNT(*) FROM kt_points WHERE status='active' AND domain=? AND topic=?",
                         (domain, topic)).fetchone()[0]
        if n:
            raise ValueError("分支里还有 %d 个知识点，先把它们移到其他分支再删除" % n)
        if not conn.execute("SELECT 1 FROM kt_branches WHERE domain=? AND topic=?", (domain, topic)).fetchone():
            raise ValueError("分支不存在")
        conn.execute("DELETE FROM kt_branches WHERE domain=? AND topic=?", (domain, topic))
        conn.execute("DELETE FROM kt_topic_synth WHERE domain=? AND topic=?", (domain, topic))
        conn.commit()
        return {"ok": True}


def move_points(conn, ids, target_domain, target_topic):
    """把若干知识点移动到目标分支（分类/重组）。"""
    ensure(conn)
    target_domain = (target_domain or "").strip()
    target_topic = (target_topic or "").strip()
    if not isinstance(ids, list) or not ids:
        raise ValueError("请先选择要移动的知识点")
    clean = []
    for x in ids:
        try:
            clean.append(int(x))
        except Exception:
            raise ValueError("知识点 id 不合法")
    clean = list(dict.fromkeys(clean))
    if len(clean) > 2000:
        raise ValueError("一次最多移动 2000 个知识点")
    with _WRITE_LOCK:
        if not _branch_exists(conn, target_domain, target_topic):
            raise ValueError("目标分支不存在")
        q = ",".join("?" * len(clean))
        ts = now()
        cur = conn.execute(
            "UPDATE kt_points SET domain=?, topic=?, updated_at=? WHERE status='active' AND id IN (%s)" % q,
            tuple([target_domain, target_topic, ts] + clean))
        conn.commit()
        return {"ok": True, "moved": cur.rowcount, "domain": target_domain, "topic": target_topic}


def move_topic(conn, domain, topic, target_domain, target_topic):
    """整分支移动/改名：把 domain/topic 下所有知识点改挂到 target_domain/target_topic。"""
    ensure(conn)
    domain = (domain or "").strip()
    topic = (topic or "").strip()
    target_domain = (target_domain or "").strip()
    target_topic = (target_topic or "").strip()
    if (domain, topic) == (target_domain, target_topic):
        raise ValueError("源分支与目标分支相同")
    with _WRITE_LOCK:
        n = conn.execute("SELECT COUNT(*) FROM kt_points WHERE status='active' AND domain=? AND topic=?",
                         (domain, topic)).fetchone()[0]
        if not n:
            raise ValueError("源分支不存在或为空")
        meta = _branch_meta(conn)
        sm = meta.get((domain, topic))
        created_target = not _branch_exists(conn, target_domain, target_topic)
        if created_target:
            # 整支改名到当前不存在的分支：目标领域必须已有知识，自动创建目标分支元数据。
            if not conn.execute("SELECT 1 FROM kt_points WHERE status='active' AND domain=? LIMIT 1",
                                (target_domain,)).fetchone():
                raise ValueError("目标分支不存在，且目标领域没有任何知识")
            ts0 = now()
            conn.execute(
                "INSERT INTO kt_branches(domain,topic,color,is_custom,sort,created_at,updated_at) "
                "VALUES(?,?,?,1,0,?,?)",
                (target_domain, target_topic, (sm["color"] if sm else "") or "", ts0, ts0))
        target_before = conn.execute(
            "SELECT COUNT(*) FROM kt_points WHERE status='active' AND domain=? AND topic=?",
            (target_domain, target_topic)).fetchone()[0]
        target_syn = conn.execute("SELECT 1 FROM kt_topic_synth WHERE domain=? AND topic=?",
                                  (target_domain, target_topic)).fetchone()
        ts = now()
        conn.execute("UPDATE kt_points SET domain=?, topic=?, updated_at=? "
                     "WHERE status='active' AND domain=? AND topic=?",
                     (target_domain, target_topic, ts, domain, topic))
        # 主题综合缓存：并入已有分支后旧综述可能失真 → 删除重算；改名到空分支则沿用。
        if target_before == 0 and not target_syn:
            conn.execute("UPDATE kt_topic_synth SET domain=?, topic=? WHERE domain=? AND topic=?",
                         (target_domain, target_topic, domain, topic))
        else:
            conn.execute("DELETE FROM kt_topic_synth WHERE (domain=? AND topic=?) OR (domain=? AND topic=?)",
                         (domain, topic, target_domain, target_topic))
        tm = meta.get((target_domain, target_topic))
        if sm and not tm and not created_target:
            conn.execute("UPDATE kt_branches SET domain=?, topic=?, updated_at=? WHERE domain=? AND topic=?",
                         (target_domain, target_topic, ts, domain, topic))
        elif sm and (tm or created_target):
            conn.execute("DELETE FROM kt_branches WHERE domain=? AND topic=?", (domain, topic))
        conn.commit()
        return {"ok": True, "moved": n, "domain": target_domain, "topic": target_topic}


def _parse_tags(raw):
    try:
        v = json.loads(raw or "[]")
        return v if isinstance(v, list) else []
    except Exception:
        return []


def orbit_graph(conn):
    """知识轮盘 v2 的轻量图谱：领域 → 分支 + 同域分支连线 + 跨域连线。

    - 同域连线：两分支共享标签（每标签取较小 count，单标签封顶 4）+ 同一原文共现 ×2。
    - 跨域连线：领域间共享标签总量（min 计数）+ 同一篇原文跨域共现 ×2 + kt_links 显式关联。
    权重是启发式共现强度，不是因果或语义相似度概率。
    """
    ensure(conn)
    t = tree(conn)
    meta = _branch_meta(conn)
    rows = conn.execute("SELECT id,entry_id,domain,topic,tags FROM kt_points WHERE status='active'").fetchall()
    dom_of = {}
    entry_domains = {}
    tag_domains = {}
    dom_branch_tags = {}
    for r in rows:
        d = r["domain"] or "未分类"
        tp = r["topic"] or "综合"
        dom_of[r["id"]] = d
        entry_domains.setdefault(r["entry_id"], set()).add(d)
        tags = set(str(x) for x in _parse_tags(r["tags"]) if str(x))
        dbt = dom_branch_tags.setdefault(d, {})
        for tg in tags:
            tc = tag_domains.setdefault(tg, {})
            tc[d] = tc.get(d, 0) + 1
            bt = dbt.setdefault(tp, {})
            bt[tg] = bt.get(tg, 0) + 1
    # 跨域
    dlinks = {}
    for tg, tc in tag_domains.items():
        ds = sorted(tc)
        for i in range(len(ds)):
            for j in range(i + 1, len(ds)):
                k = (ds[i], ds[j])
                e = dlinks.setdefault(k, {"tag": 0, "doc": 0, "link": 0})
                e["tag"] += min(tc[ds[i]], tc[ds[j]])
    for eid, ds in entry_domains.items():
        if len(ds) > 1:
            ds = sorted(ds)
            for i in range(len(ds)):
                for j in range(i + 1, len(ds)):
                    k = (ds[i], ds[j])
                    e = dlinks.setdefault(k, {"tag": 0, "doc": 0, "link": 0})
                    e["doc"] += 1
    links_rows = conn.execute("SELECT src_id,dst_id FROM kt_links").fetchall()
    for lr in links_rows:
        da = dom_of.get(lr["src_id"])
        db_ = dom_of.get(lr["dst_id"])
        if da and db_ and da != db_:
            k = tuple(sorted((da, db_)))
            e = dlinks.setdefault(k, {"tag": 0, "doc": 0, "link": 0})
            e["link"] += 1
    domain_links = []
    for (a, b), v in dlinks.items():
        domain_links.append({"a": a, "b": b, "tag": v["tag"], "doc": v["doc"], "link": v["link"],
                             "w": v["tag"] + v["doc"] * 2 + v["link"] * 4})
    domain_links.sort(key=lambda x: -x["w"])
    # 同域分支连线
    domains_out = []
    for dm in t["domains"]:
        dname = dm["domain"]
        branches = []
        for tm in dm["topics"]:
            m = meta.get((dname, tm["topic"]))
            branches.append({
                "topic": tm["topic"], "point_count": tm["point_count"],
                "color": (m["color"] if m else "") or "",
                "custom": bool(m["is_custom"]) if m else False,
                "tags": list(set(tg for p in tm["points"] for tg in (p.get("tags") or [])))[:12],
            })
        dbt = dom_branch_tags.get(dname, {})
        blinks_map = {}
        tag_owner = {}
        for bi, b in enumerate(branches):
            for tg, _ in dbt.get(b["topic"], {}).items():
                tag_owner.setdefault(tg, []).append(bi)
        for tg, bis in tag_owner.items():
            if len(bis) < 2:
                continue
            tc = dbt
            counts = {}
            for bi in bis:
                counts[bi] = tc.get(branches[bi]["topic"], {}).get(tg, 0)
            for i in range(len(bis)):
                for j in range(i + 1, len(bis)):
                    a, b_ = bis[i], bis[j]
                    if a > b_:
                        a, b_ = b_, a
                    k = (a, b_)
                    blinks_map[k] = blinks_map.get(k, 0) + min(counts[bis[i]], counts[bis[j]], 4)
        # 同一篇原文的同域跨分支共现
        doc_branch = {}
        for r in rows:
            if (r["domain"] or "未分类") != dname:
                continue
            for bi, b in enumerate(branches):
                if b["topic"] == (r["topic"] or "综合"):
                    doc_branch.setdefault(r["entry_id"], set()).add(bi)
                    break
        for eid, s in doc_branch.items():
            if len(s) > 1 and len(s) <= 12:
                ss = sorted(s)
                for i in range(len(ss)):
                    for j in range(i + 1, len(ss)):
                        k = (ss[i], ss[j])
                        blinks_map[k] = blinks_map.get(k, 0) + 2
        blinks_map = {k: v for k, v in blinks_map.items() if v > 0}
        top_pairs = sorted(blinks_map.items(), key=lambda kv: (-kv[1], kv[0]))[:36]
        blinks = [{"a": branches[a]["topic"], "b": branches[b]["topic"], "w": w} for (a, b), w in top_pairs]
        domains_out.append({
            "domain": dname, "point_count": dm["point_count"], "topic_count": dm["topic_count"],
            "branches": branches, "links": blinks,
        })
    return {"domains": domains_out, "domain_links": domain_links,
            "stats": t["stats"], "built_at": now()}


def search_points(conn, q, domain="", topic="", limit=30, offset=0):
    """全库知识点搜索（标题 / 主张 / 穿透解析 / 标签 / 证据），供轮盘右上角搜索。"""
    ensure(conn)
    q = (q or "").strip()
    if not q:
        raise ValueError("请输入要搜索的关键词")
    try:
        limit = max(1, min(int(limit or 30), 100))
        offset = max(0, int(offset or 0))
    except Exception:
        raise ValueError("分页参数不合法")
    like = "%" + q + "%"
    where = ["p.status='active'",
             "(p.title LIKE ? OR p.thesis LIKE ? OR p.body LIKE ? OR p.tags LIKE ? OR p.evidence LIKE ? "
             "OR p.domain LIKE ? OR p.topic LIKE ?)"]
    args = [like] * 7
    if domain:
        where.append("p.domain=?")
        args.append(domain)
    if topic:
        where.append("p.topic=?")
        args.append(topic)
    w = " AND ".join(where)
    total = conn.execute("SELECT COUNT(*) FROM kt_points p WHERE " + w, args).fetchone()[0]
    rows = conn.execute(
        "SELECT p.id,p.entry_id,p.domain,p.topic,p.title,p.thesis,p.importance,p.source_count,p.tags "
        "FROM kt_points p WHERE " + w + " ORDER BY (CASE WHEN p.title LIKE ? THEN 0 ELSE 1 END), "
        "p.importance DESC, p.id DESC LIMIT ? OFFSET ?", args + [like, limit, offset]).fetchall()
    out = []
    for r in rows:
        out.append({"id": r["id"], "entry_id": r["entry_id"], "domain": r["domain"], "topic": r["topic"],
                    "title": r["title"], "thesis": r["thesis"], "importance": r["importance"],
                    "source_count": r["source_count"], "tags": _parse_tags(r["tags"])})
    return {"q": q, "total": total, "limit": limit, "offset": offset, "points": out}


def _match_norm(text):
    """匹配用归一化：只保留字母数字（含汉字），转小写。"""
    return "".join(ch.lower() for ch in (text or "") if ch.isalnum())


def _build_match_index(content):
    """把原文清洗为连续字符串，返回 (norm, idx_list)，idx_list[i] 是 norm[i] 在原文的下标。

    先去掉行首的 `[02:41.280 -> 02:42.520]` 时间戳，再丢掉空白/标点。
    """
    skipped = set()
    for m in _TS_PREFIX.finditer(content or ""):
        skipped.update(range(m.start(), m.end()))
    norm = []
    idxs = []
    for i, ch in enumerate(content or ""):
        if i in skipped or not ch.isalnum():
            continue
        norm.append(ch.lower())
        idxs.append(i)
    return "".join(norm), idxs


def locate_quote(conn, entry_id, quote, threshold=0.55):
    """在 entry 原文中定位证据引文。

    返回 {found, score, method, start, end, before, hit, after, quote} 或 None。
    先归一化精确匹配；失败时用引文锚点+局部 SequenceMatcher 模糊对齐（应对 ASR 错字），
    并对命中窗口给出相似度评分，低置信度不返回，避免把别处内容当证据。
    """
    q = (quote or "").strip()
    if not q or not entry_id:
        return None
    row = conn.execute("SELECT content FROM entries WHERE id=?", (entry_id,)).fetchone()
    if not row:
        return None
    content = row["content"] or ""
    norm, idxs = _build_match_index(content)
    qn = _match_norm(q)
    if len(qn) < 8 or not norm:
        return None
    pos = norm.find(qn)
    if pos >= 0:
        s = idxs[pos]
        e = idxs[pos + len(qn) - 1] + 1
        return _reading_payload(content, q, s, e, 1.0, "exact")
    # 模糊定位：用引文不同位置的短锚点在原文里找候选窗口
    L = len(qn)
    probe_len = min(12, max(6, L // 8))
    offsets = sorted(set([0, L // 4, L // 2, 3 * L // 4, max(0, L - probe_len)]))
    starts = []
    for off in offsets:
        probe = qn[off:off + probe_len]
        if len(probe) < 5:
            continue
        p = norm.find(probe)
        tries = 0
        while p >= 0 and tries < 3:
            starts.append(p - off)
            p = norm.find(probe, p + 1)
            tries += 1
    if not starts:
        return None
    best = None
    for st in starts:
        ws = max(0, st - 30)
        we = min(len(norm), st + L + 30)
        win = norm[ws:we]
        sm = difflib.SequenceMatcher(None, qn, win, autojunk=False)
        blocks = sm.get_matching_blocks()
        if not blocks:
            continue
        longest = max(blocks, key=lambda b: b.size)
        if longest.size < max(8, probe_len):
            continue
        cand_s = ws + longest.b - longest.a
        cand_s = max(0, cand_s)
        cand_e = min(len(norm), cand_s + L)
        seg = norm[cand_s:cand_e]
        ratio = difflib.SequenceMatcher(None, qn, seg, autojunk=False).ratio()
        if best is None or ratio > best[0]:
            best = (ratio, cand_s, cand_e)
    if not best:
        return None
    ratio, cand_s, cand_e = best
    # 允许少量窗口外溢，更贴近自然段落边界
    s = idxs[max(0, cand_s)]
    e = idxs[min(len(idxs) - 1, max(cand_s, cand_e - 1))] + 1
    if ratio < threshold:
        return {"found": False, "score": round(ratio, 2), "method": "fuzzy_low",
                "start": s, "end": e, "quote": q[:200]}
    return _reading_payload(content, q, s, e, ratio, "fuzzy")


def _reading_payload(content, quote, s, e, score, method):
    s = max(0, min(len(content), s))
    e = max(s, min(len(content), e))
    before = content[max(0, s - 170):s].strip()
    after = content[e:e + 230].strip()
    return {"found": True, "score": round(float(score), 2), "method": method,
            "start": s, "end": e, "before": before, "hit": content[s:e], "after": after,
            "quote": quote[:240], "char_count": len(content)}


def synth_topic(conn, domain, topic):
    """把一个主题下的多条知识点融合成一段「知识脉络」+ 发散问题，缓存复用。"""
    ensure(conn)
    rows = conn.execute(
        "SELECT title,thesis,body,evidence FROM kt_points WHERE status='active' AND domain=? AND topic=? "
        "ORDER BY importance DESC, id", (domain, topic)).fetchall()
    if not rows:
        return None
    cfg = db.get_settings(conn)
    if not llm.is_configured(cfg):
        return {"ok": False, "error": "LLM 未配置，无法综合"}
    body = "\n".join("- %s：%s" % (r["title"], r["thesis"]) for r in rows)
    prompt = (
        f"下面是来自多篇文档、归在同一主题「{domain} · {topic}」下的知识点。请把它们融合成一段"
        "有洞见的知识脉络，并给出可继续发散的问题。\n"
        "要求：1) synthesis 是 200~320 字的综述，指出这些知识点的共同内核、彼此关系（互补/递进/张力），"
        "以及能推出的更高层判断；2) questions 给 4~6 个真正能打开思路、可用于二次创作的发散问题；"
        "3) 只输出 JSON：{\"synthesis\":\"\",\"questions\":[\"\"]}。\n\n知识点：\n" + body[:6000]
    )
    out = llm.chat(cfg, [{"role": "system", "content": "你是知识综合编辑，只输出合法 JSON。"},
                         {"role": "user", "content": prompt}], max_tokens=3000, temperature=0.55)
    data = llm._extract_json(out) if out else None
    if not data or not data.get("synthesis"):
        return {"ok": False, "error": "生成失败，请重试"}
    syn = str(data["synthesis"]).strip()[:2000]
    qs = [str(q).strip()[:160] for q in (data.get("questions") or []) if str(q).strip()][:8]
    ts = now()
    conn.execute(
        """INSERT INTO kt_topic_synth(domain,topic,synthesis,questions,model,point_count,updated_at)
           VALUES(?,?,?,?,?,?,?)
           ON CONFLICT(domain,topic) DO UPDATE SET synthesis=excluded.synthesis,
             questions=excluded.questions,model=excluded.model,point_count=excluded.point_count,
             updated_at=excluded.updated_at""",
        (domain, topic, json.dumps(syn, ensure_ascii=False), json.dumps(qs, ensure_ascii=False),
         cfg.get("llm", {}).get("model", ""), len(rows), ts))
    conn.commit()
    return {"ok": True, "synthesis": syn, "questions": qs, "updated_at": ts}


# ------------------------------------------------------------------ 批量主题脉络（后台）
_SYNTH = {"running": False, "total": 0, "done": 0, "ok_count": 0, "failed": 0,
          "current": "", "errors": [], "started_at": "", "finished_at": ""}
_synth_store_lock = threading.Lock()


def synth_pending(conn, min_points=3, refresh=False):
    """列出还需要生成「知识脉络」的主题，按知识点数量从多到少。"""
    ensure(conn)
    rows = conn.execute(
        "SELECT domain, topic, COUNT(*) n FROM kt_points WHERE status='active' "
        "GROUP BY domain, topic HAVING n>=? ORDER BY n DESC", (int(min_points),)).fetchall()
    have = {(r["domain"], r["topic"]) for r in
            conn.execute("SELECT domain, topic FROM kt_topic_synth").fetchall()}
    out = []
    for r in rows:
        key = (r["domain"], r["topic"])
        if refresh or key not in have:
            out.append({"domain": r["domain"], "topic": r["topic"], "points": r["n"]})
    return out


def synth_batch_start(min_points=3, limit=None, workers=3, refresh=False):
    """后台批量把每个主题的知识点融合成知识脉络 + 发散问题。"""
    if _SYNTH["running"]:
        return {"ok": False, "error": "已有主题脉络任务在跑", "progress": _SYNTH}
    c = db.get_conn()
    try:
        cfg = db.get_settings(c)
        if not llm.is_configured(cfg):
            return {"ok": False, "error": "LLM 未配置，无法综合"}
        tasks = synth_pending(c, min_points, refresh)
    finally:
        c.close()
    if limit:
        tasks = tasks[:int(limit)]
    if not tasks:
        return {"ok": False, "error": "没有需要生成脉络的主题（可能已全部完成）"}
    _SYNTH.update({"running": True, "total": len(tasks), "done": 0, "ok_count": 0,
                   "failed": 0, "current": "", "errors": [], "started_at": now(),
                   "finished_at": ""})
    threading.Thread(target=_synth_worker, args=(tasks, workers), daemon=True).start()
    return {"ok": True, "total": len(tasks), "progress": _SYNTH}


def _synth_worker(tasks, workers=3):
    """每个主题一路并发，LLM 调用在各自连接上完成；状态写入用锁串行。"""
    lock = threading.Lock()

    def work(t):
        if not _SYNTH["running"]:
            return
        label = "%s · %s" % (t["domain"], t["topic"])
        with lock:
            _SYNTH["current"] = label[:60]
        conn2 = None
        try:
            conn2 = db.get_conn()
            r = synth_topic(conn2, t["domain"], t["topic"]) or {}
            with lock:
                if r.get("ok"):
                    _SYNTH["ok_count"] += 1
                else:
                    _SYNTH["failed"] += 1
                    if len(_SYNTH["errors"]) < 40:
                        _SYNTH["errors"].append("%s：%s" % (label[:40], r.get("error") or "生成失败"))
        except Exception as e:  # noqa: BLE001
            with lock:
                _SYNTH["failed"] += 1
                if len(_SYNTH["errors"]) < 40:
                    _SYNTH["errors"].append("%s：%s: %s" % (label[:40], type(e).__name__, e))
        finally:
            if conn2 is not None:
                try:
                    conn2.close()
                except Exception:
                    pass
            with lock:
                _SYNTH["done"] += 1

    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=max(1, int(workers or 1))) as ex:
            list(ex.map(work, tasks))
    finally:
        _SYNTH.update({"running": False, "current": "", "finished_at": now()})


def synth_status():
    return dict(_SYNTH)


def synth_stop():
    _SYNTH["running"] = False
    return {"ok": True}


# ------------------------------------------------------------------ 批量穿透（后台）
_BUILD = {"running": False, "total": 0, "done": 0, "points": 0, "current": "", "errors": [], "started_at": "", "finished_at": ""}
_build_lock = threading.Lock()


def pending_entries(conn, limit=None):
    ensure(conn)
    # 增量记忆：只挑「新增」或「内容已改动」的文档；已拆过且原文未变的直接复用，不重拆。
    sql = ("SELECT e.id,e.title,e.content,d.status AS d_status,d.doc_hash AS d_hash "
           "FROM entries e LEFT JOIN kt_docs d ON d.entry_id=e.id "
           "WHERE e.status='active' AND e.is_derived=0 AND e.word_count>=40 "
           "ORDER BY e.word_count DESC, e.id")
    out = []
    for r in conn.execute(sql).fetchall():
        if r["d_status"] == "done" and (r["d_hash"] or "") == _content_hash(
                {"title": r["title"], "content": r["content"]}):
            continue  # 已拆且未改动 → 复用已有知识点
        out.append(r)
    if limit:
        out = out[:limit]
    return out


def build_start(ids=None, limit=20, only_missing=True, use_ai=True):
    if _BUILD["running"]:
        return {"ok": False, "error": "已有批量任务在跑", "progress": _BUILD}
    # 预取任务清单
    c = db.get_conn()
    try:
        if ids:
            q = ",".join("?" * len(ids))
            rows = c.execute("SELECT id,title,content FROM entries WHERE status='active' AND id IN (%s)" % q, ids).fetchall()
        else:
            rows = pending_entries(c, limit)
        tasks = [(r["id"], r["title"], r["content"]) for r in rows]
    finally:
        c.close()
    if not tasks:
        return {"ok": False, "error": "没有待穿透的文档（可能已全部完成）"}
    _BUILD.update({"running": True, "total": len(tasks), "done": 0, "points": 0,
                   "current": "", "errors": [], "started_at": now(), "finished_at": ""})
    t = threading.Thread(target=_build_worker, args=(tasks, use_ai), daemon=True)
    t.start()
    return {"ok": True, "total": len(tasks), "progress": _BUILD}


def _record_error(eid, title, msg):
    try:
        c = db.get_conn()
        try:
            c.execute("INSERT INTO kt_docs(entry_id,title,status,error,updated_at) VALUES(?,?,?,?,?) "
                      "ON CONFLICT(entry_id) DO UPDATE SET status='failed',error=excluded.error,updated_at=excluded.updated_at",
                      (eid, title, "failed", str(msg), now()))
            c.commit()
        finally:
            c.close()
    except Exception:
        pass
    _BUILD["errors"].append("%s: %s" % (title[:30], msg))


def _build_worker(tasks, use_ai, workers=4):
    """后台批量：LLM/离线抽取并发（workers 路），数据库写入用锁串行；SQLite 单写者安全。"""
    try:
        rc = db.get_conn()
        try:
            cfg = db.get_settings(rc)
            domains = _existing_domains(rc)
            topics = _existing_topics(rc)
        finally:
            rc.close()
    except Exception:
        cfg, domains, topics = {}, [], []
    lock = threading.Lock()

    def work(item):
        eid, title, content = item
        if not _BUILD["running"]:
            return
        with lock:
            _BUILD["current"] = title[:60]
        entry = {"id": eid, "title": title, "content": content}
        try:
            mode, dd, summ, tk, pts = _extract(entry, cfg, domains, topics, use_ai)
        except Exception as e:  # noqa: BLE001
            with lock:
                _record_error(eid, title, e)
                _BUILD["done"] += 1
            return
        conn2 = None
        try:
            conn2 = db.get_conn()
            with lock:
                n = _write_doc(conn2, entry, cfg, mode, dd, summ, tk, pts)
                _BUILD["points"] += n
                if dd and dd not in domains and dd != "未分类":
                    domains.append(dd)
                for p in pts:
                    tp = p.get("topic")
                    if tp and tp not in topics:
                        topics.append(tp)
                _BUILD["done"] += 1
        except Exception as e:  # noqa: BLE001
            with lock:
                _record_error(eid, title, e)
                _BUILD["done"] += 1
        finally:
            if conn2 is not None:
                try:
                    conn2.close()
                except Exception:
                    pass

    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=max(1, int(workers or 1))) as ex:
            list(ex.map(work, tasks))
    finally:
        _BUILD["running"] = False
        _BUILD["current"] = ""
        _BUILD["finished_at"] = now()


def build_status():
    return dict(_BUILD)


def build_stop():
    _BUILD["running"] = False
    return {"ok": True}


def docs_status(conn, limit=400):
    ensure(conn)
    rows = conn.execute(
        "SELECT d.entry_id,d.title,d.domain,d.status,d.point_count,d.summary,e.word_count "
        "FROM kt_docs d LEFT JOIN entries e ON e.id=d.entry_id ORDER BY d.updated_at DESC LIMIT ?",
        (limit,)).fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------ 检索 / 手工挂载（对话窗口与 MCP 用）
def domains_topics(conn, limit=120):
    """返回现有领域→主题清单（供智能体复用，避免把知识拆碎）。"""
    ensure(conn)
    rows = conn.execute(
        "SELECT domain, topic, COUNT(*) c FROM kt_points WHERE status='active' "
        "GROUP BY domain, topic ORDER BY domain, c DESC LIMIT ?", (limit,)).fetchall()
    out = {}
    for r in rows:
        out.setdefault(r["domain"] or "未分类", []).append({"topic": r["topic"], "count": r["c"]})
    return out


def search(conn, query, limit=10):
    """在知识点(标题/主张/正文/标签)与原文(标题/摘要/正文)中做关键词检索。供对话窗口与 MCP 使用。"""
    ensure(conn)
    q = (query or "").strip()
    if not q:
        return {"query": q, "points": [], "entries": []}
    esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    like = "%" + esc + "%"
    prs = conn.execute(
        "SELECT id,domain,topic,title,thesis,importance,tags FROM kt_points "
        "WHERE status='active' AND (title LIKE ? ESCAPE '\\' OR thesis LIKE ? ESCAPE '\\' "
        "OR body LIKE ? ESCAPE '\\' OR tags LIKE ? ESCAPE '\\') "
        "ORDER BY importance DESC, id LIMIT ?",
        (like, like, like, like, int(limit))).fetchall()
    points = []
    for r in prs:
        try:
            tags = json.loads(r["tags"] or "[]")
        except Exception:
            tags = []
        points.append({"id": r["id"], "domain": r["domain"], "topic": r["topic"], "title": r["title"],
                       "thesis": r["thesis"], "importance": r["importance"], "tags": tags})
    ers = conn.execute(
        "SELECT id,title,summary,word_count FROM entries "
        "WHERE status='active' AND is_derived=0 AND (title LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\' "
        "OR content LIKE ? ESCAPE '\\') "
        "ORDER BY word_count DESC, id LIMIT ?",
        (like, like, like, int(limit))).fetchall()
    entries = [{"entry_id": r["id"], "title": r["title"], "summary": (r["summary"] or "")[:160],
                "word_count": r["word_count"]} for r in ers]
    return {"query": q, "points": points, "entries": entries}


def add_manual_point(conn, title, thesis="", body="", domain="未分类", topic="综合",
                     tags=None, questions=None, importance=3, entry_id=0, mode="manual", force=False):
    """把一条「用户想到的知识/观点」作为原子知识点挂到知识树上（mode=manual，不计来源）。"""
    ensure(conn)
    title = (title or "").strip()[:60] or "（未命名知识点）"
    domain = re.sub(r"\s+", "", (domain or "未分类"))[:16] or "未分类"
    topic = re.sub(r"\s+", "", (topic or "综合"))[:24] or "综合"
    thesis_s = str(thesis or "").strip()[:200]
    body_s = str(body or "").strip()[:1200]
    # 强制分类：只要落点是空/未分类/占位主题，就先按内容判一个真实领域·主题，不留未分类
    if domain in ("", "未分类") or topic in ("", "综合", "待归档", "待细分"):
        try:
            _d, _t = classify_point(conn, title, thesis_s, body_s)
            if _d:
                domain = re.sub(r"\s+", "", _d)[:16] or domain
            if _t:
                topic = re.sub(r"\s+", "", _t)[:24] or topic
        except Exception:
            pass
    # 去重：若同领域同主题下已有高度重复的知识点，默认不重复上树，返回提示让用户决定
    if not force:
        dup = _bucket_dup(conn, domain, topic, title, thesis_s)
        if dup is not None:
            return {"ok": True, "duplicate": True,
                    "existing": {"id": dup["id"], "title": dup["title"],
                                 "domain": domain, "topic": topic, "thesis": dup["thesis"]},
                    "hint": "知识库已有相近知识点，已阻止重复上树；如确认要新增请传 force=true"}
    try:
        imp = max(1, min(5, int(importance or 3)))
    except Exception:
        imp = 3
    tags = [str(t).strip()[:16] for t in (tags or []) if str(t).strip()][:8]
    questions = [str(q).strip()[:120] for q in (questions or []) if str(q).strip()][:4]
    import uuid
    uid = "kt-manual-%s" % uuid.uuid4().hex[:12]
    ts = now()
    cur = conn.execute(
        """INSERT INTO kt_points(uid,entry_id,domain,topic,title,thesis,body,evidence,tags,questions,
             importance,source_count,status,mode,sort,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,'',?,?,?,0,'active',?,0,?,?)""",
        (uid, int(entry_id or 0), domain, topic, title,
         thesis_s, body_s,
         json.dumps(tags, ensure_ascii=False), json.dumps(questions, ensure_ascii=False),
         imp, mode, ts, ts))
    pid = cur.lastrowid
    if entry_id:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO kt_sources(point_id,entry_id,quote,weight,created_at) VALUES(?,?,?,1,?)",
                (pid, int(entry_id), "", ts))
        except Exception:
            pass
    conn.commit()
    return {"ok": True, "id": pid, "uid": uid, "domain": domain, "topic": topic, "title": title}


# ---------------------------------------------------------------- 去重（dedup）
_PUNCT_RE = re.compile(r"[\s\u3000，。！？、；：,.!?;:\"'“”‘’（）()【】\[\]<>《》\-—_·~`|/\\]+")


def _norm_key(s):
    """把标题/主张归一化成可比较的指纹：去空白、去标点、转小写。"""
    return _PUNCT_RE.sub("", (s or "").lower())


def _bucket_dup(conn, domain, topic, title, thesis, exclude_eid=None):
    """在「同领域·同主题」桶内找归一化后标题或主张完全相同的已有知识点。"""
    nt = _norm_key(title)
    ns = _norm_key(thesis)
    rows = conn.execute(
        "SELECT id,entry_id,title,thesis FROM kt_points WHERE status='active' AND domain=? AND topic=?",
        (domain or "未分类", topic or "综合")).fetchall()
    for r in rows:
        if exclude_eid is not None and r["entry_id"] == exclude_eid:
            continue
        rt = _norm_key(r["title"])
        rs = _norm_key(r["thesis"])
        if nt and rt and nt == rt:
            return r
        if ns and rs and len(ns) >= 8 and ns == rs:
            return r
    return None


def find_duplicates(conn, threshold=0.85):
    """扫描全部活跃知识点，找出重复/近似重复的簇。只读，不改数据。

    返回 groups：[{count, keep_id, min_sim, items:[{id,domain,topic,title,thesis,importance,mode,entry_id}]}]
    判定：归一化标题相同 / 归一化主张相同（精确）；或同领域·同主题桶内 title+thesis 相似度 >= threshold（近似）。
    """
    ensure(conn)
    try:
        threshold = float(threshold)
    except Exception:
        threshold = 0.85
    threshold = max(0.5, min(0.999, threshold))
    rows = conn.execute(
        "SELECT id,uid,entry_id,domain,topic,title,thesis,importance,mode,created_at "
        "FROM kt_points WHERE status='active' ORDER BY id").fetchall()
    pts = [dict(r) for r in rows]
    n = len(pts)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    from collections import defaultdict
    by_title, by_thesis, by_dt = defaultdict(list), defaultdict(list), defaultdict(list)
    for i, p in enumerate(pts):
        nt, ns = _norm_key(p["title"]), _norm_key(p["thesis"])
        if len(nt) >= 4:
            by_title[nt].append(i)
        if len(ns) >= 8:
            by_thesis[ns].append(i)
        by_dt[(p["domain"] or "未分类", p["topic"] or "综合")].append(i)
    for grp in list(by_title.values()) + list(by_thesis.values()):
        for j in grp[1:]:
            union(grp[0], j)
    # 近似：同领域同主题桶内两两比 title+thesis
    for idxs in by_dt.values():
        m = len(idxs)
        if m < 2 or m > 500:
            continue
        keys = [(_norm_key(pts[i]["title"]) + "|" + _norm_key(pts[i]["thesis"])) for i in idxs]
        for a in range(m):
            if not keys[a]:
                continue
            for b in range(a + 1, m):
                if find(idxs[a]) == find(idxs[b]) or not keys[b]:
                    continue
                if difflib.SequenceMatcher(None, keys[a], keys[b]).ratio() >= threshold:
                    union(idxs[a], idxs[b])
    groups_map = defaultdict(list)
    for i in range(n):
        groups_map[find(i)].append(i)
    out = []
    for idxs in groups_map.values():
        if len(idxs) < 2:
            continue
        items = [pts[i] for i in idxs]
        keep = max(items, key=lambda x: (x["importance"], -x["id"]))
        sims = []
        for a in range(len(items)):
            ka = _norm_key(items[a]["title"]) + "|" + _norm_key(items[a]["thesis"])
            if not ka:
                continue
            for b in range(a + 1, len(items)):
                kb = _norm_key(items[b]["title"]) + "|" + _norm_key(items[b]["thesis"])
                if kb:
                    sims.append(difflib.SequenceMatcher(None, ka, kb).ratio())
        out.append({
            "count": len(items),
            "keep_id": keep["id"],
            "min_sim": round(min(sims), 3) if sims else 1.0,
            "items": [{"id": x["id"], "domain": x["domain"], "topic": x["topic"],
                       "title": x["title"], "thesis": x["thesis"], "importance": x["importance"],
                       "mode": x["mode"], "entry_id": x["entry_id"]} for x in items],
        })
    out.sort(key=lambda g: (-g["count"], g["min_sim"]))
    redundant = sum(g["count"] - 1 for g in out)
    return {"ok": True, "scanned": n, "group_count": len(out), "redundant": redundant,
            "threshold": threshold, "groups": out}


def delete_points(conn, ids):
    """删除指定知识点及其来源/链接（用户确认去重时调用）。"""
    ensure(conn)
    ids = [int(x) for x in (ids or []) if str(x).strip().lstrip("-").isdigit()]
    if not ids:
        return {"ok": False, "error": "未提供要删除的知识点 id"}
    q = ",".join("?" * len(ids))
    rows = conn.execute("SELECT id,title FROM kt_points WHERE id IN (%s)" % q, ids).fetchall()
    conn.execute("DELETE FROM kt_sources WHERE point_id IN (%s)" % q, ids)
    conn.execute("DELETE FROM kt_links WHERE src_id IN (%s) OR dst_id IN (%s)" % (q, q), ids + ids)
    conn.execute("DELETE FROM kt_points WHERE id IN (%s)" % q, ids)
    conn.commit()
    return {"ok": True, "count": len(rows),
            "deleted": [{"id": r["id"], "title": r["title"]} for r in rows]}


def merge_points(conn, keep_id, remove_ids):
    """把 remove_ids 的重复知识点并入 keep_id（来源合并后删除重复项）。"""
    ensure(conn)
    try:
        keep_id = int(keep_id)
    except Exception:
        return {"ok": False, "error": "keep_id 无效"}
    remove = [int(x) for x in (remove_ids or []) if str(x).strip().lstrip("-").isdigit() and int(x) != keep_id]
    if not remove:
        return {"ok": False, "error": "未提供要合并掉的 id"}
    q = ",".join("?" * len(remove))
    conn.execute(
        "INSERT OR IGNORE INTO kt_sources(point_id,entry_id,quote,weight,created_at) "
        "SELECT ?,entry_id,quote,weight,? FROM kt_sources WHERE point_id IN (%s)" % q,
        [keep_id, now()] + remove)
    conn.execute("DELETE FROM kt_sources WHERE point_id IN (%s)" % q, remove)
    conn.execute("DELETE FROM kt_links WHERE src_id IN (%s) OR dst_id IN (%s)" % (q, q), remove + remove)
    conn.execute("DELETE FROM kt_points WHERE id IN (%s)" % q, remove)
    conn.commit()
    rebuild_source_counts(conn)
    return {"ok": True, "keep": keep_id, "removed": remove, "count": len(remove)}


# ---------------------------------------------------------------- 一键拆解（混杂长文 → 多知识流）
SPLIT_SYS = ("你是知识架构师，只输出合法 JSON，不解释。"
             "你把一段可能混杂多个互不相干主题的长文本，切分成若干独立的「知识流」，"
             "每个知识流自行归入合适的领域与主题，并拆成可复用的原子知识点。")


def _split_prompt(text, domains, topics):
    dom_hint = ("可优先复用这些已有领域（确契合才用）：" + "、".join(domains)) if domains else ""
    topic_hint = ("可优先复用这些已有主题：" + "、".join(topics)) if topics else ""
    return (
        "下面是一段用户直接粘贴的长文本，里面往往混着多个互不相关的话题/方面。请完成「一键拆解」：\n"
        "1. 先按语义把它切分成若干【独立知识流 block】：每个 block 主题自洽、彼此不相关；数量 1~8 个。\n"
        "2. 每个 block 给出 domain(宏观领域，4~10字) 与 topic(3~8字主题)；" + dom_hint + " " + topic_hint + "\n"
        "3. 每个 block 再拆成 1~6 条原子知识点：title(结论式短标题≤40字)、thesis(一句话主张≤40字)、"
        "body(穿透解析80~160字：讲什么/为什么/怎么用/边界)、evidence(逐字摘录原文1~3句，勿改写)、tags、"
        "importance(1~5)、questions(1~3)。\n"
        "4. 不同 block 的内容不要混在一起；确实无关的部分分到不同 block。\n"
        "5. 另给每个 block 一句 summary(≤100字) 与 2~4 条 takeaways。\n"
        "只输出 JSON：\n"
        '{"blocks":[{"domain":"","topic":"","summary":"","takeaways":[""],'
        '"points":[{"title":"","thesis":"","body":"","evidence":"","tags":[""],"importance":3,"questions":[""]}]}]}\n'
        "文本：\n" + text
    )


def _norm_blocks(data):
    """把 LLM 输出的 blocks 归一化。"""
    blocks = []
    if not isinstance(data, dict):
        return blocks
    for b in (data.get("blocks") or [])[:10]:
        if not isinstance(b, dict):
            continue
        domain = re.sub(r"\s+", "", str(b.get("domain") or "未分类"))[:16] or "未分类"
        topic = re.sub(r"\s+", "", str(b.get("topic") or "综合"))[:24] or "综合"
        summary = str(b.get("summary") or "").strip()[:300]
        takeaways = [str(x).strip()[:80] for x in (b.get("takeaways") or []) if str(x).strip()][:6]
        pts = []
        for p in (b.get("points") or [])[:8]:
            if not isinstance(p, dict):
                continue
            title = str(p.get("title") or "").strip()[:60]
            if not title:
                continue
            try:
                imp = int(p.get("importance") or 3)
            except Exception:
                imp = 3
            pts.append({
                "title": title,
                "thesis": str(p.get("thesis") or "").strip()[:200],
                "body": str(p.get("body") or "").strip()[:1200],
                "evidence": str(p.get("evidence") or "").strip()[:800],
                "tags": [str(t).strip()[:16] for t in (p.get("tags") or []) if str(t).strip()][:8],
                "importance": max(1, min(5, imp)),
                "questions": [str(q).strip()[:120] for q in (p.get("questions") or []) if str(q).strip()][:4],
            })
        if pts:
            blocks.append({"domain": domain, "topic": topic, "summary": summary,
                           "takeaways": takeaways, "points": pts})
    return blocks


def _offline_split(text):
    """无 LLM 时的离线拆解：按空行/标题切段，粗分 block。"""
    text = (text or "").strip()
    if not text:
        return []
    parts = [p.strip() for p in re.split(r"\n\s*\n|(?m)^#{1,3}\s+", text) if p.strip()]
    if not parts:
        parts = [text]
    blocks = []
    for seg in parts[:8]:
        sents = [s.strip() for s in re.split(r"[。！？!?；;\n]+", seg) if len(s.strip()) >= 12]
        pts = []
        for s in sents[:3]:
            pts.append({"title": s[:24], "thesis": s[:80], "body": s[:200], "evidence": s[:200],
                        "tags": [], "importance": 3, "questions": []})
        if pts:
            blocks.append({"domain": "未分类", "topic": "待归档", "summary": seg[:100],
                           "takeaways": [], "points": pts})
    return blocks


def _chunk_text(text, size=6000):
    """把超长文本按句子边界切成不超过 size 的块。"""
    text = (text or "").strip()
    if len(text) <= size:
        return [text]
    chunks, cur = [], ""
    for seg in re.split(r"(?<=[。！？!?；;\n])", text):
        if not seg:
            continue
        if len(cur) + len(seg) > size and cur:
            chunks.append(cur)
            cur = seg
        else:
            cur += seg
    if cur:
        chunks.append(cur)
    return chunks


def decompose_text(conn, text, title="", use_ai=True):
    """一键拆解：把一段混杂长文本按语义切成多个知识流(block)，各自归领域/主题后写入知识树。"""
    ensure(conn)
    text = (text or "").strip()
    if not text:
        raise ValueError("文本为空")
    cfg = db.get_settings(conn)
    domains = _existing_domains(conn, 24)
    topics = _existing_topics(conn, 60)
    chunks = _chunk_text(text, 6000)
    all_blocks = []
    mode = "offline"
    for chunk in chunks:
        data = None
        if use_ai and llm.is_configured(cfg):
            try:
                out = llm.chat(cfg, [
                    {"role": "system", "content": SPLIT_SYS},
                    {"role": "user", "content": _split_prompt(chunk, domains, topics)},
                ], max_tokens=7000, temperature=0.4)
                data = llm._extract_json(out) if out else None
            except Exception as e:  # noqa: BLE001
                print("[knowtree] 一键拆解 LLM 失败，回落离线:", e)
                data = None
        blocks = _norm_blocks(data) if data else []
        if blocks:
            mode = "ai"
        else:
            blocks = _offline_split(chunk)
        all_blocks.extend(blocks)
    ts = now()
    result_blocks = []
    total = 0
    import uuid
    for b in all_blocks:
        dom, tp = b["domain"], b["topic"]
        if (not dom) or dom in ("未分类", "综合归档"):
            txt = (b.get("summary", "") or "") + " " + " ".join(
                (p.get("title") or "") + " " + (p.get("thesis") or "") for p in b["points"][:3])
            dom, tp2 = _guess_domain_topic(txt)
            if not tp or tp in ("综合", "待归档"):
                tp = tp2
        added = []
        for p in b["points"]:
            dup = _bucket_dup(conn, dom, tp, p["title"], p["thesis"])
            if dup is not None:
                continue
            uid = "kt-text-%s" % uuid.uuid4().hex[:12]
            cur = conn.execute(
                """INSERT INTO kt_points(uid,entry_id,domain,topic,title,thesis,body,evidence,tags,questions,
                     importance,source_count,status,mode,sort,created_at,updated_at)
                   VALUES(?,0,?,?,?,?,?,?,?,?,?,0,'active','text',0,?,?)""",
                (uid, dom, tp, p["title"], p["thesis"], p["body"], p["evidence"],
                 json.dumps(p["tags"], ensure_ascii=False), json.dumps(p["questions"], ensure_ascii=False),
                 p["importance"], ts, ts))
            added.append({"id": cur.lastrowid, "title": p["title"]})
            total += 1
        if added:
            result_blocks.append({"domain": dom, "topic": tp, "summary": b.get("summary", ""),
                                  "added": len(added), "points": added})
    conn.commit()
    return {"ok": True, "mode": mode, "chunks": len(chunks),
            "blocks": result_blocks, "total_points": total, "text_len": len(text), "title": title}


# ================================================================ 强制分类 / 知识串联
_DOMAINS_RULES = [
    ("叙事写作", ["编剧", "剧本", "电影", "影片", "拉片", "对白", "分镜", "人物弧", "故事", "叙事", "台词", "镜头", "小说", "情节"]),
    ("内容创作", ["选题", "短视频", "流量", "抖音", "小红书", "账号", "封面", "标题", "爆款", "完播", "粉丝", "涨粉", "直播", "图文"]),
    ("AI应用", ["ai", "模型", "提示词", "gpt", "midjourney", "大模型", "智能体", "prompt", "生成式", "算力", "agent"]),
    ("商业增长", ["营销", "变现", "私域", "转化", "获客", "增长", "定价", "投放", "成交", "复购", "流量池"]),
    ("商业思维", ["商业", "商业模式", "竞争", "护城河", "市场", "战略", "利润", "成本", "供应链", "壁垒"]),
    ("认知方法", ["认知", "思维", "学习", "决策", "元认知", "框架", "模型", "心智", "洞察", "第一性"]),
    ("习惯与执行", ["习惯", "执行", "时间管理", "拖延", "自律", "坚持", "效率", "复盘", "目标"]),
    ("人际影响", ["沟通", "影响", "人际", "说服", "关系", "谈判", "领导力", "团队"]),
    ("工程实践", ["代码", "工程", "部署", "接口", "架构", "调试", "测试", "数据", "算法"]),
]


_TOPIC_RULES = {
    "叙事写作": [("人物塑造", ["人物", "角色", "弧光", "主角", "人设", "性格", "配角"]),
             ("结构拆解", ["结构", "三幕", "起承转合", "节拍", "叙事线", "铺垫", "主线", "副线"]),
             ("冲突设计", ["冲突", "对抗", "矛盾", "危机", "障碍", "阻力"]),
             ("悬念设计", ["悬念", "钩子", "反转", "伏笔", "期待", "扣子"]),
             ("对白设计", ["对白", "台词", "对话", "潜台词"]),
             ("节奏控制", ["节奏", "卡点", "快慢", "时长", "剪辑"]),
             ("类型选择", ["类型", "题材", "片种", "喜剧", "悲剧", "悬疑", "科幻", "爽剧"]),
             ("主题设计", ["主题", "母题", "立意", "价值观"]),
             ("设定设计", ["设定", "世界观", "背景", "规则"]),
             ("拉片拆解", ["拉片", "电影", "影片", "镜头", "分镜", "场面调度", "编剧", "剧本"]),
             ("需求心理", ["需求", "观众", "爽点", "痛点", "情绪"])],
    "内容创作": [("选题策略", ["选题", "题材", "方向", "热点"]),
             ("标题封面", ["标题", "封面", "封面图", "文案", "开头"]),
             ("流量机制", ["流量", "推荐", "算法", "完播", "停留", "涨粉", "粉丝"]),
             ("账号定位", ["定位", "人设", "账号", "垂类", "赛道"]),
             ("脚本结构", ["脚本", "结构", "分镜", "口播", "文案"]),
             ("变现路径", ["变现", "带货", "商单", "付费", "转化"])],
    "AI应用": [("提示词", ["提示词", "prompt", "指令"]),
             ("模型选型", ["模型", "选型", "对比", "参数量"]),
             ("工作流", ["工作流", "流程", "自动化", "agent", "智能体"]),
             ("工具应用", ["工具", "插件", "软件", "平台"])],
    "认知方法": [("学习成长", ["学习", "成长", "练习", "输入"]),
              ("决策判断", ["决策", "判断", "选择", "取舍"]),
              ("思维模型", ["思维", "模型", "框架", "心智", "第一性", "元认知"])],
    "习惯与执行": [("时间管理", ["时间", "优先级", "精力"]),
               ("习惯养成", ["习惯", "坚持", "自律", "打卡"]),
               ("复盘迭代", ["复盘", "迭代", "优化", "反馈"])],
    "商业增长": [("营销转化", ["营销", "转化", "获客", "成交", "投放"]),
             ("增长策略", ["增长", "裂变", "复购", "留存", "私域"]),
             ("定价策略", ["定价", "价格", "利润"]),
             ("品牌建设", ["品牌", "口碑", "定位"])],
    "商业思维": [("商业模式", ["商业模式", "盈利", "价值链", "护城河"]),
             ("竞争战略", ["竞争", "战略", "壁垒", "市场"])],
    "人际影响": [("沟通表达", ["沟通", "表达", "倾听"]),
             ("说服影响", ["说服", "影响", "谈判", "关系"])],
    "工程实践": [("架构设计", ["架构", "设计", "模块"]),
             ("开发调试", ["代码", "调试", "测试", "部署", "接口"])],
}


def _guess_domain_topic(text):
    """无 LLM 时的关键词兜底分类，返回 (domain, topic)，尽量给出可用的具体主题。"""
    low = (text or "").lower()
    best, bs = "", 0
    for dom, kws in _DOMAINS_RULES:
        s = sum(low.count(k.lower()) for k in kws)
        if s > bs:
            bs, best = s, dom
    if not best:
        return "综合归档", "其他"
    topics = _TOPIC_RULES.get(best, [])
    tb, ts = "", 0
    for tp, kws in topics:
        s = sum(low.count(k.lower()) for k in kws)
        if s > ts:
            ts, tb = s, tp
    return best, (tb or "综合")


def _bigrams(s):
    s = re.sub(r"[\s\W_]+", "", (s or "").lower())
    if len(s) < 2:
        return set()
    return set(s[i:i + 2] for i in range(len(s) - 1))


def _related_points(conn, pid, point, limit=10):
    """跨文件、跨主题/跨领域的知识串联：标签重叠 + 主张关键词相似度，附关系类型。"""
    mt = set(point.get("tags") or [])
    mk = _bigrams((point.get("title") or "") + (point.get("thesis") or ""))
    rows = conn.execute(
        "SELECT p.id,p.entry_id,p.title,p.thesis,p.domain,p.topic,p.tags,p.importance,e.title AS etitle "
        "FROM kt_points p LEFT JOIN entries e ON e.id=p.entry_id "
        "WHERE p.status='active' AND p.id<>? LIMIT 4000", (pid,)).fetchall()
    scored = []
    for r in rows:
        try:
            ct = set(json.loads(r["tags"] or "[]"))
        except Exception:
            ct = set()
        ov = len(mt & ct)
        ck = _bigrams((r["title"] or "") + (r["thesis"] or ""))
        sim = (len(mk & ck) / len(mk | ck)) if (mk and ck) else 0.0
        if ov == 0 and sim < 0.12:
            continue
        same_topic = (r["domain"] == point.get("domain") and r["topic"] == point.get("topic"))
        if same_topic:
            rel = "同题异文"
        elif ov >= 2:
            rel = "同标签印证"
        elif sim >= 0.22:
            rel = "结论相近"
        elif r["domain"] == point.get("domain"):
            rel = "同域延伸"
        else:
            rel = "跨域联想"
        cross = bool(r["entry_id"] and point.get("entry_id") and r["entry_id"] != point.get("entry_id"))
        score = ov * 3 + sim * 10 + (r["importance"] or 3) * 0.1
        scored.append((score, {
            "id": r["id"], "title": r["title"], "thesis": r["thesis"],
            "domain": r["domain"], "topic": r["topic"], "overlap": ov,
            "sim": round(sim, 3), "relation": rel, "cross_doc": cross,
            "entry_id": r["entry_id"], "entry_title": r["etitle"] or "",
        }))
    scored.sort(key=lambda x: -x[0])
    return [dict(x[1], score=round(x[0], 2)) for x in scored[:limit]]


def _doc_points_brief(conn, eid, exclude=None):
    """同一篇原文被拆出的其他知识点（体现“一份文件含多类知识”）。"""
    if not eid:
        return []
    rows = conn.execute(
        "SELECT id,title,thesis,domain,topic FROM kt_points WHERE status='active' AND entry_id=? AND id<>? "
        "ORDER BY domain,topic,importance DESC LIMIT 30", (eid, exclude or 0)).fetchall()
    return [dict(r) for r in rows]


_CLASSIFY_SYS = "你是知识分类编辑，只输出合法 JSON。"


def _classify_groups_llm(cfg, domains, topics, chunk):
    """chunk=[{gid,text}] → {gid:(domain,topic)}；只保留真实分类。"""
    lines = []
    for it in chunk:
        lines.append("[%s] %s" % (it["gid"], (it["text"] or "").replace("\n", " / ")))
    prompt = (
        "现有领域（优先复用，不要硬造）：%s\n现有主题示例：%s\n\n"
        "下面每一条是一篇文档/一条待归档知识的内容摘录。请判断它最该归入的『领域』与『主题』。\n"
        "规则：1) 领域优先从现有领域里选，实在没有合适的可提出一个≤6字的新领域；"
        "2) 主题要具体、≤8字，能概括内容（如：选题策略、拉片与编剧拆解、交易心理）；"
        "3) 绝对不能输出空、『未分类』『待归档』『综合』这类占位词；"
        "4) 只输出 JSON 数组：[{\"gid\":\"...\",\"domain\":\"...\",\"topic\":\"...\"}]。\n\n"
        % ("、".join(domains), "、".join(topics[:40]))
    ) + "\n".join(lines)
    try:
        out = llm.chat(cfg, [{"role": "system", "content": _CLASSIFY_SYS},
                             {"role": "user", "content": prompt[:9000]}],
                       max_tokens=2000, temperature=0.2)
    except Exception as e:  # noqa: BLE001
        print("[knowtree] 分类 LLM 失败:", e)
        return {}
    data = llm._extract_json(out) if out else None
    if isinstance(data, dict):
        data = data.get("items") or data.get("data") or []
    res = {}
    if isinstance(data, list):
        for d in data:
            if not isinstance(d, dict) or not d.get("gid"):
                continue
            dom = str(d.get("domain") or "").strip()
            tp = str(d.get("topic") or "").strip()
            if dom and dom not in ("未分类", "待归档", "综合") and tp and tp not in ("未分类", "综合", "待归档"):
                res[str(d["gid"])] = (dom[:16], tp[:24])
    return res


def classify_point(conn, title="", thesis="", body="", use_ai=True):
    """给单条知识判领域·主题（用于新增时强制分类）。"""
    base = ((title or "") + "\n" + (thesis or "") + "\n" + (body or "")[:500]).strip()
    if not base:
        return ("综合归档", "其他")
    cfg = db.get_settings(conn)
    if use_ai and llm.is_configured(cfg):
        m = _classify_groups_llm(cfg, _existing_domains(conn, 40), _existing_topics(conn, 80),
                                 [{"gid": "x", "text": base[:1500]}])
        if "x" in m:
            return m["x"]
    return _guess_domain_topic(base)


def reclassify_unclassified(conn, use_ai=True, refresh_weak=False):
    """把所有 domain 为空/未分类 的知识点，按内容强制分类到真实领域·主题。
    refresh_weak=True 时，连「综合归档/待细分/其他」这类兜底分类也一并重判。"""
    ensure(conn)
    where = ("status='active' AND (domain IS NULL OR domain='' OR domain='未分类'"
             + (" OR domain='综合归档' OR topic IN ('待细分','其他')" if refresh_weak else "")
             + ")")
    rows = conn.execute(
        "SELECT id,entry_id,title,thesis,body,tags FROM kt_points WHERE " + where).fetchall()
    if not rows:
        return {"ok": True, "scanned": 0, "groups": 0, "updated": 0, "left": 0}
    cfg = db.get_settings(conn)
    domains = _existing_domains(conn, 40)
    topics = _existing_topics(conn, 80)
    groups = {}
    etmap = {}
    for r in rows:
        gid = ("e%d" % r["entry_id"]) if r["entry_id"] else ("p%d" % r["id"])
        groups.setdefault(gid, []).append(r)
    items = []
    for gid, pts in groups.items():
        et = ""
        if pts[0]["entry_id"]:
            er = conn.execute("SELECT title FROM entries WHERE id=?", (pts[0]["entry_id"],)).fetchone()
            et = er["title"] if er else ""
        etmap[gid] = et
        sample = "\n".join("- %s：%s" % ((p["title"] or "")[:50], (p["thesis"] or "")[:80]) for p in pts[:8])
        items.append({"gid": gid, "text": (et + "\n" + sample).strip()[:1500]})
    mapping = {}
    if use_ai and llm.is_configured(cfg):
        B = 12
        for i in range(0, len(items), B):
            mapping.update(_classify_groups_llm(cfg, domains, topics, items[i:i + B]))
    updated = 0
    for gid, pts in groups.items():
        dt = mapping.get(gid)
        if not dt or not dt[0]:
            txt = (etmap.get(gid, "") + " " + " ".join(
                (p["title"] or "") + " " + (p["thesis"] or "") for p in pts[:4]))
            dom, tp = _guess_domain_topic(txt)
        else:
            dom, tp = dt
        dom = re.sub(r"\s+", "", dom)[:16] or "综合归档"
        tp = re.sub(r"\s+", "", tp)[:24] or "其他"
        for p in pts:
            conn.execute("UPDATE kt_points SET domain=?,topic=?,updated_at=? WHERE id=?",
                         (dom, tp, now(), p["id"]))
            updated += 1
    conn.commit()
    left = conn.execute("SELECT COUNT(*) FROM kt_points WHERE status='active' "
                        "AND (domain IS NULL OR domain='' OR domain='未分类')").fetchone()[0]
    return {"ok": True, "scanned": len(rows), "groups": len(groups),
            "updated": updated, "left": left}
