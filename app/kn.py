# -*- coding: utf-8 -*-
"""知识架构：组织架构树 + 思维逻辑图（根系） + 融合/批注 + Obsidian 兼容库导出。

设计来源（Obsidian 的知识架构体系，见 知识架构设计.md）：
  * 原子笔记：一个知识节点 = 一篇 Markdown 笔记 + 属性(properties)
  * 双向链接：节点之间用显性(explicit)/隐性(implicit)/跨域(cross)/融合(merge) 链接
  * 本地优先：SQLite 存索引，同时镜像成纯文本 vault/（.md + .canvas），可直接用 Obsidian 打开
  * JSON Canvas：思维逻辑图的坐标/边导出为 .canvas，Obsidian 原生可读
  * 批注溯源：每次新增/修改/关联/融合都写 kn_log，记录 来自哪、何时、怎么加的
"""
import os
import re
import json
import sqlite3
import threading

import db
import textlib

VAULT_DIR = os.path.join(db.BASE_DIR, "文件库", "02_知识架构", "Obsidian库")

# 串行化 vault 镜像导出：多个请求线程/后台任务并发导出时会互相删改 .md，用一把可重入锁兜住。
_EXPORT_LOCK = threading.RLock()

KINDS = {
    "trunk": "主干", "branch": "枝", "twig": "细枝", "leaf": "叶",
    "flower": "花", "fruit": "果", "mainroot": "主根", "rootlet": "细根",
}
ROOT_KINDS = {"mainroot", "rootlet"}
RELATIONS = {"explicit": "显性", "implicit": "隐性", "cross": "跨域交叠", "merge": "融合来源"}
SOURCE_KINDS = {"manual": "手动新建", "entry": "文本库导入", "merge": "融合生成", "vault": "外部导入", "mas": "流水线产出"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS kn_nodes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uid TEXT UNIQUE,
  domain TEXT NOT NULL DEFAULT '',
  parent_id INTEGER,
  kind TEXT NOT NULL DEFAULT 'branch',
  title TEXT NOT NULL,
  summary TEXT DEFAULT '',
  body TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'refined',
  source_kind TEXT DEFAULT 'manual',
  source_ref TEXT DEFAULT '',
  source_note TEXT DEFAULT '',
  sort INTEGER DEFAULT 0,
  created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS kn_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  src_id INTEGER NOT NULL,
  dst_id INTEGER NOT NULL,
  relation TEXT NOT NULL DEFAULT 'explicit',
  label TEXT DEFAULT '',
  note TEXT DEFAULT '',
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS kn_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  node_id INTEGER,
  action TEXT NOT NULL,
  detail TEXT DEFAULT '',
  actor TEXT DEFAULT 'user',
  created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_kn_parent ON kn_nodes(parent_id);
CREATE INDEX IF NOT EXISTS idx_kn_domain ON kn_nodes(domain);
CREATE INDEX IF NOT EXISTS idx_kn_links_src ON kn_links(src_id);
CREATE INDEX IF NOT EXISTS idx_kn_links_dst ON kn_links(dst_id);
CREATE INDEX IF NOT EXISTS idx_kn_log_node ON kn_log(node_id);
"""


def now():
    return db.now_iso()


def _slug_id(title):
    base = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", (title or "node")).strip("-")[:30] or "node"
    return base + "-" + os.urandom(3).hex()


def _safe_fn(s):
    s = re.sub(r'[\\/:*?"<>|\r\n]+', " ", s or "").strip() or "node"
    return s[:60]


def ensure(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def log(conn, node_id, action, detail="", actor="user"):
    conn.execute("INSERT INTO kn_log(node_id, action, detail, actor, created_at) VALUES(?,?,?,?,?)",
                 (node_id, action, detail, actor, now()))


def node_row(r, links_out=None, links_in=None, log_count=0):
    d = dict(r)
    d["kind_label"] = KINDS.get(d.get("kind"), d.get("kind"))
    d["source_label"] = SOURCE_KINDS.get(d.get("source_kind"), d.get("source_kind"))
    if links_out is not None:
        d["links_out"] = links_out
    if links_in is not None:
        d["links_in"] = links_in
    d["log_count"] = log_count
    return d


# ---------------------------------------------------------------- CRUD
def create_node(conn, data):
    ensure(conn)
    title = (data.get("title") or "").strip()
    if not title:
        raise ValueError("标题不能为空")
    domain = (data.get("domain") or "").strip()
    if not domain:
        raise ValueError("必须指定所属领域（组织架构的哪个板块）")
    parent_id = data.get("parent_id")
    parent_id = int(parent_id) if parent_id not in (None, "", 0, "0") else None
    if parent_id is not None:
        if not conn.execute("SELECT 1 FROM kn_nodes WHERE id=?", (parent_id,)).fetchone():
            raise ValueError("父节点不存在")
    kind = data.get("kind") or ("trunk" if parent_id is None else "branch")
    if kind not in KINDS:
        raise ValueError("未知节点类型：%s" % kind)
    status = data.get("status") or "refined"
    if status not in ("draft", "refined"):
        status = "refined"
    ts = now()
    uid = _slug_id(title)
    sk = data.get("source_kind") or "manual"
    ref = data.get("source_ref") or ""
    note = data.get("source_note") or ""
    cur = conn.execute(
        "INSERT INTO kn_nodes(uid,domain,parent_id,kind,title,summary,body,status,source_kind,source_ref,source_note,sort,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (uid, domain, parent_id, kind, title, data.get("summary") or "", data.get("body") or "",
         status, sk, str(ref), note, int(data.get("sort") or 0), ts, ts))
    nid = cur.lastrowid
    how = "手动新建" if sk == "manual" else ("由文本库条目 #%s 导入" % ref if sk == "entry" else SOURCE_KINDS.get(sk, sk))
    detail = "新建节点「%s」，领域：%s，类型：%s，%s" % (title, domain, KINDS.get(kind, kind),
                                                "状态：待凝练（未入树）" if status == "draft" else "状态：已凝练入树")
    if note:
        detail += "；说明：" + note
    log(conn, nid, "create", detail, data.get("actor") or "user")
    conn.commit()
    export_vault(conn)
    return get_node(conn, nid)


def get_node(conn, nid):
    ensure(conn)
    r = conn.execute("SELECT * FROM kn_nodes WHERE id=?", (nid,)).fetchone()
    if not r:
        return None
    outs = conn.execute(
        "SELECT l.*, n.title AS other_title, n.domain AS other_domain FROM kn_links l JOIN kn_nodes n ON n.id=l.dst_id WHERE l.src_id=? ORDER BY l.id", (nid,)).fetchall()
    ins = conn.execute(
        "SELECT l.*, n.title AS other_title, n.domain AS other_domain FROM kn_links l JOIN kn_nodes n ON n.id=l.src_id WHERE l.dst_id=? ORDER BY l.id", (nid,)).fetchall()
    lc = conn.execute("SELECT COUNT(*) FROM kn_log WHERE node_id=?", (nid,)).fetchone()[0]
    return node_row(r, [dict(x) for x in outs], [dict(x) for x in ins], lc)


def update_node(conn, nid, data):
    ensure(conn)
    r = conn.execute("SELECT * FROM kn_nodes WHERE id=?", (nid,)).fetchone()
    if not r:
        return None
    allowed = {"title", "summary", "body", "domain", "kind", "parent_id", "sort", "status"}
    sets, vals, changes = [], [], []
    for k in allowed:
        if k in data:
            v = data[k]
            if k == "title":
                v = (v or "").strip()
                if not v:
                    raise ValueError("标题不能为空")
            if k == "parent_id":
                v = int(v) if v not in (None, "", 0, "0") else None
                if v is not None and v != r["parent_id"]:
                    # 防止把节点挂到自己的后代下面
                    cur = v
                    while cur:
                        if cur == nid:
                            raise ValueError("不能把节点移到自己的子树里")
                        row = conn.execute("SELECT parent_id FROM kn_nodes WHERE id=?", (cur,)).fetchone()
                        cur = row["parent_id"] if row else None
            if k == "kind" and v not in KINDS:
                raise ValueError("未知节点类型：%s" % v)
            if k in ("parent_id", "sort"):
                try:
                    v = int(v) if v is not None else None
                except Exception:
                    v = None
            if r[k] != v:
                sets.append(k + "=?")
                vals.append(v)
                changes.append("%s:%s" % (k, "→" + (KINDS.get(v, str(v)) if k == "kind" else str(v))))
    if sets:
        sets.append("updated_at=?")
        vals.append(now())
        vals.append(nid)
        conn.execute("UPDATE kn_nodes SET " + ",".join(sets) + " WHERE id=?", vals)
        log(conn, nid, "update", "修改 " + "；".join(changes))
        conn.commit()
        export_vault(conn)
    return get_node(conn, nid)


def delete_node(conn, nid, cascade=False):
    ensure(conn)
    r = conn.execute("SELECT * FROM kn_nodes WHERE id=?", (nid,)).fetchone()
    if not r:
        return None
    if cascade:
        ids = [nid]
        i = 0
        while i < len(ids):
            kids = [x[0] for x in conn.execute("SELECT id FROM kn_nodes WHERE parent_id=?", (ids[i],)).fetchall()]
            ids.extend(kids)
            i += 1
        for i in ids:
            conn.execute("DELETE FROM kn_links WHERE src_id=? OR dst_id=?", (i, i))
            conn.execute("DELETE FROM kn_log WHERE node_id=?", (i,))
            conn.execute("DELETE FROM kn_nodes WHERE id=?", (i,))
    else:
        # 子节点上提给父节点，链接保留但清掉指向自己的
        conn.execute("UPDATE kn_nodes SET parent_id=? WHERE parent_id=?", (r["parent_id"], nid))
        conn.execute("DELETE FROM kn_links WHERE src_id=? OR dst_id=?", (nid, nid))
        conn.execute("DELETE FROM kn_log WHERE node_id=?", (nid,))
        conn.execute("DELETE FROM kn_nodes WHERE id=?", (nid,))
    conn.commit()
    export_vault(conn)
    return {"ok": True, "deleted": nid, "cascade": cascade}


# ---------------------------------------------------------------- links
def add_link(conn, data):
    ensure(conn)
    src, dst = data.get("src_id"), data.get("dst_id")
    try:
        src, dst = int(src), int(dst)
    except Exception:
        raise ValueError("src_id / dst_id 必填")
    if src == dst:
        raise ValueError("不能关联到自己")
    for i in (src, dst):
        if not conn.execute("SELECT 1 FROM kn_nodes WHERE id=?", (i,)).fetchone():
            raise ValueError("节点不存在：#%s" % i)
    rel = data.get("relation") or "explicit"
    if rel not in RELATIONS:
        raise ValueError("未知关系类型：%s" % rel)
    if conn.execute("SELECT 1 FROM kn_links WHERE src_id=? AND dst_id=? AND relation=?", (src, dst, rel)).fetchone():
        raise ValueError("这条关联已经存在")
    label = data.get("label") or ""
    note = data.get("note") or ""
    cur = conn.execute("INSERT INTO kn_links(src_id,dst_id,relation,label,note,created_at) VALUES(?,?,?,?,?,?)",
                       (src, dst, rel, label, note, now()))
    log(conn, src, "link", "新增%s关联 →「%s」%s" % (RELATIONS[rel], conn.execute("SELECT title FROM kn_nodes WHERE id=?", (dst,)).fetchone()[0],
                                                ("；" + note) if note else ""))
    log(conn, dst, "link", "被「%s」以%s关联%s" % (conn.execute("SELECT title FROM kn_nodes WHERE id=?", (src,)).fetchone()[0], RELATIONS[rel],
                                             ("；" + note) if note else ""))
    conn.commit()
    export_vault(conn)
    return {"id": cur.lastrowid, "src_id": src, "dst_id": dst, "relation": rel, "label": label, "note": note}


def delete_link(conn, lid):
    ensure(conn)
    r = conn.execute("SELECT * FROM kn_links WHERE id=?", (lid,)).fetchone()
    if not r:
        return None
    conn.execute("DELETE FROM kn_links WHERE id=?", (lid,))
    log(conn, r["src_id"], "unlink", "解除关联：%s → #%s" % (RELATIONS.get(r["relation"], r["relation"]), r["dst_id"]))
    conn.commit()
    export_vault(conn)
    return {"ok": True, "id": lid}


# ---------------------------------------------------------------- import / refine / merge
def import_entry(conn, data):
    """把文本库里一条记录导入为知识节点。默认先落「待凝练」草稿（原材料不进树），
    选择 refined=True 才直接入树——对应「用后期修改完的内容来导入」。"""
    ensure(conn)
    eid = data.get("entry_id")
    if eid is None:
        raise ValueError("entry_id 必填")
    r = conn.execute("SELECT * FROM entries WHERE id=?", (int(eid),)).fetchone()
    if not r:
        raise ValueError("文本库条目不存在：#%s" % eid)
    domain = (data.get("domain") or "").strip()
    if not domain:
        raise ValueError("必须指定导入到哪个领域（组织架构板块）")
    parent_id = data.get("parent_id")
    parent_id = int(parent_id) if parent_id not in (None, "", 0, "0") else None
    if parent_id is not None and not conn.execute("SELECT 1 FROM kn_nodes WHERE id=?", (parent_id,)).fetchone():
        raise ValueError("父节点不存在")
    refined = bool(data.get("refined"))
    kind = data.get("kind") or ("branch" if parent_id else "trunk")
    title = (data.get("title") or r["title"] or "").strip()
    body = data.get("body") if data.get("body") not in (None, "") else (r["summary"] or r["content"] or "")
    note = data.get("source_note") or "文本库条目 #%s（%s）" % (r["id"], r["title"])
    status = "refined" if refined else "draft"
    ts = now()
    cur = conn.execute(
        "INSERT INTO kn_nodes(uid,domain,parent_id,kind,title,summary,body,status,source_kind,source_ref,source_note,sort,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (_slug_id(title), domain, parent_id, kind, title, r["summary"] or "", body, status, "entry", str(r["id"]), note, 0, ts, ts))
    nid = cur.lastrowid
    log(conn, nid, "import", "从文本库导入：条目 #%s《%s》，领域：%s，%s" % (
        r["id"], r["title"], domain, "直接入树" if refined else "进入待凝练区（未入树）"), "user")
    conn.commit()
    export_vault(conn)
    return get_node(conn, nid)


def refine_node(conn, nid, data):
    """凝练完成：把待凝练节点正式挂进树（可同时改标题/正文/父节点/类型）。"""
    ensure(conn)
    r = conn.execute("SELECT * FROM kn_nodes WHERE id=?", (nid,)).fetchone()
    if not r:
        return None
    data = dict(data or {})
    data["status"] = "refined"
    out = update_node(conn, nid, data)
    conn.execute("INSERT INTO kn_log(node_id, action, detail, actor, created_at) VALUES(?,?,?,?,?)",
                 (nid, "refine", "凝练完成 → 正式入树（%s%s）" % (out["domain"], " / " + str(out["kind_label"])), "user", now()))
    conn.commit()
    export_vault(conn)
    return get_node(conn, nid)


def merge_nodes(conn, data):
    """融合：把多个节点交叠成一个新节点，保留融合来源链接与批注。"""
    ensure(conn)
    ids = data.get("ids") or []
    ids = [int(x) for x in ids]
    if len(ids) < 2:
        raise ValueError("融合至少需要选中 2 个节点")
    rows = []
    for i in ids:
        r = conn.execute("SELECT * FROM kn_nodes WHERE id=?", (i,)).fetchone()
        if not r:
            raise ValueError("节点不存在：#%s" % i)
        rows.append(r)
    title = (data.get("title") or "").strip() or (" / ".join([r["title"] for r in rows])[:40] + " · 融合")
    domain = (data.get("domain") or rows[0]["domain"] or "").strip()
    if not domain:
        raise ValueError("必须指定融合后节点的领域")
    body = data.get("body")
    if body in (None, ""):
        parts = []
        for r in rows:
            parts.append("### %s\n%s" % (r["title"], (r["body"] or r["summary"] or "").strip()))
        body = "\n\n".join(parts)
    parent_id = data.get("parent_id")
    parent_id = int(parent_id) if parent_id not in (None, "", 0, "0") else None
    kind = data.get("kind") or "branch"
    ts = now()
    cur = conn.execute(
        "INSERT INTO kn_nodes(uid,domain,parent_id,kind,title,summary,body,status,source_kind,source_ref,source_note,sort,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (_slug_id(title), domain, parent_id, kind, title, data.get("summary") or "",
         body, "refined", "merge", ",".join(str(r["id"]) for r in rows),
         "融合自：" + "、".join("《%s》" % r["title"] for r in rows), 0, ts, ts))
    nid = cur.lastrowid
    for r in rows:
        conn.execute("INSERT INTO kn_links(src_id,dst_id,relation,label,note,created_at) VALUES(?,?,?,?,?,?)",
                     (nid, r["id"], "merge", "融合来源", "来自 %s" % r["domain"], ts))
    log(conn, nid, "merge", "由 %d 个节点融合生成：%s" % (len(rows), "、".join("《%s》" % r["title"] for r in rows)))
    for r in rows:
        log(conn, r["id"], "merged_into", "被融合进新节点《%s》#%s" % (title, nid))
    conn.commit()
    export_vault(conn)
    return get_node(conn, nid)


# ---------------------------------------------------------------- annotations
def add_note(conn, data):
    """手工批注：记下这条知识的来源/来龙去脉/修改原因，进入时间线。"""
    ensure(conn)
    try:
        nid = int(data.get("node_id"))
    except Exception:
        raise ValueError("node_id 必填")
    detail = (data.get("detail") or "").strip()
    if not detail:
        raise ValueError("批注内容不能为空")
    if not conn.execute("SELECT 1 FROM kn_nodes WHERE id=?", (nid,)).fetchone():
        raise ValueError("节点不存在：#%s" % nid)
    log(conn, nid, "note", detail, data.get("actor") or "user")
    conn.commit()
    return get_node(conn, nid)


# ---------------------------------------------------------------- queries
def tree(conn, domain=None, status=None):
    ensure(conn)
    where, args = [], []
    if domain:
        where.append("domain=?")
        args.append(domain)
    if status:
        where.append("status=?")
        args.append(status)
    sql = "SELECT * FROM kn_nodes" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY sort, id"
    rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    all_domains = [dict(x) for x in conn.execute(
        "SELECT domain, COUNT(*) AS count, SUM(CASE WHEN status='draft' THEN 1 ELSE 0 END) AS draft FROM kn_nodes GROUP BY domain ORDER BY domain").fetchall()]
    links = [dict(x) for x in conn.execute(
        "SELECT l.*, s.title AS src_title, s.domain AS src_domain, d.title AS dst_title, d.domain AS dst_domain "
        "FROM kn_links l JOIN kn_nodes s ON s.id=l.src_id JOIN kn_nodes d ON d.id=l.dst_id ORDER BY l.id").fetchall()]
    counts = {r["id"]: 0 for r in rows}
    logc = {}
    for x in conn.execute("SELECT node_id, COUNT(*) AS n FROM kn_log GROUP BY node_id").fetchall():
        logc[x["node_id"]] = x["n"]
    nodes = []
    ids = set()
    for r in rows:
        if status and r["status"] != status:
            continue
        ids.add(r["id"])
    for r in rows:
        if r["id"] not in ids:
            continue
        r["kind_label"] = KINDS.get(r["kind"], r["kind"])
        r["source_label"] = SOURCE_KINDS.get(r["source_kind"], r["source_kind"])
        r["log_count"] = logc.get(r["id"], 0)
        nodes.append(r)
    for l in links:
        if l["src_id"] in ids:
            counts[l["src_id"]] = counts.get(l["src_id"], 0) + 1
        if l["dst_id"] in ids:
            counts[l["dst_id"]] = counts.get(l["dst_id"], 0) + 1
    for n in nodes:
        n["link_count"] = counts.get(n["id"], 0)
    return {"nodes": nodes, "links": [l for l in links if l["src_id"] in ids and l["dst_id"] in ids],
            "domains": all_domains, "kinds": KINDS, "relations": RELATIONS}


def logs(conn, node_id=None, limit=100):
    ensure(conn)
    if node_id:
        rows = conn.execute("SELECT * FROM kn_log WHERE node_id=? ORDER BY id DESC LIMIT ?", (int(node_id), limit)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM kn_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- Obsidian vault export
def _fm(v):
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(json.dumps(str(x), ensure_ascii=False) for x in v) + "]"
    s = str(v).replace('"', "'")
    return '"' + s + '"'


def export_vault(conn):
    """并发安全的入口：整库导出加可重入锁，避免多线程互删/互覆盖 .md 文件。"""
    with _EXPORT_LOCK:
        return _export_vault_impl(conn)


def _export_vault_impl(conn):
    """把知识节点镜像为 Obsidian 兼容的纯文本库：每节点一篇 .md（frontmatter + [[wikilink]]），
    外加 JSON Canvas 文件描述思维逻辑图的坐标与连线。"""
    try:
        ensure(conn)
        os.makedirs(VAULT_DIR, exist_ok=True)
        rows = [dict(r) for r in conn.execute("SELECT * FROM kn_nodes ORDER BY domain, id").fetchall()]
        by_id = {r["id"]: r for r in rows}
        links = [dict(r) for r in conn.execute("SELECT * FROM kn_links ORDER BY id").fetchall()]
        # 按领域建子文件夹，文件名用标题（重名加 #id）
        used = {}
        for r in rows:
            used.setdefault((r["domain"], _safe_fn(r["title"])), []).append(r["id"])
        wanted = set()
        for r in rows:
            folder = os.path.join(VAULT_DIR, _safe_fn(r["domain"]))
            os.makedirs(folder, exist_ok=True)
            fn = _safe_fn(r["title"])
            if len(used[(r["domain"], fn)]) > 1:
                fn = "%s-%s" % (fn, r["id"])
            path = os.path.join(folder, fn + ".md")
            wanted.add(os.path.normcase(path))
            out = [link for link in links if link["src_id"] == r["id"]]
            inc = [link for link in links if link["dst_id"] == r["id"]]
            readme = conn.execute("SELECT title FROM kn_nodes WHERE id=?", (r["parent_id"],)).fetchone() if r["parent_id"] else None
            fm = ["---",
                  "title: " + _fm(r["title"]),
                  "domain: " + _fm(r["domain"]),
                  "kind: " + _fm(r["kind"]),
                  "status: " + _fm(r["status"]),
                  "source_kind: " + _fm(r["source_kind"]),
                  "source_ref: " + _fm(r["source_ref"]),
                  "source_note: " + _fm(r["source_note"]),
                  "created: " + _fm(r["created_at"]),
                  "updated: " + _fm(r["updated_at"]),
                  "parent: " + (_fm(readme["title"]) if readme else "null"),
                  "tags: " + _fm(["知识/" + _safe_fn(r["domain"]), KINDS.get(r["kind"], r["kind"])]),
                  "---", ""]
            body = r["body"] or r["summary"] or ""
            lines = ["# " + r["title"], "", body, ""]
            if out:
                lines += ["## 关联（显性/隐性/跨域/融合）", ""]
                for l in out:
                    o = by_id.get(l["dst_id"])
                    if o:
                        lines.append("- %s：[[%s]]%s" % (RELATIONS.get(l["relation"], l["relation"]), o["title"], (" — " + l["label"]) if l["label"] else ""))
                lines.append("")
            if inc:
                lines += ["## 被引用", ""]
                for l in inc:
                    o = by_id.get(l["src_id"])
                    if o:
                        lines.append("- %s → [[%s]]" % (RELATIONS.get(l["relation"], l["relation"]), o["title"]))
                lines.append("")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(fm + lines))
        # 清理已删除节点留下的旧 md
        for root, _dirs, files in os.walk(VAULT_DIR):
            for fn in files:
                if fn.endswith(".md") and fn != "README.md":
                    p = os.path.join(root, fn)
                    if os.path.normcase(p) not in wanted:
                        try:
                            os.remove(p)
                        except OSError:
                            pass
        canvas = build_canvas(rows, links)
        with open(os.path.join(VAULT_DIR, "思维逻辑图.canvas"), "w", encoding="utf-8") as f:
            json.dump(canvas, f, ensure_ascii=False, indent=1)
        with open(os.path.join(VAULT_DIR, "README.md"), "w", encoding="utf-8") as f:
            f.write("# 文本数据库 · 知识库（Obsidian 兼容）\n\n"
                    "这是程序内部「知识架构」的镜像，可直接在 Obsidian 中作为库（Vault）打开：\n\n"
                    "- 每个文件 = 一个知识节点（frontmatter 属性 + 正文 + [[双向链接]]）\n"
                    "- `思维逻辑图.canvas` = JSON Canvas，Obsidian 画布可直接打开\n"
                    "- 结构：领域文件夹 / 节点.md\n" +
                    "- `知识图谱.html` = 整库知识图谱（双击用浏览器打开，可拖拽/缩放/悬停看关联）\n" +
                    "- `知识图谱.canvas` = 同一张网在 Obsidian 画布里的版本\n\n"
                    "在程序内修改会覆盖这里；在 Obsidian 里手改请另存，不会被回写。\n")
        # 交互版知识图谱：自包含 HTML（双击即是一张会动的网）+ JSON Canvas
        graph_files = []
        try:
            import graph as _graph
            gdata = _graph.build(conn, limit=320)
            graph_files.append(_graph.write_html(
                gdata, os.path.join(VAULT_DIR, "知识图谱.html"), title="知识图谱"))
            canvas_path = os.path.join(VAULT_DIR, "知识图谱.canvas")
            with open(canvas_path, "w", encoding="utf-8") as f:
                json.dump(_graph.canvas_from(gdata), f, ensure_ascii=False, indent=1)
            graph_files.append(canvas_path)
        except Exception:  # noqa: BLE001 图谱导出失败不影响 vault
            pass
        return {"ok": True, "vault": VAULT_DIR, "notes": len(rows), "links": len(links),
                "graph": graph_files}
    except Exception as e:  # noqa: BLE001 导出失败不应阻断主流程
        return {"ok": False, "error": str(e)}


def build_canvas(rows, links):
    """JSON Canvas 1.0（https://jsoncanvas.org）：地面以上显性、地面以下隐性根系。"""
    ids = {r["id"] for r in rows}
    nodes_out = []
    by_domain = {}
    for r in rows:
        by_domain.setdefault(r["domain"] or "未分类", []).append(r)
    dom_list = list(by_domain.items())
    for di, (dom, ns) in enumerate(dom_list):
        cx = 220 + di * 520
        for j, r in enumerate(ns):
            implicit = r["kind"] in ROOT_KINDS
            x = cx + (j % 3) * 190
            y = 520 + (j // 3) * 110 if implicit else 60 + (j // 3) * 110
            color = "#c8a06a" if implicit else "#5b8def"
            nodes_out.append({"id": "n%d" % r["id"], "type": "text", "text": r["title"],
                              "x": x, "y": y, "width": 170, "height": 60, "color": color,
                              "domain": dom, "kind": r["kind"]})
    edges = []
    for r in rows:
        if r["parent_id"] in ids:
            edges.append({"id": "e-p%d" % r["id"], "fromNode": "n%d" % r["parent_id"], "toNode": "n%d" % r["id"],
                          "label": "显性（层级）", "color": "#5b8def"})
    for l in links:
        if l["relation"] == "merge" or l["src_id"] not in ids or l["dst_id"] not in ids:
            continue
        edges.append({"id": "e-l%d" % l["id"], "fromNode": "n%d" % l["src_id"], "toNode": "n%d" % l["dst_id"],
                      "label": RELATIONS.get(l["relation"], l["relation"]) + (("：" + l["label"]) if l["label"] else ""),
                      "color": {"explicit": "#5b8def", "implicit": "#c8a06a", "cross": "#e0655a"}.get(l["relation"], "#888")})
    return {"nodes": nodes_out, "edges": edges}

# ---------------------------------------------------------------- 自动识别：文本 → 组织架构
AUTO_NOTE = "自动识别自文本库"


def autobuild(conn, entries, plan, replace=False):
    """把 taxonomy 计划落成组织架构树：主干(领域主线) → 枝 → 细枝 → 叶(条目)，另有花(金句)、果(派生成品)。"""
    ensure(conn)
    if replace:
        conn.execute("DELETE FROM kn_links")
        conn.execute("DELETE FROM kn_log")
        conn.execute("DELETE FROM kn_nodes")
        conn.commit()
    ts = now()
    titles = {r[0] for r in conn.execute("SELECT title FROM kn_nodes")}
    by_id = {e["id"]: e for e in entries}
    stat = {"trunks": 0, "branches": 0, "twigs": 0, "leaves": 0, "flowers": 0, "fruits": 0, "links": 0, "skipped": 0}

    def ins(title, domain, parent, kind, summary="", body="", source_kind="auto", source_ref="", note=AUTO_NOTE):
        title = (title or "").strip()[:80]
        if not title:
            return None
        if title in titles:
            stat["skipped"] += 1
            return None
        cur = conn.execute(
            "INSERT INTO kn_nodes(uid,domain,parent_id,kind,title,summary,body,status,source_kind,source_ref,source_note,sort,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_slug_id(title), domain, parent, kind, title, summary or "", body or "", "refined",
             source_kind, str(source_ref or ""), note, 0, ts, ts))
        titles.add(title)
        log(conn, cur.lastrowid, "create",
            "自动识别生成 %s「%s」（领域：%s）" % (KINDS.get(kind, kind), title, domain), "auto")
        return cur.lastrowid

    leaf_kws = {}
    for dmn in plan.get("domains") or []:
        dom = (dmn.get("name") or "未分领域").strip()[:16]
        trunk = ins(dmn.get("trunk") or (dom + "主线"), dom, None, "trunk",
                    summary=dmn.get("summary") or "", note=AUTO_NOTE)
        if trunk:
            stat["trunks"] += 1
        for br in dmn.get("branches") or []:
            ids = [i for i in (br.get("entry_ids") or []) if i in by_id]
            if not ids:
                continue
            bnode = ins(br.get("name") or "其他", dom, trunk, "branch", note=AUTO_NOTE)
            if bnode:
                stat["branches"] += 1
            # 枝下条目多时再分一层细枝（按条目第二关键词）
            if len(ids) > 6:
                buckets = {}
                for i in ids:
                    e = by_id[i]
                    kws = leaf_kws.setdefault(i, textlib.topical_keywords(e.get("content", ""), 6)
                                             or textlib.extract_keywords(e.get("content", ""), 6))
                    key = kws[1] if len(kws) > 1 else (kws[0] if kws else "延伸")
                    buckets.setdefault(key, []).append(i)
                for key, sub in buckets.items():
                    tw = ins(key, dom, bnode, "twig", note=AUTO_NOTE)
                    if tw:
                        stat["twigs"] += 1
                    parent_for_leaf = tw or bnode
                    for i in sub[:12]:
                        e = by_id[i]
                        if ins((e.get("title") or "未命名")[:40], dom, parent_for_leaf, "leaf",
                               summary=(e.get("summary") or "")[:120],
                               body=(e.get("content") or "")[:600],
                               source_kind="entry", source_ref=e["id"]):
                            stat["leaves"] += 1
            else:
                for i in ids[:12]:
                    e = by_id[i]
                    if ins((e.get("title") or "未命名")[:40], dom, bnode, "leaf",
                           summary=(e.get("summary") or "")[:120],
                           body=(e.get("content") or "")[:600],
                           source_kind="entry", source_ref=e["id"]):
                        stat["leaves"] += 1
        for fl in dmn.get("flowers") or []:
            eid = fl.get("entry_id")
            if eid not in by_id:
                continue
            if ins((fl.get("title") or "")[:40], dom, trunk, "flower",
                   body=fl.get("body") or "", source_kind="entry", source_ref=eid):
                stat["flowers"] += 1
        for fr in dmn.get("fruits") or []:
            eid = fr.get("entry_id")
            if eid not in by_id:
                continue
            if ins((fr.get("title") or "成品")[:40], dom, trunk, "fruit",
                   summary=(by_id[eid].get("summary") or "")[:120],
                   source_kind="entry", source_ref=eid, note="自动识别：派生成品"):
                stat["fruits"] += 1

    # 同一主干下、关键词重合 ≥2 的叶子之间补隐性关联，让网络自己长出来
    leaves = [dict(r) for r in conn.execute(
        "SELECT id, domain, source_ref FROM kn_nodes WHERE kind='leaf' AND source_ref != ''")]
    for a in leaves:
        if stat["links"] >= 40:
            break
        for b in leaves:
            if a["id"] >= b["id"] or a["domain"] != b["domain"]:
                continue
            ka = set(leaf_kws.get(int(a["source_ref"] or 0)) or [])
            kb = set(leaf_kws.get(int(b["source_ref"] or 0)) or [])
            if len(ka & kb) >= 2:
                try:
                    add_link(conn, {"src_id": a["id"], "dst_id": b["id"], "relation": "implicit",
                                    "label": "共同关键词：" + "、".join(list(ka & kb)[:2])})
                    stat["links"] += 1
                except Exception:
                    pass
    # 清掉没有叶子的空枝 / 空细枝（叶子标题重复被跳过时会留下空壳）
    for _r in [dict(x) for x in conn.execute(
            "SELECT id, kind FROM kn_nodes WHERE kind IN ('branch','twig')").fetchall()]:
        _n = conn.execute("SELECT COUNT(*) FROM kn_nodes WHERE parent_id=?", (_r["id"],)).fetchone()[0]
        if not _n:
            conn.execute("DELETE FROM kn_nodes WHERE id=?", (_r["id"],))
    conn.commit()
    export_vault(conn)
    return stat


# ---------------------------------------------------------------- 大纲导出 / 领域收敛
OUTLINE_FILE = "组织架构大纲.md"

_KIND_ORDER = {"trunk": 0, "branch": 1, "twig": 2, "leaf": 3, "flower": 2, "fruit": 3}
_KIND_TAG = {"trunk": "主干", "branch": "枝", "twig": "细枝", "leaf": "叶",
             "flower": "花", "fruit": "果"}


def outline(conn, domain=None):
    """把组织架构树导成 Markdown 大纲（主干 → 枝 → 细枝 → 叶，附花与果）。"""
    data = tree(conn, domain=domain)
    nodes = [n for n in data["nodes"] if n.get("status") == "refined"]
    by_id = {n["id"]: n for n in nodes}
    kids = {}
    for n in nodes:
        pid = n.get("parent_id")
        if pid in by_id or pid is None:
            kids.setdefault(pid, []).append(n)
    order = {k: i for i, k in enumerate(["trunk", "branch", "twig", "leaf", "flower", "fruit"])}
    for v in kids.values():
        v.sort(key=lambda n: (order.get(n.get("kind"), 9), n.get("sort") or 0, n["id"]))
    counts = {}
    for n in nodes:
        counts[n.get("kind")] = counts.get(n.get("kind"), 0) + 1
    lines = ["# 组织架构大纲", "",
             "> 由「知识架构」自动导出 · %s · %d 个节点（主干 %d / 枝 %d / 细枝 %d / 叶 %d / 花 %d / 果 %d）"
             % (now()[:19].replace("T", " "), len(nodes), counts.get("trunk", 0), counts.get("branch", 0),
                counts.get("twig", 0), counts.get("leaf", 0), counts.get("flower", 0), counts.get("fruit", 0)),
             ""]
    roots = kids.get(None, [])
    doms = {}
    for r in roots:
        doms.setdefault(r.get("domain") or "未分领域", []).append(r)
    for dom, trunks in doms.items():
        lines += ["## " + dom, ""]
        for tr in trunks:
            lines.append("### " + (tr.get("title") or "未命名主线"))
            if tr.get("summary"):
                lines += ["", "> " + tr["summary"].strip(), ""]
            _walk(kids, tr["id"], 0, lines)
            lines.append("")
    if not roots:
        lines.append("（还没有已入树的节点，先到「知识架构 → 自动识别文本」生成一遍。）")
    md = "\n".join(lines).rstrip() + "\n"
    return {"markdown": md, "nodes": len(nodes), "domains": len(doms)}


def _walk(kids, nid, depth, lines):
    for ch in kids.get(nid, []):
        kind = ch.get("kind")
        tag = _KIND_TAG.get(kind, kind)
        pad = "  " * depth
        title = (ch.get("title") or "").strip()
        if kind == "leaf":
            ref = ch.get("source_ref") or ""
            extra = "（来源 #%s）" % ref if ref else ""
            lines.append("%s- [%s] %s%s" % (pad, tag, title, extra))
            if ch.get("summary"):
                lines.append("%s  - %s" % (pad, ch["summary"].strip()[:120]))
        elif kind == "flower":
            lines.append("%s- [花] 「%s」%s" % (pad, title, (" · " + ch["body"]) if ch.get("body") else ""))
        elif kind in ("branch", "twig"):
            lines.append("%s- [%s] %s" % (pad, tag, title))
            _walk(kids, ch["id"], depth + 1, lines)
        else:
            lines.append("%s- [%s] %s" % (pad, tag, title))
            _walk(kids, ch["id"], depth + 1, lines)


def _dom_words(conn, name):
    rows = conn.execute("SELECT title, summary FROM kn_nodes WHERE domain=? ORDER BY id LIMIT 60",
                        (name,)).fetchall()
    s = " ".join(((r[0] or "") + " " + (r[1] or "")) for r in rows)
    return set(textlib.topical_keywords(s, 10))


def domain_audit(conn):
    """列出所有领域，并给出「该改名 / 该合并」的建议。"""
    ensure(conn)
    rows = [dict(r) for r in conn.execute(
        "SELECT domain, COUNT(*) AS count, "
        "SUM(CASE WHEN kind='trunk' THEN 1 ELSE 0 END) AS trunks, "
        "SUM(CASE WHEN kind='leaf' THEN 1 ELSE 0 END) AS leaves "
        "FROM kn_nodes GROUP BY domain ORDER BY count DESC").fetchall()]
    words = {}
    for r in rows:
        name, generic = textlib.canon_domain(r["domain"] or "")
        r["canon"] = name
        r["generic"] = bool(generic)
        r["suggest"] = name if name and name != r["domain"] else ""
        if r["domain"]:
            words[r["domain"]] = _dom_words(conn, r["domain"])
    sug, seen = [], set()
    for r in rows:
        dom = r["domain"]
        if not dom or dom in seen:
            continue
        if r["suggest"]:
            seen.add(dom)
            sug.append({"from": dom, "to": r["suggest"], "mode": "rename",
                        "reason": "同义改名：「%s」→「%s」" % (dom, r["suggest"])})
            continue
        if not r["generic"]:
            continue
        best, best_n = None, 0
        for other in rows:
            od = other["domain"]
            if not od or od == dom or other["generic"]:
                continue
            n = len(words.get(dom, set()) & words.get(od, set()))
            if n > best_n:
                best, best_n = od, n
        if best and best_n >= 2:
            seen.add(dom)
            sug.append({"from": dom, "to": best, "mode": "merge",
                        "reason": "「%s」太泛（与「%s」重合 %d 个主题词），建议并入" % (dom, best, best_n)})
    return {"domains": rows, "suggestions": sug}


def rename_domain(conn, old, new, merge=False):
    """领域改名 / 合并：改掉 domain 字段，主干标题跟着改；merge 时并进已有主干。"""
    ensure(conn)
    old, new = (old or "").strip(), (new or "").strip()
    if not old or not new:
        raise ValueError("领域名不能为空")
    if old == new:
        return {"renamed": 0, "merged": False}
    rows = [dict(r) for r in conn.execute(
        "SELECT id, kind, title, parent_id FROM kn_nodes WHERE domain=?", (old,)).fetchall()]
    if not rows:
        raise ValueError("没有这个领域：%s" % old)
    ts = now()
    target = None
    if merge:
        t = conn.execute("SELECT id, title FROM kn_nodes WHERE domain=? AND kind='trunk' ORDER BY id LIMIT 1",
                         (new,)).fetchone()
        if t:
            target = dict(t)
    conn.execute("UPDATE kn_nodes SET domain=?, updated_at=? WHERE domain=?", (new, ts, old))
    moved = 0
    if target:
        # 把旧主干下的子节点挂到目标主干，再删掉旧主干
        for r in rows:
            if r["kind"] == "trunk":
                children = conn.execute("SELECT id FROM kn_nodes WHERE parent_id=?", (r["id"],)).fetchall()
                conn.execute("UPDATE kn_nodes SET parent_id=? WHERE parent_id=?", (target["id"], r["id"]))
                moved += len(children)
            elif r["parent_id"] is None:
                conn.execute("UPDATE kn_nodes SET parent_id=? WHERE id=?", (target["id"], r["id"]))
        for r in rows:
            if r["kind"] == "trunk":
                conn.execute("DELETE FROM kn_links WHERE src_id=? OR dst_id=?", (r["id"], r["id"]))
                conn.execute("DELETE FROM kn_log WHERE node_id=?", (r["id"],))
                conn.execute("DELETE FROM kn_nodes WHERE id=?", (r["id"],))
        log(conn, target["id"], "merge", "领域「%s」并入「%s」，迁入 %d 个子节点" % (old, new, moved), "user")
    else:
        for r in rows:
            if r["kind"] == "trunk" and r["title"] in (old, old + "主线"):
                conn.execute("UPDATE kn_nodes SET title=?, updated_at=? WHERE id=?",
                             (new + "主线", ts, r["id"]))
                log(conn, r["id"], "rename", "领域改名：「%s」→「%s」" % (old, new), "user")
    conn.commit()
    export_vault(conn)
    return {"renamed": len(rows), "merged": bool(target), "moved": moved, "to": new}
