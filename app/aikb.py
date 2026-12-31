#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 知识穿透引擎：读取每篇文档 → 打标 / 分类 / 知识结构树 / 问答（含答案）→
归入分类与知识架构 → 生成结构图 / 图谱 / PDF / JPG → 存入「整理数据库」与产出文件夹。

LLM 未配置或调用失败时自动回落到离线整理（仍产出结构图与问答，但标注 offline）。
"""
import os
import re
import json
import time
import datetime

import db
import llm
import kn
import diagram
import textlib

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(APP_DIR)

ORGANIZE_DDL = """
CREATE TABLE IF NOT EXISTS organize (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER,
  title TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'penetrate',
  category TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]',
  summary TEXT NOT NULL DEFAULT '',
  structure TEXT NOT NULL DEFAULT '',
  theses TEXT NOT NULL DEFAULT '[]',
  questions TEXT NOT NULL DEFAULT '[]',
  answer TEXT NOT NULL DEFAULT '',
  content TEXT NOT NULL DEFAULT '',
  qa_log TEXT NOT NULL DEFAULT '[]',
  source TEXT NOT NULL DEFAULT '',
  model TEXT NOT NULL DEFAULT '',
  event TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'done',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outputs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER,
  organize_id INTEGER,
  title TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT '',
  format TEXT NOT NULL DEFAULT '',
  path TEXT NOT NULL DEFAULT '',
  size INTEGER NOT NULL DEFAULT 0,
  meta TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_organize_entry ON organize(entry_id);
CREATE INDEX IF NOT EXISTS idx_outputs_entry ON outputs(entry_id);
"""


def now():
    return db.now_iso()


def ensure(conn):
    conn.executescript(ORGANIZE_DDL)
    conn.commit()


_OUT_OVERRIDE = None


def set_out_dir(path):
    """运行期覆盖产出根目录：设置页可改，留空则回到软件目录下的「助跑AI_产出」。"""
    global _OUT_OVERRIDE
    _OUT_OVERRIDE = (path or "").strip() or None
    if _OUT_OVERRIDE:
        os.makedirs(_OUT_OVERRIDE, exist_ok=True)


def out_dir():
    if _OUT_OVERRIDE:
        d = _OUT_OVERRIDE
    elif os.environ.get("ZP_OUT_DIR"):
        d = os.environ["ZP_OUT_DIR"]
    elif os.environ.get("ZP_DATA_DIR"):
        # exe 运行时：ZP_DATA_DIR = <exe目录>\助跑AI_数据\data，产出放在 exe 同级
        d = os.path.join(os.path.dirname(os.path.dirname(os.environ["ZP_DATA_DIR"])), "助跑AI_产出")
    else:
        d = os.path.join(BASE_DIR, "助跑AI_产出")
    for sub in ("知识图", "整理库", "会话记录", "导出"):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    return d


# ---------------------------------------------------------------- 记录
def record_output(conn, title, kind, fmt, path, entry_id=None, organize_id=None, meta=None):
    ensure(conn)
    size = os.path.getsize(path) if os.path.isfile(path) else 0
    cur = conn.execute(
        "INSERT INTO outputs(entry_id,organize_id,title,kind,format,path,size,meta,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (entry_id, organize_id, title or os.path.basename(path), kind, fmt, path, size,
         json.dumps(meta or {}, ensure_ascii=False), now()))
    conn.commit()
    return cur.lastrowid


def save_organize(conn, data):
    ensure(conn)
    ts = now()
    oid = data.get("id")
    fields = ["entry_id", "title", "kind", "category", "tags", "summary", "structure",
              "theses", "questions", "answer", "content", "qa_log", "source", "model",
              "event", "status"]
    vals = []
    for f in fields:
        v = data.get(f)
        if f in ("tags", "theses", "questions", "qa_log"):
            v = v if isinstance(v, str) else json.dumps(v or [], ensure_ascii=False)
        elif f == "structure":
            v = v if isinstance(v, str) else json.dumps(v or {}, ensure_ascii=False)
        if v is None:
            v = "" if f not in ("tags", "theses", "questions", "qa_log") else "[]"
        vals.append(v)
    if oid:
        sets = ", ".join(f + "=?" for f in fields)
        conn.execute("UPDATE organize SET " + sets + ", updated_at=? WHERE id=?",
                     vals + [ts, oid])
        conn.commit()
        return oid
    cur = conn.execute(
        "INSERT INTO organize(" + ",".join(fields) + ",created_at,updated_at) VALUES(" +
        ",".join("?" * len(fields)) + ",?,?)", vals + [ts, ts])
    conn.commit()
    return cur.lastrowid


def _row_organize(r, full=False):
    d = dict(r)
    for k in ("tags", "theses", "questions", "qa_log"):
        try:
            d[k] = json.loads(d.get(k) or "[]")
        except Exception:
            d[k] = []
    try:
        d["structure"] = json.loads(d.get("structure") or "{}") if d.get("structure") else {}
    except Exception:
        d["structure"] = {}
    if not full:
        d.pop("structure", None)
        d.pop("content", None)
    return d


def list_organize(conn, q=None, kind=None, limit=200):
    ensure(conn)
    where, args = ["1=1"], []
    if q:
        where.append("(title LIKE ? OR summary LIKE ? OR content LIKE ? OR category LIKE ?)")
        args += ["%" + q + "%"] * 4
    if kind and kind != "all":
        where.append("kind=?")
        args.append(kind)
    rows = conn.execute("SELECT * FROM organize WHERE " + " AND ".join(where) +
                        " ORDER BY updated_at DESC, id DESC LIMIT ?", args + [limit]).fetchall()
    return [_row_organize(r) for r in rows]


def get_organize(conn, oid):
    ensure(conn)
    r = conn.execute("SELECT * FROM organize WHERE id=?", (oid,)).fetchone()
    return _row_organize(r, full=True) if r else None


def delete_organize(conn, oid):
    conn.execute("DELETE FROM organize WHERE id=?", (oid,))
    conn.commit()


# ---------------------------------------------------------------- 分类 / 标签
def _cat_tree(conn):
    rows = [dict(r) for r in conn.execute("SELECT id,name,parent_id FROM categories")]
    return rows


def resolve_category(conn, path, default_name="未分类"):
    """把 "一级/二级" 或 ["一级","二级"] 解析成末级 category_id，缺的分类自动创建。"""
    if isinstance(path, (list, tuple)):
        parts = [str(x).strip() for x in path]
    else:
        parts = [x.strip() for x in re.split(r"[/>＞|｜、」「\n]+", str(path or "")) if x.strip()]
    parts = [p[:24] for p in parts if p][:3] or [default_name]
    parent = None
    for p in parts:
        rows = [r for r in _cat_tree(conn) if r["name"] == p and (r["parent_id"] == parent)]
        if rows:
            cid = rows[0]["id"]
        else:
            cid = db.create_category(conn, p, parent_id=parent, description="AI 自动归类")
        parent = cid
    return parent


def _ensure_tags(conn, tags):
    out = []
    for t in tags or []:
        t = str(t).strip().lstrip("#")[:20]
        if t and t not in out:
            out.append(t)
    return out[:8]


# ---------------------------------------------------------------- LLM 调用
def _extract_json(cfg, messages, max_tokens=4000, temperature=0.35):
    out = ""
    for attempt in range(2):
        mt = max_tokens if attempt == 0 else int(max_tokens * 1.7)
        out = llm.chat(cfg, messages, max_tokens=mt, temperature=temperature)
        if not out:
            continue
        s = out.strip()
        if s.startswith("```"):
            s = s.strip("`")
            if s.lower().startswith("json"):
                s = s[4:]
        j = None
        i = s.find("{")
        if i >= 0:
            try:
                j, _ = json.JSONDecoder().raw_decode(s[i:])
            except Exception:
                j = None
        if not isinstance(j, dict):
            j = llm._extract_json(out)
        if isinstance(j, dict):
            return j, out
    return None, out


ANALYZE_SYSTEM = (
    "你是一名严谨的知识工程师和学科导师。你的任务是把一篇文档彻底读透、整理成可复用的知识资产。"
    "只依据文档内容与常识进行推理，不要编造原文没有的事实；不确定处标注「需核验」。"
    "严格输出一个合法 JSON 对象，不要输出任何其它文字。"
)

ANALYZE_PROMPT = """请对下面这篇文档做「知识穿透」，输出 JSON（UTF-8，字段名严格一致）：

{{
 "summary": "120~200 字的核心摘要",
 "category": "分类路径，如 一级分类/二级分类；若现有分类合适就沿用，否则可新建",
 "tags": ["标签1", "标签2", "..."],   // 3~8 个
 "structure": {{
   "title": "文档中心主题（简短）",
   "children": [
     {{"title": "一级要点", "note": "一句话说明", "children": [
        {{"title": "二级要点", "note": "...", "children": [{{"title": "三级细节", "note": ""}}]}}
     ]}}
   ]
 }},   // 2~4 个一级分支，每个至少 2 个二级分支，尽量到三级；这是知识结构图/思维导图的数据源
 "theses": ["核心论点/规律 3~6 条"],
 "questions": [
   {{
     "q": "问题（覆盖：方法、论证、素材、边界、规律迁移到读者所在领域会变成什么具体动作等）",
     "why": "为什么这个问题重要",
     "answer": "必须给出完整的答案与推理（至少 80 字，结合原文与逻辑推演，不能只提问）",
     "action": "可直接执行的下一步动作"
   }}
 ],   // 共 5~7 个问题，每个都必须有 answer
 "connections": ["与其它领域/知识可能的串联点 1~3 条"]
}}

现有分类：{categories}
文档标题：{title}
文档正文：
\"\"\"
{content}
\"\"\"
"""


def _offline_analysis(entry):
    """LLM 不可用时的离线整理（仍然给出结构树、问答与答案）。"""
    title = entry.get("title") or "未命名"
    text = entry.get("content") or ""
    try:
        st = textlib.storm(entry) or {}
    except Exception:
        st = {}
    theses = [str(x).strip() for x in (st.get("theses") or []) if str(x).strip()][:6]
    evidences = [str(x).strip() for x in (st.get("evidences") or []) if str(x).strip()][:6]
    boundaries = [str(x).strip() for x in (st.get("boundaries") or []) if str(x).strip()][:5]
    actions = [str(x).strip() for x in (st.get("actions") or []) if str(x).strip()][:5]
    if not theses:
        sents = [s.strip() for s in re.split(r"[。！？\n]", text) if len(s.strip()) > 8]
        theses = sents[:4]

    def kids(items, fallback="（原文未明确，需人工核验）"):
        items = items[:4] or [fallback]
        return [{"title": x[:48], "note": ""} for x in items]

    structure = {
        "title": title[:40],
        "children": [
            {"title": "核心论点", "note": "文档主张", "children": kids(theses)},
            {"title": "关键论据与素材", "note": "支撑材料", "children": kids(evidences)},
            {"title": "边界与适用条件", "note": "何时失效", "children": kids(boundaries)},
            {"title": "行动与迁移", "note": "怎么用", "children": kids(actions, "结合自身场景拆解为可执行步骤")},
        ],
    }
    summary = (entry.get("summary") or "").strip() or " ".join(theses[:2])[:200]
    questions = []
    checks = [
        ("这篇文档最核心的方法/规律是什么？", "和".join(theses[:2]) or "需结合原文进一步提炼"),
        ("文中用了哪些论据或素材来支撑这个观点？", "；".join(evidences[:3]) or "原文论据较少，需人工补充核验"),
        ("这个方法的适用边界和失效条件是什么？", "；".join(boundaries[:3]) or "原文未明确边界，迁移时需小范围验证"),
        ("把这条规律迁移到我的领域，会具体变成哪些动作？", "；".join(actions[:3]) or "先梳理自己领域的相似场景，再拆成 3 个可执行动作并验证"),
    ]
    for q, ans in checks:
        questions.append({"q": q, "why": "穿透理解与迁移应用",
                          "answer": ans, "action": "写一条自己的案例并验证"})
    tags = _offline_tags(text, title)
    return {
        "summary": summary[:300],
        "category": "/".join(tags[:2]) if tags else "待整理",
        "tags": tags,
        "structure": structure,
        "theses": theses,
        "questions": questions,
        "connections": [],
    }


def _offline_tags(text, title=""):
    bad = "讲适合卡壳简化迁移选择回听说把用并被就都很还也要会的前后上下里外这那"
    cands = []
    try:
        cands = textlib.topical_keywords(text, 12) or []
    except Exception:
        cands = []
    out = []
    for c in cands:
        c = str(c).strip()
        if len(c) < 2 or any(ch in bad for ch in c):
            continue
        if any(c in o or o in c for o in out):
            continue
        out.append(c)
        if len(out) >= 5:
            break
    return out


def _ai_analysis(cfg, entry, categories):
    text = (entry.get("content") or "")[:14000]
    cat_names = "、".join(categories[:80]) if categories else ""
    msgs = [
        {"role": "system", "content": ANALYZE_SYSTEM},
        {"role": "user", "content": ANALYZE_PROMPT.format(categories=cat_names, title=entry.get("title") or "",
                                                          content=text)},
    ]
    j, raw = _extract_json(cfg, msgs, max_tokens=5000, temperature=0.35)
    if not j:
        return None, "ai_failed"
    return j, "ai"


def _answer_missing(cfg, entry, questions):
    """确保每个问题都有答案：AI 未给答案的集中补答一次。"""
    missing = [q for q in questions if not (q.get("answer") or "").strip()]
    if not missing:
        return questions
    prompt = (
        "请根据下面的文档内容，逐一回答这些问题。每个答案至少 70 字，给出推理与可执行动作。"
        "严格输出 JSON：{\"answers\":[{\"q\":\"原问题\",\"answer\":\"...\",\"action\":\"...\"}]}\n\n"
        "文档标题：" + (entry.get("title") or "") + "\n文档正文：\n" + (entry.get("content") or "")[:9000] +
        "\n\n问题：\n" + "\n".join("- " + str(q.get("q")) for q in missing)
    )
    j, _ = _extract_json(cfg, [{"role": "system", "content": ANALYZE_SYSTEM},
                               {"role": "user", "content": prompt}], max_tokens=3000, temperature=0.4)
    ans_map = {}
    if isinstance(j, dict):
        for a in j.get("answers") or []:
            if isinstance(a, dict) and a.get("q"):
                ans_map[str(a.get("q")).strip()] = a
    for q in questions:
        if not (q.get("answer") or "").strip():
            a = ans_map.get(str(q.get("q")).strip())
            if a:
                q["answer"] = a.get("answer") or ""
                if a.get("action"):
                    q["action"] = a.get("action")
        if not (q.get("answer") or "").strip():
            q["answer"] = "（AI 未返回答案，请重新生成：可在条目中再次点击「AI 穿透」）"
    return questions


# ---------------------------------------------------------------- 知识架构挂接
def attach_to_kn(conn, entry, category_path, tags, organize_id=None, structure=None):
    """把文档挂到组织架构：主干(领域) → 枝(子分类) → 叶(文档) → 花/果；并与同域叶子建立关联。"""
    kn.ensure(conn)
    ts = now()
    if isinstance(category_path, (list, tuple)):
        parts = [str(x).strip() for x in category_path if str(x).strip()]
    else:
        parts = [x.strip() for x in re.split(r"[/>＞|｜、]+", str(category_path or "")) if x.strip()]
    domain = (parts[0] if parts else "未分领域")[:16] or "未分领域"
    branch_name = (parts[1] if len(parts) > 1 else "核心知识")[:40] or "核心知识"

    def find_node(where, args):
        return conn.execute("SELECT * FROM kn_nodes WHERE " + where + " ORDER BY id LIMIT 1", args).fetchone()

    trunk = find_node("domain=? AND kind='trunk' AND parent_id IS NULL", (domain,))
    if not trunk:
        title = domain + "主线"
        if find_node("title=?", (title,)):
            title = domain + "主线2"
        cur = conn.execute(
            "INSERT INTO kn_nodes(uid,domain,parent_id,kind,title,summary,body,status,source_kind,source_ref,source_note,sort,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (kn._slug_id(title), domain, None, "trunk", title, "AI 自动归类", "", "refined",
             "auto", "", "AI 穿透自动生成", 0, ts, ts))
        trunk = conn.execute("SELECT * FROM kn_nodes WHERE id=?", (cur.lastrowid,)).fetchone()
        kn.log(conn, trunk["id"], "create", "自动识别生成主干「%s」" % title, "auto")
    branch = find_node("domain=? AND kind='branch' AND parent_id=? AND title=?", (domain, trunk["id"], branch_name))
    if not branch:
        cur = conn.execute(
            "INSERT INTO kn_nodes(uid,domain,parent_id,kind,title,summary,body,status,source_kind,source_ref,source_note,sort,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (kn._slug_id(branch_name), domain, trunk["id"], "branch", branch_name, "", "", "refined",
             "auto", "", "AI 穿透自动生成", 0, ts, ts))
        branch = conn.execute("SELECT * FROM kn_nodes WHERE id=?", (cur.lastrowid,)).fetchone()
        kn.log(conn, branch["id"], "create", "自动识别生成枝「%s」" % branch_name, "auto")
    leaf = find_node("source_kind='entry' AND source_ref=? AND kind='leaf'", (str(entry["id"]),))
    if not leaf:
        ltitle = (entry.get("title") or "未命名")[:40]
        if find_node("domain=? AND parent_id=? AND title=?", (domain, branch["id"], ltitle)):
            ltitle = (ltitle[:34] + "·2")
        body = (entry.get("content") or "")[:1200]
        cur = conn.execute(
            "INSERT INTO kn_nodes(uid,domain,parent_id,kind,title,summary,body,status,source_kind,source_ref,source_note,sort,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (kn._slug_id(ltitle), domain, branch["id"], "leaf", ltitle,
             (entry.get("summary") or "")[:200], body, "refined", "entry", str(entry["id"]),
             "AI 穿透归类" + ("，整理#" + str(organize_id) if organize_id else ""), 0, ts, ts))
        leaf = conn.execute("SELECT * FROM kn_nodes WHERE id=?", (cur.lastrowid,)).fetchone()
        kn.log(conn, leaf["id"], "import", "AI 穿透归入知识架构：%s / %s" % (domain, branch_name), "auto")
    # 与同域其它叶子按共同标签补关联
    links_added = 0
    for t in tags or []:
        others = conn.execute(
            "SELECT id FROM kn_nodes WHERE kind='leaf' AND domain=? AND id != ? AND source_ref != '' "
            "AND (summary LIKE ? OR title LIKE ? OR body LIKE ?) LIMIT 4",
            (domain, leaf["id"], "%" + t + "%", "%" + t + "%", "%" + t + "%")).fetchall()
        for o in others:
            if links_added >= 4:
                break
            exists = conn.execute(
                "SELECT 1 FROM kn_links WHERE (src_id=? AND dst_id=?) OR (src_id=? AND dst_id=?)",
                (leaf["id"], o["id"], o["id"], leaf["id"])).fetchone()
            if exists:
                continue
            try:
                kn.add_link(conn, {"src_id": leaf["id"], "dst_id": o["id"], "relation": "implicit",
                                   "label": "共同标签：" + t})
                links_added += 1
            except Exception:
                pass
    conn.commit()
    return {"trunk_id": trunk["id"], "branch_id": branch["id"], "leaf_id": leaf["id"], "links_added": links_added}


def deepen_kn(conn, entry, leaf_id, structure, theses, questions, tags=None):
    """对某篇文档的框架节点再次深入：在叶下长出细枝(结构分支)与花果(论点/问答结论)。幂等。"""
    ts = now()
    node = conn.execute("SELECT * FROM kn_nodes WHERE id=?", (leaf_id,)).fetchone()
    if not node:
        return {"skipped": True}
    domain = node["domain"]
    added = {"twigs": 0, "fruits": 0, "links": 0}

    def add_child(title, kind, body, summary=""):
        title = str(title or "").strip()[:60]
        if not title:
            return None
        ex = conn.execute("SELECT * FROM kn_nodes WHERE parent_id=? AND title=? AND kind=?",
                          (leaf_id, title, kind)).fetchone()
        if ex:
            return ex
        cur = conn.execute(
            "INSERT INTO kn_nodes(uid,domain,parent_id,kind,title,summary,body,status,source_kind,source_ref,source_note,sort,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (kn._slug_id(title), domain, leaf_id, kind, title, (summary or "")[:200], (body or "")[:1200],
             "refined", "auto", str(entry["id"]), "AI 深入拆解 · 整理#" + str(conn.execute("SELECT COALESCE(MAX(id),0) FROM kn_nodes").fetchone()[0]), 0, ts, ts))
        nid = cur.lastrowid
        kn.log(conn, nid, "create", "AI 深入拆解生成%s「%s」" % ({"twig": "细枝", "fruit": "果", "flower": "花"}.get(kind, kind), title), "auto")
        return conn.execute("SELECT * FROM kn_nodes WHERE id=?", (nid,)).fetchone()

    def flatten(node, depth=0):
        if not isinstance(node, dict):
            return []
        out = [str(node.get("title") or "").strip()]
        for ch in node.get("children") or []:
            if isinstance(ch, dict):
                out.extend(flatten(ch, depth + 1))
            elif str(ch).strip():
                out.append(str(ch).strip())
        return out

    kids = structure.get("children") if isinstance(structure, dict) else None
    for ch in (kids or [])[:6]:
        if isinstance(ch, dict):
            title = ch.get("title") or ""
            body = " / ".join(x for x in flatten(ch)[1:8] if x)
        else:
            title, body = str(ch), ""
        if not title:
            continue
        if not body:
            body = "由 AI 依据原文拆解出的分支要点。"
        n = add_child(title, "twig", body)
        if n and n["created_at"] == ts:
            added["twigs"] += 1
    for t in (theses or [])[:4]:
        n = add_child("论点·" + str(t)[:40], "flower", str(t), str(t))
        if n:
            added["twigs"] += 0
    for q in (questions or [])[:3]:
        qt = str(q.get("q") or "")[:40]
        ans = "**问题**：%s\n\n**答案**：%s\n\n**行动**：%s" % (q.get("q") or "", q.get("answer") or "—", q.get("action") or "—")
        n = add_child("果·" + qt, "fruit", ans, ans[:200])
        if n:
            added["fruits"] += 1
    # 与同域叶子建立关联（共同标签）
    for t in (tags or [])[:3]:
        others = conn.execute(
            "SELECT id FROM kn_nodes WHERE kind='leaf' AND domain=? AND id != ? AND source_ref != '' "
            "AND (summary LIKE ? OR title LIKE ? OR body LIKE ?) LIMIT 3",
            (domain, leaf_id, "%" + t + "%", "%" + t + "%", "%" + t + "%")).fetchall()
        for o in others:
            exists = conn.execute(
                "SELECT 1 FROM kn_links WHERE (src_id=? AND dst_id=?) OR (src_id=? AND dst_id=?)",
                (leaf_id, o["id"], o["id"], leaf_id)).fetchone()
            if exists:
                continue
            try:
                kn.add_link(conn, {"src_id": leaf_id, "dst_id": o["id"], "relation": "implicit", "label": "共同标签：" + t})
                added["links"] += 1
            except Exception:
                pass
    conn.commit()
    kn.log(conn, leaf_id, "link", "AI 深入拆解：+%d 细枝 / +%d 果" % (added["twigs"], added["fruits"]), "auto")
    conn.commit()
    return added


# ---------------------------------------------------------------- 穿透单篇
def penetrate(conn, entry_id, use_ai=True, event="penetrate", extra_prompt=""):
    """读取理解一篇文档：分类 / 打标 / 结构树 / 问答（含答案）→ 入库 → 图谱 → 结构图。"""
    ensure(conn)
    entry = db.get_entry(conn, int(entry_id))
    if not entry:
        raise ValueError("条目不存在")
    content = (entry.get("content") or "").strip()
    if len(content) < 12:
        raise ValueError("文本太短（少于 12 字），无法穿透整理")
    cfg = db.get_settings(conn)
    cats = [r["name"] for r in _cat_tree(conn)]
    mode = "offline"
    j = None
    if use_ai and llm.is_configured(cfg):
        if extra_prompt:
            entry2 = dict(entry)
            entry2["content"] = (content + "\n\n【额外要求】" + extra_prompt)[:20000]
        else:
            entry2 = entry
        j, mode = _ai_analysis(cfg, entry2, cats)
    if not j:
        j = _offline_analysis(entry)
    if not use_ai or mode != "ai":
        mode = "offline"
    # 归一化
    summary = str(j.get("summary") or entry.get("summary") or "")[:400]
    category = j.get("category") or (j.get("tags") or ["待整理"])[0] if not isinstance(j.get("category"), list) else "/".join(j.get("category")[:2])
    if isinstance(category, list):
        category = "/".join(category[:2])
    tags = _ensure_tags(conn, j.get("tags") or [])
    structure = j.get("structure") or {"title": entry.get("title") or "文档结构", "children": []}
    if isinstance(structure, list):
        structure = {"title": entry.get("title") or "文档结构", "children": structure}
    if not structure.get("title"):
        structure["title"] = entry.get("title") or "文档结构"
    theses = [str(x)[:200] for x in (j.get("theses") or []) if str(x).strip()][:8]
    questions = []
    for q in j.get("questions") or []:
        if isinstance(q, dict):
            questions.append({
                "q": str(q.get("q") or "").strip()[:200],
                "why": str(q.get("why") or "")[:300],
                "answer": str(q.get("answer") or "").strip(),
                "action": str(q.get("action") or "")[:300],
            })
    questions = [x for x in questions if x["q"]][:8]
    if mode == "ai" and questions:
        questions = _answer_missing(cfg, entry, questions)
    elif mode == "ai" and not questions:
        # 让 AI 生成问答
        prompt = ("请针对下面文档生成 4 个穿透问题并给出完整答案（方法/论证/素材/边界/迁移动作），严格要求每个问题都有答案。"
                  "输出 JSON：{\"questions\":[{\"q\":\"...\",\"why\":\"...\",\"answer\":\"...\",\"action\":\"...\"}]}\n\n"
                  "标题：" + (entry.get("title") or "") + "\n正文：\n" + content[:9000])
        jj, _ = _extract_json(cfg, [{"role": "system", "content": ANALYZE_SYSTEM},
                                    {"role": "user", "content": prompt}], max_tokens=3000)
        if isinstance(jj, dict):
            for q in jj.get("questions") or []:
                if isinstance(q, dict) and q.get("q"):
                    questions.append({"q": str(q.get("q"))[:200], "why": str(q.get("why") or "")[:300],
                                      "answer": str(q.get("answer") or "").strip(),
                                      "action": str(q.get("action") or "")[:300]})
            questions = _answer_missing(cfg, entry, questions[:8])
    connections = [str(x)[:200] for x in (j.get("connections") or []) if str(x).strip()][:5]

    # 分类解析（离线时避免新建垃圾分类：用“待整理”下的关键词分组）
    cat_id = None
    category_path = [p for p in re.split(r"[/>＞|｜]+", str(category)) if p.strip()]
    if mode == "offline":
        kws = tags[:2]
        category_path = ["待整理"] + (kws[:1] if kws else [])
        category = "/".join(category_path)
    try:
        cat_id = resolve_category(conn, category_path)
    except Exception as e:  # noqa: BLE001
        print("[aikb] 分类失败:", e)
    # 更新条目（生成新版本）
    old_tags = entry.get("tags") or []
    tags_changed = set(tags) != set(old_tags)
    if summary != (entry.get("summary") or "") or tags_changed or cat_id:
        db.update_entry(conn, entry_id, summary=summary, category_id=cat_id if cat_id else "__keep__",
                        tags=tags if tags else None, note="AI 知识穿透整理（%s）" % mode)
    entry = db.get_entry(conn, int(entry_id))
    db.save_structure(conn, entry_id, "ai", "structure", structure)

    # 问答文本
    qa_md = "\n\n".join(
        "### %d. %s\n\n**为什么重要**：%s\n\n**答案**：%s\n\n**行动**：%s" % (
            i + 1, q["q"], q.get("why") or "—", q.get("answer") or "—", q.get("action") or "—")
        for i, q in enumerate(questions))
    md_text = "# %s\n\n> 分类：%s ｜ 标签：%s ｜ 模式：%s\n\n## 摘要\n\n%s\n\n## 知识结构\n\n%s\n\n## 核心论点\n\n%s\n\n## 穿透问答\n\n%s\n\n## 跨域关联\n\n%s\n" % (
        entry.get("title") or "未命名", category, "、".join(tags), mode, summary,
        _tree_md(structure), "\n".join("- " + t for t in theses) or "—",
        qa_md or "—", "\n".join("- " + c for c in connections) or "—")
    oid = save_organize(conn, {
        "entry_id": int(entry_id), "title": entry.get("title") or "未命名", "kind": event,
        "category": category, "tags": tags, "summary": summary, "structure": structure,
        "theses": theses, "questions": questions, "answer": qa_md, "content": md_text,
        "qa_log": [], "source": mode, "model": (cfg.get("llm") or {}).get("model", ""),
        "event": event, "status": "done",
    })
    # 写文件到产出文件夹
    d = out_dir()
    safe = _safe(entry.get("title") or "未命名")
    md_path = os.path.join(d, "整理库", safe + ".md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_text)
    record_output(conn, entry.get("title") or safe, "整理文档", "md", md_path,
                  entry_id=entry_id, organize_id=oid)
    # 结构图（PNG）
    try:
        img = diagram.render(structure, "mindmap", title=entry.get("title") or "", subtitle="知识结构 · " + ("AI" if mode == "ai" else "离线"))
        png = diagram.save(img, os.path.join(d, "知识图"), safe + "_结构图", ("png",))[0]
        record_output(conn, entry.get("title") or safe, "知识结构图", "png", png,
                      entry_id=entry_id, organize_id=oid)
    except Exception as e:  # noqa: BLE001
        print("[aikb] 结构图失败:", e)
        png = ""
    # 知识架构
    kres = {}
    try:
        kres = attach_to_kn(conn, entry, category_path, tags, organize_id=oid, structure=structure)
        if event == "deepen" and kres.get("leaf_id"):
            kres["deep"] = deepen_kn(conn, entry, kres["leaf_id"], structure, theses, questions, tags=tags)
    except Exception as e:  # noqa: BLE001
        print("[aikb] 架构挂接失败:", e)
    out = {
        "ok": True, "mode": mode, "organize_id": oid, "entry_id": int(entry_id),
        "category": category, "tags": tags, "summary": summary, "structure": structure,
        "theses": theses, "questions": questions, "connections": connections,
        "files": [{"path": md_path, "name": os.path.basename(md_path), "format": "md"},
                  {"path": png, "name": os.path.basename(png), "format": "png"}] if png else
                 [{"path": md_path, "name": os.path.basename(md_path), "format": "md"}],
        "kn": kres,
    }
    outs = conn.execute("SELECT id,title,kind,format,path FROM outputs WHERE organize_id=? ORDER BY id", (oid,)).fetchall()
    out["outputs"] = [dict(x) for x in outs]
    return out


def _safe(s):
    s = re.sub(r'[\\/:*?"<>|\r\n]+', " ", s or "").strip()
    return s[:60] or "未命名"


def _tree_md(node, depth=0):
    lines = ["  " * depth + "- " + str(node.get("title") or node.get("name") or "")]
    for k in node.get("children") or []:
        lines.append(_tree_md(k, depth + 1))
    return "\n".join(lines)


def penetrate_batch(conn, ids=None, limit=5, only_missing=True):
    ensure(conn)
    if ids:
        todo = [int(x) for x in ids]
    else:
        q = ("SELECT id FROM entries WHERE status='active' AND is_derived=0 AND length(content)>=12 "
             "AND id NOT IN (SELECT entry_id FROM organize WHERE entry_id IS NOT NULL AND kind='penetrate') "
             "ORDER BY updated_at DESC LIMIT ?") if only_missing else \
            "SELECT id FROM entries WHERE status='active' AND is_derived=0 AND length(content)>=12 ORDER BY updated_at DESC LIMIT ?"
        todo = [r[0] for r in conn.execute(q, (limit,)).fetchall()]
    todo = todo[:max(1, min(int(limit), 50))]
    results, errors = [], []
    for eid in todo:
        try:
            r = penetrate(conn, eid)
            results.append({"entry_id": eid, "organize_id": r["organize_id"], "mode": r["mode"],
                            "category": r["category"], "title": conn.execute(
                                "SELECT title FROM entries WHERE id=?", (eid,)).fetchone()[0]})
        except Exception as e:  # noqa: BLE001
            errors.append({"entry_id": eid, "error": str(e)})
    if results:
        try:
            kn.export_vault(conn)
        except Exception:
            pass
    remaining = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE status='active' AND is_derived=0 AND length(content)>=12 "
        "AND id NOT IN (SELECT entry_id FROM organize WHERE entry_id IS NOT NULL AND kind='penetrate')").fetchone()[0]
    return {"processed": len(results), "errors": errors, "results": results, "remaining": remaining}


# ---------------------------------------------------------------- 单篇追问
def ask(conn, organize_id=None, entry_id=None, question="", history=None):
    ensure(conn)
    org = get_organize(conn, organize_id) if organize_id else None
    if org and not entry_id:
        entry_id = org.get("entry_id")
    entry = db.get_entry(conn, int(entry_id)) if entry_id else None
    if not entry and not org:
        raise ValueError("找不到对应的文档或整理记录")
    cfg = db.get_settings(conn)
    if not (question or "").strip():
        raise ValueError("问题不能为空")
    ctx = ""
    if entry:
        ctx = "文档标题：" + (entry.get("title") or "") + "\n文档正文：\n" + (entry.get("content") or "")[:10000]
    if org:
        ctx += "\n\n已有结构：\n" + json.dumps(org.get("structure") or {}, ensure_ascii=False)[:3000]
    answer, mode = "", "offline"
    if llm.is_configured(cfg):
        msgs = [{"role": "system", "content": "你是知识助理。严格基于给定文档回答，给出推理、边界与可执行动作，用中文 Markdown。不确定处标注需核验。"}]
        for h in (history or [])[-6:]:
            if h.get("role") in ("user", "assistant"):
                msgs.append({"role": h["role"], "content": str(h.get("content") or "")[:2000]})
        msgs.append({"role": "user", "content": ctx + "\n\n【问题】" + question})
        out = llm.chat(cfg, msgs, max_tokens=1800, temperature=0.5)
        if out:
            answer, mode = out, "ai"
    if not answer:
        if org:
            answer = "（离线模式）%s\n\n" % (org.get("summary") or "") + "\n\n".join(
                "**%s**\n%s" % (q.get("q"), q.get("answer")) for q in (org.get("questions") or [])[:3])
        else:
            answer = "（离线模式）AI 接口未配置，无法生成回答。请在「设置 → AI 模型」中配置 OpenAI 兼容接口后重试。"
    qa_log = list((org or {}).get("qa_log") or [])
    qa_log.append({"q": question, "a": answer, "mode": mode, "at": now()})
    if org:
        save_organize(conn, {"id": org["id"], "entry_id": org.get("entry_id"), "title": org.get("title", ""),
                             "kind": org.get("kind", "penetrate"), "category": org.get("category", ""),
                             "tags": org.get("tags", []), "summary": org.get("summary", ""),
                             "structure": org.get("structure", {}), "theses": org.get("theses", []),
                             "questions": org.get("questions", []), "answer": org.get("answer", ""),
                             "content": org.get("content", ""), "qa_log": qa_log,
                             "source": org.get("source", ""), "model": org.get("model", ""),
                             "event": org.get("event", ""), "status": org.get("status", "done")})
    return {"answer": answer, "mode": mode, "qa_log": qa_log}


# ---------------------------------------------------------------- 结构图导出
def export_diagram(conn, entry_id=None, organize_id=None, text=None, title=None, tree=None,
                   kind="mindmap", formats=("png",), subtitle=""):
    ensure(conn)
    cfg = db.get_settings(conn)
    org = get_organize(conn, organize_id) if organize_id else None
    entry = None
    if entry_id:
        entry = db.get_entry(conn, int(entry_id))
    if not entry and org and org.get("entry_id"):
        entry = db.get_entry(conn, int(org["entry_id"]))
    if tree is None:
        if org and org.get("structure"):
            tree = org["structure"]
        elif entry:
            latest = db.latest_structure(conn, entry["id"], "structure")
            # DB 里可能既有 ai 也有其它，取最新
            rows = conn.execute("SELECT data FROM structures WHERE entry_id=? AND kind='structure' ORDER BY id DESC LIMIT 1",
                                (entry["id"],)).fetchone()
            if rows:
                try:
                    tree = json.loads(rows["data"])
                except Exception:
                    tree = None
            if not tree:
                # 用内容 + AI 现场生成结构
                content = entry.get("content") or ""
                if llm.is_configured(cfg):
                    j, _ = _ai_analysis(cfg, entry, [r["name"] for r in _cat_tree(conn)])
                    if j:
                        tree = j.get("structure")
                if not tree:
                    tree = _offline_analysis(entry)["structure"]
        elif text:
            if llm.is_configured(cfg):
                ctx = {"title": title or "知识", "content": (text or "")[:12000]}
                j, _ = _ai_analysis(cfg, ctx, [r["name"] for r in _cat_tree(conn)])
                if j:
                    tree = j.get("structure")
            if not tree:
                sents = [s.strip() for s in re.split(r"[。！？\n]", text or "") if len(s.strip()) > 6][:8]
                tree = {"title": title or "知识结构", "children": [
                    {"title": "核心要点", "children": [{"title": s[:40]} for s in sents[:4]]},
                    {"title": "延伸思考", "children": [{"title": "需进一步分析"}]}]}
        else:
            raise ValueError("没有可用的结构化数据")
    title = title or (org.get("title") if org else "") or (entry.get("title") if entry else "") or "知识图"
    kind = kind if kind in diagram.KIND_LABEL else "mindmap"
    img = diagram.render(tree, kind, title=title, subtitle=subtitle)
    d = out_dir()
    sub = os.path.join(d, "知识图", diagram.KIND_LABEL.get(kind, kind))
    fmts = []
    for f in formats or ["png"]:
        f = str(f).lower()
        if f and f not in fmts:
            fmts.append(f)
    # 预览始终保留 png
    if "png" not in fmts:
        fmts.append("png")
    paths = diagram.save(img, sub, title + "_" + diagram.KIND_LABEL.get(kind, kind), tuple(fmts))
    files = []
    for p in paths:
        fmt = os.path.splitext(p)[1].lstrip(".").lower()
        oid = record_output(conn, title, diagram.KIND_LABEL.get(kind, kind), fmt, p,
                            entry_id=(entry["id"] if entry else None),
                            organize_id=(org["id"] if org else None),
                            meta={"kind": kind, "w": img.width, "h": img.height})
        files.append({"output_id": oid, "path": p, "name": os.path.basename(p), "format": fmt,
                      "url": "/api/outputs/%d/file" % oid})
    return {"ok": True, "kind": kind, "kind_label": diagram.KIND_LABEL.get(kind, kind),
            "title": title, "width": img.width, "height": img.height, "files": files}


# ---------------------------------------------------------------- 新会话（智能体）
def search_entries(conn, message, limit=6):
    kws = []
    try:
        kws = textlib.topical_keywords(message, 6) or []
    except Exception:
        kws = []
    kws = [k for k in kws if len(k) >= 2][:4]
    if not kws:
        kws = [s for s in re.split(r"[\s，。？?、,]+", message) if len(s) >= 2][:3]
    conds, args = [], []
    for k in kws:
        conds.append("(title LIKE ? OR content LIKE ? OR summary LIKE ?)")
        args += ["%" + k + "%"] * 3
    if not conds:
        conds = ["(title LIKE ? OR content LIKE ?)"]
        args += ["%" + message[:20] + "%"] * 2
    sql = ("SELECT id,title,summary,category_id,updated_at,substr(content,1,300) AS lead FROM entries "
           "WHERE status='active' AND is_derived=0 AND (" + " OR ".join(conds) + ") ORDER BY updated_at DESC LIMIT ?")
    rows = [dict(r) for r in conn.execute(sql, args + [limit * 4]).fetchall()]
    for r in rows:
        txt = (r.get("title") or "") + (r.get("summary") or "") + (r.get("lead") or "")
        r["score"] = sum(1 for k in kws if k in txt)
    rows.sort(key=lambda r: -r.get("score", 0))
    return rows[:limit]


def _keyword_diagram_kind(msg, default="mindmap"):
    if "逻辑图" in msg or "逻辑" in msg and "图" in msg:
        return "logic"
    if "路径" in msg or "步骤" in msg or "流程" in msg:
        return "path"
    if "图谱" in msg or "网络" in msg or "关系" in msg:
        return "graph"
    if "结构图" in msg or "框架" in msg:
        return "structure"
    if "思维导图" in msg or "导图" in msg:
        return "mindmap"
    return default


AGENT_SYSTEM = (
    "你是「助跑AI 文本知识库」的智能体。用户会提出想要的知识或要生成的图。"
    "你必须优先调用/引用知识库中的相关条目内容，必要时给出自己的推理；"
    "把知识具现成结构图数据。严格输出一个 JSON 对象，不要输出其它文字：\n"
    '{"reply":"给用户的回答（Markdown，说明依据与结论）",'
    '"title":"图的标题（简短）",'
    '"diagram_kind":"mindmap|logic|structure|graph|path 之一（与用户要求一致）",'
    '"structure":{"title":"中心主题","children":[{"title":"分支","note":"说明","children":[...]}]},'
    '"sources":[引用的条目 id 数组],'
    '"reader":{"theme":"day|night|paper|mist|custom","bg":"#rrggbb","fg":"#rrggbb","font":"system|song|kai|hei|mono","size":17,"lineHeight":1.9}}'
    "（只有用户要求修改阅读背景/字体/颜色/排版时才填 reader，否则省略）"
)

_READER_COLOR_WORDS = {
    "白色": "#ffffff", "白底": "#ffffff", "白": "#ffffff", "米色": "#fbf6ea", "米黄": "#fbf6ea",
    "暖黄": "#fbf1d9", "淡黄": "#fdf6e3", "浅黄": "#fdf6e3", "淡绿": "#eef5ef", "浅绿": "#eef5ef",
    "护眼绿": "#c7edcc", "豆沙绿": "#c7edcc", "浅青": "#eef5f4", "青色": "#eef5f4",
    "浅蓝": "#eaf2fb", "淡蓝": "#eaf2fb", "蓝色": "#eaf2fb", "浅粉": "#fbeef0", "粉色": "#fbeef0",
    "浅灰": "#f2f2f2", "灰色": "#f2f2f2", "灰": "#f2f2f2", "黑色": "#111111", "黑": "#111111",
}


def _color_in(seg):
    if not seg:
        return ""
    m = re.search(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", seg)
    if m:
        c = m.group(0)
        if len(c) == 4:
            c = "#" + "".join(ch * 2 for ch in c[1:])
        return c.lower()
    for w in sorted(_READER_COLOR_WORDS, key=len, reverse=True):
        if w in seg:
            return _READER_COLOR_WORDS[w]
    return ""


def parse_reader_request(message):
    """识别用户对新会话中“阅读外观”的自然语言指令，返回 reader 设置片段。"""
    msg = (message or "").strip()
    if not msg:
        return None
    if not re.search(r"阅读|背景|底色|字体|字号|字大|字小|行距|行高|排版|主题|文字色|字色|前景|"
                     r"白天|黑夜|夜间|夜读|暗黑|深色|浅色|亮色|纸感|雾青|护眼|配色|颜色", msg):
        return None
    upd = {}
    # 主题
    theme = ""
    if re.search(r"白天|日间|浅色|亮色|白底|白色背景|白背景|日间模式", msg):
        theme = "day"
    elif re.search(r"夜读|黑夜|夜间|暗黑|深色|暗色|黑底|黑色背景|深色模式|黑背景", msg):
        theme = "night"
    elif re.search(r"纸感|纸张|羊皮纸|纸感背景", msg):
        theme = "paper"
    elif re.search(r"雾青", msg):
        theme = "mist"
    # 背景色 / 文字色
    bg_seg = ""
    fg_seg = ""
    m = re.search(r"(?:背景|底色|页面)(?:颜色|色)?\s*(?:改成|换成|改为|调成|设成|用|设为|为|是|:|：)?\s*([^，。；;\n]{0,24})", msg)
    if m:
        bg_seg = m.group(1)
    m = re.search(r"(?:文字|字体|字)(?:颜色|色)\s*(?:改成|换成|改为|调成|设成|用|设为|为|是|:|：)?\s*([^，。；;\n]{0,24})", msg)
    if m:
        fg_seg = m.group(1)
    if not fg_seg:
        m = re.search(r"(?:文字|字色|前景)(?:改成|换成|改为|调成|用|设为)?\s*([#a-zA-Z0-9\u4e00-\u9fff]{1,10})", msg)
        if m and ("文字" in msg or "字色" in msg):
            fg_seg = m.group(1)
    bg = _color_in(bg_seg)
    fg = _color_in(fg_seg)
    if bg:
        upd["bg"] = bg
    if fg:
        upd["fg"] = fg
    if bg or fg:
        theme = "custom"
    if theme:
        upd["theme"] = theme
    # 字体
    if re.search(r"宋体|衬线|明朝", msg):
        upd["font"] = "song"
    elif re.search(r"楷体|楷书", msg):
        upd["font"] = "kai"
    elif re.search(r"等宽|mono|代码字体", msg, re.I):
        upd["font"] = "mono"
    elif re.search(r"黑体|雅黑|苹方|无衬线", msg):
        upd["font"] = "hei"
    elif re.search(r"系统字体|默认字体", msg):
        upd["font"] = "system"
    # 字号
    m = re.search(r"(?:字号|字体大?小|字大小|大小|字体)\s*(?:改成|换成|改为|调到|调成|设为|设成|用)?\s*(\d{1,2})\s*(?:px|号|pt)?", msg)
    if m and re.search(r"字号|字体大?小|大小", msg):
        upd["size"] = max(12, min(32, int(m.group(1))))
    elif re.search(r"字号|字体", msg) and re.search(r"大一点|大点|调大|变大|放大", msg):
        upd["size_delta"] = 2
    elif re.search(r"字号|字体", msg) and re.search(r"小一点|小点|调小|变小|缩小", msg):
        upd["size_delta"] = -2
    # 行距 / 宽度
    if re.search(r"行距|行高", msg):
        if re.search(r"大一点|大点|调大|变大|宽松|放宽|加宽", msg):
            upd["lineHeight"] = 2.2
        elif re.search(r"小一点|小点|调小|变小|紧凑|收紧", msg):
            upd["lineHeight"] = 1.7
        else:
            m = re.search(r"(?:行距|行高)\s*(?:改成|换成|改为|调到|设为)?\s*(\d(?:\.\d{1,2})?)", msg)
            if m:
                upd["lineHeight"] = max(1.2, min(3.0, float(m.group(1))))
    if re.search(r"宽度|页面宽|宽一点|窄一点|宽点|窄点", msg):
        if re.search(r"宽一点|宽点|加宽|调宽|变宽", msg):
            upd["width"] = 900
        elif re.search(r"窄一点|窄点|调窄|变窄", msg):
            upd["width"] = 640
    return upd or None


def _apply_reader(cfg, upd):
    cur = dict(cfg.get("reader") or {})
    cur.setdefault("theme", "day")
    cur.setdefault("size", 17)
    cur.setdefault("font", "system")
    cur.setdefault("bg", "")
    cur.setdefault("fg", "")
    cur.setdefault("width", 760)
    cur.setdefault("lineHeight", 1.9)
    for k, v in (upd or {}).items():
        if k == "size_delta":
            cur["size"] = max(12, min(32, int(cur.get("size", 17)) + int(v)))
        elif k in ("size", "width", "lineHeight", "theme", "font", "bg", "fg"):
            cur[k] = v
    cfg["reader"] = cur
    return cur


def agent_chat(conn, message, history=None, entry_ids=None, attach_text="", diagram_kind=None,
               formats=("png",), event="agent"):
    ensure(conn)
    cfg = db.get_settings(conn)
    message = (message or "").strip()
    if not message and not attach_text and not entry_ids:
        raise ValueError("请输入你想了解或生成的知识内容")
    # 0) 新会话里的“阅读外观”指令：直接改阅读设置并回复
    reader_req = parse_reader_request(message)
    reader_changed = False
    if reader_req:
        cur = _apply_reader(cfg, reader_req)
        db.save_config(cfg)
        reader_changed = True
        pure = len(message) <= 44 and not re.search(
            r"总结|生成|结构图|导图|脑图|盘点|梳理|知识库|检索|回答|解释|讲讲|介绍|列出|整理成", message)
        if pure:
            th = {"day": "白天", "night": "夜读", "paper": "纸感", "mist": "雾青", "custom": "自定义"}
            reply = ("已调整好阅读外观：**%s** 主题，背景 `%s`、文字 `%s`，字号 %s，行高 %s，宽度 %s。\n\n"
                     "回到「沉浸阅读」即可生效；以后也可以直接在阅读页右上角「自定义…」继续微调。") % (
                th.get(cur.get("theme"), cur.get("theme")), cur.get("bg") or "主题默认",
                cur.get("fg") or "主题默认", cur.get("size"), cur.get("lineHeight"), cur.get("width"))
            try:
                logp = os.path.join(out_dir(), "会话记录", "会话_%s.md" % datetime.date.today().strftime("%Y%m%d"))
                os.makedirs(os.path.dirname(logp), exist_ok=True)
                with open(logp, "a", encoding="utf-8") as f:
                    f.write("\n\n---\n\n### %s\n\n**我**：%s\n\n**智能体**：\n\n%s\n" % (
                        datetime.datetime.now().strftime("%H:%M:%S"), message, reply))
            except Exception:
                pass
            return {"ok": True, "mode": "ai", "organize_id": None, "reply": reply,
                    "title": "阅读外观已更新", "diagram_kind": "", "kind_label": "",
                    "structure": None, "sources": [], "files": [], "preview": "",
                    "ui_action": {"type": "reader_theme", "reader": cur}}
    # 1) 收集素材：显式选择的条目 + 搜索命中的条目 + 粘贴/拖入的文本
    entries = []
    seen = set()
    if entry_ids:
        for eid in entry_ids[:6]:
            e = db.get_entry(conn, int(eid))
            if e and e["id"] not in seen:
                entries.append(e)
                seen.add(e["id"])
    if len(entries) < 4 and message:
        for r in search_entries(conn, message, limit=6):
            if r["id"] not in seen:
                e = db.get_entry(conn, r["id"])
                if e:
                    entries.append(e)
                    seen.add(e["id"])
            if len(entries) >= 5:
                break
    entries = entries[:5]
    ctx_parts = []
    for e in entries:
        ctx_parts.append("【条目 #%d】%s\n摘要：%s\n正文节选：\n%s" % (
            e["id"], e.get("title") or "", e.get("summary") or "", (e.get("content") or "")[:1600]))
    if attach_text:
        ctx_parts.append("【用户本次拖入/粘贴的文本】\n" + attach_text[:6000])
    ctx = "\n\n".join(ctx_parts) or "（知识库中没有检索到相关条目，请基于一般知识回答并提示用户可导入相关材料）"
    hist_msgs = []
    for h in (history or [])[-6:]:
        if h.get("role") in ("user", "assistant"):
            hist_msgs.append({"role": h["role"], "content": str(h.get("content") or "")[:1500]})
    req_kind = diagram_kind or _keyword_diagram_kind(message)
    j, raw = None, ""
    j = None
    if llm.is_configured(cfg):
        prompt = ("用户请求：" + (message or "把素材整理成知识图") +
                  "\n\n可用知识库素材：\n" + ctx +
                  "\n\n" + ("额外要求：图类型倾向 " + diagram.KIND_LABEL.get(req_kind, "") if req_kind else ""))
        msgs = [{"role": "system", "content": AGENT_SYSTEM}] + hist_msgs + [{"role": "user", "content": prompt}]
        j, raw = _extract_json(cfg, msgs, max_tokens=4000, temperature=0.45)
    mode = "ai" if j else "offline"
    if j and isinstance(j.get("reader"), dict):
        cur = _apply_reader(cfg, j.get("reader"))
        db.save_config(cfg)
        reader_changed = True
    if j:
        reply = str(j.get("reply") or "").strip()
        title = str(j.get("title") or "").strip()[:60]
        structure = j.get("structure")
        if isinstance(structure, list):
            structure = {"title": title or "知识结构", "children": structure}
        if not isinstance(structure, dict) or not structure.get("children"):
            structure = None
        req_kind = j.get("diagram_kind") if j.get("diagram_kind") in diagram.KIND_LABEL else req_kind
        sources = [int(x) for x in (j.get("sources") or []) if str(x).isdigit()]
    else:
        reply = ""
        structure = None
        title = ""
        sources = [e["id"] for e in entries]
    if not structure:
        # 离线组装：以命中的条目作为分支
        branches = []
        for e in entries[:5]:
            kids = []
            try:
                st = textlib.storm(e) or {}
                for t in (st.get("theses") or [])[:3]:
                    kids.append({"title": str(t)[:44]})
            except Exception:
                pass
            if not kids:
                sents = [s.strip() for s in re.split(r"[。！？\n]", e.get("content") or "") if 8 < len(s.strip())][:3]
                kids = [{"title": s[:44]} for s in sents]
            branches.append({"title": (e.get("title") or "未命名")[:40], "note": (e.get("summary") or "")[:60],
                             "children": kids})
        if attach_text and not entries:
            sents = [s.strip() for s in re.split(r"[。！？\n]", attach_text) if len(s.strip()) > 6][:8]
            branches = [{"title": "要点", "children": [{"title": s[:44]} for s in sents[:4]]},
                        {"title": "延伸", "children": [{"title": "结合知识库进一步分析"}]}]
        if not branches:
            branches = [{"title": "未检索到直接相关的知识库内容", "children": [
                {"title": "可先导入相关文档或改用更具体的关键词"}]}]
        structure = {"title": title or (message[:30] if message else "知识结构"), "children": branches}
        if not reply:
            if entries:
                reply = "已在知识库中检索到 %d 篇相关条目，并把它们整理成了%s：\n\n" % (
                    len(entries), diagram.KIND_LABEL.get(req_kind, "知识图")) + "\n".join(
                    "- 《%s》" % (e.get("title") or "") for e in entries) + "\n\n（离线模式：可在「设置 → AI 模型」接入 API 后获得完整解答）"
            else:
                reply = "没有在本地知识库检索到直接匹配的条目。下面先给出一个基础结构，建议导入相关文档或用更具体的关键词再问一次。"
    title = title or (structure.get("title") or "知识图")[:60]
    # 生成图文件
    img = diagram.render(structure, req_kind, title=title, subtitle="智能体生成")
    d = out_dir()
    sub = os.path.join(d, "知识图", diagram.KIND_LABEL.get(req_kind, req_kind))
    fmts = list(formats or ["png"])
    if "png" not in fmts:
        fmts.append("png")
    paths = diagram.save(img, sub, title, tuple(fmts))
    oid = save_organize(conn, {
        "entry_id": entries[0]["id"] if entries else None, "title": title, "kind": "agent",
        "category": "智能体会话", "tags": [], "summary": reply[:300], "structure": structure,
        "theses": [], "questions": [], "answer": reply, "content": reply,
        "source": mode, "model": (cfg.get("llm") or {}).get("model", ""), "event": event, "status": "done",
    })
    files = []
    for p in paths:
        fmt = os.path.splitext(p)[1].lstrip(".").lower()
        outid = record_output(conn, title, "智能体 · " + diagram.KIND_LABEL.get(req_kind, req_kind),
                              fmt, p, entry_id=(entries[0]["id"] if entries else None), organize_id=oid,
                              meta={"kind": req_kind, "w": img.width, "h": img.height})
        files.append({"output_id": outid, "path": p, "name": os.path.basename(p), "format": fmt,
                      "url": "/api/outputs/%d/file" % outid})
    # 会话记录
    try:
        logp = os.path.join(d, "会话记录", "会话_%s.md" % datetime.date.today().strftime("%Y%m%d"))
        with open(logp, "a", encoding="utf-8") as f:
            f.write("\n\n---\n\n### %s\n\n**我**：%s\n\n**智能体**（%s）：\n\n%s\n\n图：%s\n" % (
                datetime.datetime.now().strftime("%H:%M:%S"), message or "（拖入素材）",
                "AI" if mode == "ai" else "离线", reply, "、".join(os.path.basename(p) for p in paths)))
    except Exception:
        pass
    return {
        "ok": True, "mode": mode, "organize_id": oid, "reply": reply, "title": title,
        "diagram_kind": req_kind, "kind_label": diagram.KIND_LABEL.get(req_kind, req_kind),
        "structure": structure, "sources": [{"id": e["id"], "title": e.get("title") or ""} for e in entries],
        "files": files, "preview": files[0]["url"] if files else "",
        "ui_action": {"type": "reader_theme", "reader": cfg.get("reader") or {}} if reader_changed else None,
    }


# ---------------------------------------------------------------- 输出列表 / 文件
def list_outputs(conn, limit=300):
    ensure(conn)
    rows = conn.execute("SELECT * FROM outputs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["file_url"] = "/api/outputs/%d/file" % d["id"]
        d["exists"] = os.path.isfile(d.get("path") or "")
        out.append(d)
    return out


def delete_output(conn, oid):
    r = conn.execute("SELECT path FROM outputs WHERE id=?", (oid,)).fetchone()
    if not r:
        return None
    p = r["path"]
    conn.execute("DELETE FROM outputs WHERE id=?", (oid,))
    conn.commit()
    try:
        if p and os.path.isfile(p) and os.path.abspath(p).lower().startswith(os.path.abspath(out_dir()).lower() + os.sep):
            os.remove(p)
    except Exception:
        pass
    return {"ok": True}


# ---------------------------------------------------------------- 全量扫描：内容识别 + 自动归类
SCAN_SYSTEM = (
    "你是一名严谨的知识分类与内容识别专家。你要通读整篇文件（标题、正文、标签等），判断文件在讲什么、"
    "属于什么知识分类。只依据文件内容，不确定处如实说明；严格输出一个合法 JSON 对象，不要输出任何其它文字。"
)

SCAN_PROMPT = """请阅读下面的文件，完成「内容识别 + 归类」：

{{
 "title": "识别出的核心主题（≤24字）",
 "content_type": "内容类型，如：教程/观点/案例/新闻/笔记/工具说明/访谈/其他",
 "summary": "80~150 字的全文内容概括",
 "category": "分类路径，格式 一级分类/二级分类（最多两级）；若现有分类中有合适的必须直接沿用现有分类名（不要重复造同名分类），只有确实没有合适分类时才新建",
 "tags": ["标签1", "标签2", "标签3"],
 "confidence": 0.0~1.0 之间的小数（分类置信度）
}}

现有分类（优先复用）：
{categories}

文件标题：{title}
文件内容（最多 15000 字）：
{content}
"""


def _cat_path_map(conn):
    rows = _cat_tree(conn)
    by_id = {r["id"]: r for r in rows}

    def path(r):
        parts = [r["name"]]
        p = r.get("parent_id")
        guard = 0
        while p and p in by_id and guard < 6:
            parts.append(by_id[p]["name"])
            p = by_id[p].get("parent_id")
            guard += 1
        return "/".join(reversed(parts))

    m = {r["id"]: path(r) for r in rows}
    ordered = sorted(m.values(), key=lambda x: (x.count("/"), x))
    return m, ordered


def _scan_offline(entry):
    title = entry.get("title") or ""
    content = entry.get("content") or ""
    tags = _offline_tags(content, title)
    summary = (entry.get("summary") or "").strip()
    if not summary:
        sents = [x.strip() for x in re.split(r"[。！？\n]", content) if len(x.strip()) > 8]
        summary = "。".join(sents[:2])[:160]
        if summary and not summary.endswith("。"):
            summary += "。"
    return {
        "title": title[:24], "content_type": "其他", "summary": summary,
        "category": "/".join(tags[:2]) if tags else "待整理",
        "tags": tags, "confidence": 0,
    }


def scan_plan(conn):
    """全量扫描前的计划/统计。"""
    ensure(conn)
    g = lambda sql: conn.execute(sql).fetchone()[0]
    total = g("SELECT COUNT(*) FROM entries")
    uncat = g("SELECT COUNT(*) FROM entries WHERE category_id IS NULL")
    no_sum = g("SELECT COUNT(*) FROM entries WHERE COALESCE(TRIM(summary), '') = ''")
    scanned = g("SELECT COUNT(DISTINCT entry_id) FROM organize WHERE kind IN ('scan','penetrate','deepen') AND entry_id IS NOT NULL")
    cats = g("SELECT COUNT(*) FROM categories")
    cfg = db.get_settings(conn)
    return {"total": total, "uncategorized": uncat, "unscanned": max(0, total - scanned),
            "no_summary": no_sum, "categories": cats,
            "ai_configured": bool(llm.is_configured(cfg)),
            "model": (cfg.get("llm") or {}).get("model") or ""}


def classify_entry(conn, entry, use_ai=True, record=True):
    """识别一篇文件内容并归类；没有合适分类时自动新建分类。返回 item。"""
    ensure(conn)
    cfg = db.get_settings(conn)
    content = (entry.get("content") or "").strip()
    cmap, ordered = _cat_path_map(conn)
    before_ids = set(cmap.keys())
    j = None
    mode = "offline"
    if use_ai and llm.is_configured(cfg):
        msgs = [
            {"role": "system", "content": SCAN_SYSTEM},
            {"role": "user", "content": SCAN_PROMPT.format(
                categories="、".join(ordered[:180]) or "（暂无分类）",
                title=entry.get("title") or "", content=content[:15000])},
        ]
        j, raw = _extract_json(cfg, msgs, max_tokens=1600, temperature=0.2)
        if isinstance(j, dict):
            mode = "ai"
    if not isinstance(j, dict):
        j, mode = _scan_offline(entry), "offline"
    summary = str(j.get("summary") or entry.get("summary") or "")[:300]
    ctype = str(j.get("content_type") or "")[:30]
    tags = _ensure_tags(conn, j.get("tags") or [])
    cat = j.get("category")
    if isinstance(cat, (list, tuple)):
        cat = "/".join(str(x) for x in cat[:2])
    cat = str(cat or "").strip()
    if mode == "offline" or not cat:
        base = tags[:2] if tags else ["待整理"]
        if mode == "offline":
            cat = "/".join(base[:2])
    parts = [x.strip()[:24] for x in re.split(r"[/>＞|｜、]+", cat) if x.strip()][:2]
    cat = "/".join(parts) or "待整理"
    cat_id = None
    try:
        cat_id = resolve_category(conn, parts or ["待整理"])
    except Exception as e:  # noqa: BLE001
        print("[aikb] 扫描分类失败:", e)
    cmap2, _ = _cat_path_map(conn)
    new_cats = [cmap2[i] for i in cmap2 if i not in before_ids]
    final_path = cmap2.get(cat_id) if cat_id else cat
    old_tags = entry.get("tags") or []
    changed = (summary != (entry.get("summary") or "") or set(tags) != set(old_tags) or cat_id)
    if changed and cat_id:
        db.update_entry(conn, entry["id"], summary=summary, category_id=cat_id,
                        tags=tags if tags else None, note="AI 内容识别归类（%s）" % mode)
    elif changed and cat_id is None and summary != (entry.get("summary") or ""):
        db.update_entry(conn, entry["id"], summary=summary, note="AI 内容识别归类（%s）" % mode)
    md_text = ("# %s\n\n> 内容类型：%s ｜ 分类：%s ｜ 标签：%s ｜ 模式：%s ｜ 置信度：%s\n\n## 内容概括\n\n%s\n" % (
        entry.get("title") or "未命名", ctype or "—", final_path or "—", "、".join(tags) or "—",
        mode, j.get("confidence", "—"), summary))
    oid = None
    if record:
        try:
            oid = save_organize(conn, {
                "entry_id": int(entry["id"]), "title": entry.get("title") or "未命名", "kind": "scan",
                "category": final_path or cat, "tags": tags, "summary": summary, "content": md_text,
                "source": mode, "model": (cfg.get("llm") or {}).get("model", "") if mode == "ai" else "",
                "event": "scan", "status": "done",
            })
        except Exception as e:  # noqa: BLE001
            print("[aikb] 扫描记录失败:", e)
    return {
        "entry_id": int(entry["id"]), "title": entry.get("title") or "", "source_title": entry.get("title") or "",
        "category": final_path or cat, "category_id": cat_id, "creates": new_cats,
        "tags": tags, "summary": summary, "content_type": ctype,
        "mode": mode, "confidence": j.get("confidence"), "organize_id": oid, "ok": True,
    }


def scan_entries(conn, scope="all", offset=0, limit=8, full=False, use_ai=True):
    """分批扫描：识别每个文件内容 → 自动分类（缺则新建）→ 返回本批报告。"""
    ensure(conn)
    scope = (scope or "all").lower()
    if scope == "uncategorized":
        where = "WHERE e.category_id IS NULL"
    elif scope == "unscanned":
        where = ("WHERE NOT EXISTS (SELECT 1 FROM organize o WHERE o.entry_id = e.id "
                 "AND o.kind IN ('scan','penetrate','deepen'))")
    else:
        where = ""
    total = conn.execute("SELECT COUNT(*) FROM entries e " + where).fetchone()[0]
    rows = conn.execute("SELECT e.id FROM entries e " + where + " ORDER BY e.id ASC LIMIT ? OFFSET ?",
                        (int(limit), int(offset))).fetchall()
    items, failed = [], []
    newc = {}
    for r in rows:
        eid = int(r["id"])
        entry = db.get_entry(conn, eid)
        if not entry:
            failed.append({"entry_id": eid, "title": "", "error": "条目不存在"})
            continue
        try:
            if full:
                before = set(_cat_path_map(conn)[0].keys())
                res = penetrate(conn, eid, use_ai=use_ai)
                cmap2 = _cat_path_map(conn)[0]
                creates = [cmap2[i] for i in cmap2 if i not in before]
                it = {"entry_id": eid, "title": entry.get("title") or "", "source_title": entry.get("title") or "",
                      "category": res.get("category") or "", "category_id": None, "creates": creates,
                      "tags": res.get("tags") or [], "summary": (res.get("summary") or "")[:300],
                      "content_type": "深度穿透", "mode": res.get("mode") or "ai",
                      "confidence": None, "organize_id": res.get("organize_id"), "ok": True}
            else:
                it = classify_entry(conn, entry, use_ai=use_ai)
        except Exception as e:  # noqa: BLE001
            failed.append({"entry_id": eid, "title": entry.get("title") or "", "error": str(e)[:200]})
            continue
        items.append(it)
        for c in it.get("creates") or []:
            newc[c] = newc.get(c, 0) + 1
    processed = len(items) + len(failed)
    done = (int(offset) + processed) >= int(total) or len(rows) < int(limit)
    return {"ok": True, "scope": scope, "total": int(total), "offset": int(offset),
            "processed": processed, "done": bool(done), "items": items, "failed": failed,
            "new_categories": [{"name": k, "count": v} for k, v in newc.items()],
            "ai_configured": bool(llm.is_configured(db.get_settings(conn)))}
