#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文本数据库 · 数据层（SQLite）。

设计要点（对应需求）：
- entries 是不可污染的“母本”：每次编辑都会生成新的 entry_versions 快照，
  旧版本永久保留，任何“后加的东西”都在新行/新版本里，不覆盖历史。
- 由组合 / 风暴 / 平台脚本派生的内容单独成条（is_derived=1），并用 relations
  记录它来自哪些母本，血缘清晰、互不污染。
- categories 支持无限层级，用于生成“组织架构图”。
- structures 保存某条内容的思维导图 / 组织架构（JSON 树），可复现。
"""
import os
import json
import sqlite3
import uuid
import datetime
import re
import threading

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(APP_DIR)
DATA_DIR = os.environ.get("ZP_DATA_DIR") or os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "knowledge.sqlite")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
# 用户设置存在数据目录（与 exe 同级，升级/解压不会覆盖）；app\config.json 只作为默认值
USER_CONFIG_PATH = os.path.join(DATA_DIR, "config.json")

_lock = threading.RLock()


def now_iso():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today():
    return datetime.date.today().strftime("%Y-%m-%d")


def count_words(text):
    if not text:
        return 0
    # 中文按字计，英文按词计，粗略合并
    cn = len(re.findall(r"[\u4e00-\u9fff]", text))
    en = len(re.findall(r"[A-Za-z0-9]+", text))
    return cn + en


def _deep_merge(base, over):
    if not isinstance(base, dict) or not isinstance(over, dict):
        return over
    out = dict(base)
    for k, v in over.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config():
    # 用 utf-8-sig 读取：兼容用记事本 / Excel 编辑过、带 BOM 的 config.json，
    # 避免 BOM 导致 json.load 抛错让整个服务启动失败。
    with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
        base = json.load(f)
    cfg = base
    if os.path.isfile(USER_CONFIG_PATH):
        try:
            with open(USER_CONFIG_PATH, "r", encoding="utf-8-sig") as f:
                user = json.load(f)
            if isinstance(user, dict):
                cfg = _deep_merge(base, user)
                # 版本号 / 名称始终以程序自带的为准
                for k in ("app_name", "version"):
                    if k in base:
                        cfg[k] = base[k]
        except Exception:
            pass
    return cfg


def save_config(cfg):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = USER_CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, USER_CONFIG_PATH)


def get_conn():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  parent_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
  description TEXT NOT NULL DEFAULT '',
  color TEXT NOT NULL DEFAULT '',
  sort INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uid TEXT UNIQUE NOT NULL,
  title TEXT NOT NULL,
  content TEXT NOT NULL DEFAULT '',
  raw_content TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',
  source_type TEXT NOT NULL DEFAULT 'paste',
  source_url TEXT NOT NULL DEFAULT '',
  author TEXT NOT NULL DEFAULT '',
  platform TEXT NOT NULL DEFAULT '',
  category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
  current_version INTEGER NOT NULL DEFAULT 1,
  is_derived INTEGER NOT NULL DEFAULT 0,
  origin TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'active',
  word_count INTEGER NOT NULL DEFAULT 0,
  attribution TEXT NOT NULL DEFAULT '',
  speakers TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entry_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  content TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  UNIQUE(entry_id, version)
);

CREATE TABLE IF NOT EXISTS tags (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS entry_tags (
  entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
  PRIMARY KEY (entry_id, tag_id)
);

CREATE TABLE IF NOT EXISTS relations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  src_id INTEGER NOT NULL,
  dst_id INTEGER NOT NULL,
  type TEXT NOT NULL,
  meta TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS structures (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER,
  scope TEXT NOT NULL DEFAULT 'entry',
  kind TEXT NOT NULL DEFAULT 'mindmap',
  data TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  url TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  mode TEXT NOT NULL DEFAULT 'audio',
  status TEXT NOT NULL DEFAULT 'pending',
  progress REAL NOT NULL DEFAULT 0,
  stage TEXT NOT NULL DEFAULT '',
  message TEXT NOT NULL DEFAULT '',
  media_path TEXT NOT NULL DEFAULT '',
  transcript_text TEXT NOT NULL DEFAULT '',
  language TEXT NOT NULL DEFAULT '',
  duration REAL NOT NULL DEFAULT 0,
  entry_id INTEGER,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  k TEXT PRIMARY KEY,
  v TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS file_sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER REFERENCES entries(id) ON DELETE CASCADE,
  path TEXT NOT NULL UNIQUE,
  folder TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL DEFAULT '',
  ext TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'text',
  size INTEGER NOT NULL DEFAULT 0,
  mtime INTEGER NOT NULL DEFAULT 0,
  hash TEXT NOT NULL DEFAULT '',
  images TEXT NOT NULL DEFAULT '[]',
  imported_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entry_speakers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT '',
  speak_count INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL DEFAULT 'auto',
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_entries_cat ON entries(category_id);
CREATE INDEX IF NOT EXISTS idx_entries_created ON entries(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_versions_entry ON entry_versions(entry_id, version);
CREATE INDEX IF NOT EXISTS idx_relations_dst ON relations(dst_id);
CREATE INDEX IF NOT EXISTS idx_sources_entry ON file_sources(entry_id);
CREATE INDEX IF NOT EXISTS idx_sources_folder ON file_sources(folder);
CREATE INDEX IF NOT EXISTS idx_speakers_entry ON entry_speakers(entry_id);
CREATE INDEX IF NOT EXISTS idx_speakers_name ON entry_speakers(name);
CREATE INDEX IF NOT EXISTS idx_speakers_name_entry ON entry_speakers(name, entry_id);
CREATE INDEX IF NOT EXISTS idx_entries_status_cat ON entries(status, category_id);
CREATE INDEX IF NOT EXISTS idx_entries_status_derived ON entries(status, is_derived, word_count);
CREATE INDEX IF NOT EXISTS idx_entries_status_created ON entries(status, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_relations_type ON relations(type);

CREATE TABLE IF NOT EXISTS skills (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  icon TEXT NOT NULL DEFAULT '✨',
  description TEXT NOT NULL DEFAULT '',
  prompt TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT 'user',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watch_folders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL DEFAULT '',
  tree TEXT NOT NULL DEFAULT '{}',
  file_count INTEGER NOT NULL DEFAULT 0,
  scanned_at TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS entry_media (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  url TEXT NOT NULL DEFAULT '',
  local_path TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'image',
  width INTEGER NOT NULL DEFAULT 0,
  height INTEGER NOT NULL DEFAULT 0,
  alt TEXT NOT NULL DEFAULT '',
  sort INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_entry_media ON entry_media(entry_id, sort);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
  title, content, summary, content='entries', content_rowid='id', tokenize='trigram'
);
CREATE TRIGGER IF NOT EXISTS entries_ai AFTER INSERT ON entries BEGIN
  INSERT INTO entries_fts(rowid,title,content,summary) VALUES (new.id,new.title,new.content,new.summary);
END;
CREATE TRIGGER IF NOT EXISTS entries_ad AFTER DELETE ON entries BEGIN
  INSERT INTO entries_fts(entries_fts,rowid,title,content,summary) VALUES('delete',old.id,old.title,old.content,old.summary);
END;
CREATE TRIGGER IF NOT EXISTS entries_au AFTER UPDATE ON entries BEGIN
  INSERT INTO entries_fts(entries_fts,rowid,title,content,summary) VALUES('delete',old.id,old.title,old.content,old.summary);
  INSERT INTO entries_fts(rowid,title,content,summary) VALUES (new.id,new.title,new.content,new.summary);
END;
"""

_FTS_OK = None


def init_db():
    global _FTS_OK
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = get_conn()
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()
        # 初始化默认分类（仅首次）
        n = conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
        if n == 0:
            seed_categories(conn)
        # FTS 可选增强
        try:
            conn.executescript(FTS_SCHEMA)
            # 触发器已保持索引实时同步；仅索引为空时才重建，避免每次启动重扫全库
            idx_rows = conn.execute("SELECT COUNT(*) FROM entries_fts_data").fetchone()[0]
            if not idx_rows:
                conn.execute("INSERT INTO entries_fts(entries_fts) VALUES('rebuild')")
            conn.commit()
            _FTS_OK = True
        except Exception as e:  # noqa: BLE001
            _FTS_OK = False
            print("[db] FTS 不可用，改用 LIKE 检索:", e)
    finally:
        conn.close()
    return _FTS_OK


def _migrate(conn):
    """老库平滑升级：补齐后加的列。"""
    want = {
        "entries": [("attribution", "TEXT NOT NULL DEFAULT ''"),
                    ("speakers", "TEXT NOT NULL DEFAULT '[]'")],
        "file_sources": [("kind", "TEXT NOT NULL DEFAULT 'text'")],
    }
    for table, cols in want.items():
        have = {r["name"] for r in conn.execute("PRAGMA table_info(%s)" % table)}
        for name, ddl in cols:
            if name not in have:
                conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, name, ddl))


def seed_categories(conn):
    defaults = [
        ("思想源流", "大牛经典观点、思想源头收录"),
        ("思维模型", "可复用的思维框架与判断模型"),
        ("商业洞察", "商业、增长、一人公司相关洞见"),
        ("自媒体方法", "选题、文案、平台运营方法论"),
        ("个人表达", "我的口吻、我的方法沉淀"),
        ("待整理", "刚粘贴进来、尚未归档的内容"),
    ]
    ts = now_iso()
    for i, (name, desc) in enumerate(defaults):
        conn.execute(
            "INSERT INTO categories(name, parent_id, description, sort, created_at) VALUES(?,?,?,?,?)",
            (name, None, desc, i, ts),
        )
    conn.commit()


def get_settings(conn):
    cfg = load_config()
    row = conn.execute("SELECT k,v FROM settings").fetchall()
    for r in row:
        try:
            if r["k"].startswith("llm."):
                cfg["llm"][r["k"].split(".", 1)[1]] = json.loads(r["v"])
        except Exception:
            pass
    return cfg


def set_setting(conn, key, value):
    conn.execute(
        "INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
        (key, json.dumps(value, ensure_ascii=False)),
    )
    conn.commit()


# ---------------- entries ----------------

def _tag_ids(conn, tags):
    ids = []
    for t in tags or []:
        t = t.strip()
        if not t:
            continue
        conn.execute("INSERT OR IGNORE INTO tags(name) VALUES(?)", (t,))
        row = conn.execute("SELECT id FROM tags WHERE name=?", (t,)).fetchone()
        if row:
            ids.append(row["id"])
    return ids


def create_entry(conn, title, content, raw_content="", summary="", source_type="paste",
                 source_url="", author="", platform="", category_id=None, tags=None,
                 is_derived=0, origin="", created_at=None, note="入库",
                 attribution="", speakers=None, commit=True):
    ts = created_at or now_iso()
    uid = uuid.uuid4().hex
    wc = count_words(content)
    cur = conn.execute(
        """INSERT INTO entries(uid,title,content,raw_content,summary,source_type,source_url,author,platform,
            category_id,current_version,is_derived,origin,status,word_count,attribution,speakers,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,1,?,?, 'active',?,?,?,?,?)""",
        (uid, title or "未命名", content or "", raw_content or "", summary or "", source_type,
         source_url or "", author or "", platform or "", category_id, is_derived, origin or "",
         wc, attribution or "", json.dumps(speakers or [], ensure_ascii=False), ts, ts),
    )
    eid = cur.lastrowid
    conn.execute(
        """INSERT INTO entry_versions(entry_id,version,title,content,summary,note,created_at)
           VALUES(?,1,?,?,?,?,?)""",
        (eid, title or "未命名", content or "", summary or "", note, ts),
    )
    for tid in _tag_ids(conn, tags):
        conn.execute("INSERT OR IGNORE INTO entry_tags(entry_id,tag_id) VALUES(?,?)", (eid, tid))
    if commit:
        conn.commit()
    return eid


def update_entry(conn, entry_id, title=None, content=None, summary=None, note="编辑", category_id="__keep__", tags=None,
                 attribution=None, speakers=None, commit=True):
    row = conn.execute("SELECT * FROM entries WHERE id=?", (entry_id,)).fetchone()
    if not row:
        return None
    row = dict(row)
    new_title = row["title"] if title is None else (title or "未命名")
    new_content = row["content"] if content is None else content
    new_summary = row["summary"] if summary is None else summary
    new_attr = row.get("attribution", "") if attribution is None else attribution
    new_spk = row.get("speakers", "[]") if speakers is None else json.dumps(speakers or [], ensure_ascii=False)
    ver = row["current_version"] + 1
    ts = now_iso()
    cat = row["category_id"] if category_id == "__keep__" else category_id
    conn.execute(
        """UPDATE entries SET title=?, content=?, summary=?, current_version=?, category_id=?,
           word_count=?, attribution=?, speakers=?, updated_at=? WHERE id=?""",
        (new_title, new_content, new_summary, ver, cat, count_words(new_content),
         new_attr or "", new_spk or "[]", ts, entry_id),
    )
    conn.execute(
        """INSERT INTO entry_versions(entry_id,version,title,content,summary,note,created_at)
           VALUES(?,?,?,?,?,?,?)""",
        (entry_id, ver, new_title, new_content, new_summary, note, ts),
    )
    if tags is not None:
        conn.execute("DELETE FROM entry_tags WHERE entry_id=?", (entry_id,))
        for tid in _tag_ids(conn, tags):
            conn.execute("INSERT OR IGNORE INTO entry_tags(entry_id,tag_id) VALUES(?,?)", (entry_id, tid))
    if commit:
        conn.commit()
    return ver


def restore_version(conn, entry_id, version, note=None):
    v = conn.execute("SELECT * FROM entry_versions WHERE entry_id=? AND version=?", (entry_id, version)).fetchone()
    if not v:
        return None
    return update_entry(conn, entry_id, v["title"], v["content"], v["summary"], note or f"回滚到 v{version}")


def add_relation(conn, src_id, dst_id, rtype, meta=None):
    conn.execute(
        "INSERT INTO relations(src_id,dst_id,type,meta,created_at) VALUES(?,?,?,?,?)",
        (src_id, dst_id, rtype, json.dumps(meta or {}, ensure_ascii=False), now_iso()),
    )
    conn.commit()


def entry_tags_map(conn, ids):
    if not ids:
        return {}
    q = "SELECT et.entry_id, t.name FROM entry_tags et JOIN tags t ON t.id=et.tag_id WHERE et.entry_id IN (%s)" % ",".join("?" * len(ids))
    out = {}
    for r in conn.execute(q, ids):
        out.setdefault(r["entry_id"], []).append(r["name"])
    return out


def row_to_entry(conn, row, tags_map=None):
    d = dict(row)
    d.pop("raw_content", None)
    if tags_map is not None:
        d["tags"] = tags_map.get(d["id"], [])
    if "speakers" in d:
        try:
            d["speakers"] = json.loads(d["speakers"] or "[]")
        except Exception:
            d["speakers"] = []
    return d


BRIEF_COLS = ("id,uid,title,summary,source_type,source_url,author,platform,category_id,"
              "current_version,is_derived,origin,status,word_count,attribution,speakers,created_at,updated_at")


def list_entries(conn, category_id=None, q=None, limit=500, offset=0, source_type=None,
                 is_derived=None, uncategorized=False, brief=False):
    where = ["status='active'"]
    args = []
    if uncategorized:
        where.append("category_id IS NULL")
    elif category_id not in (None, "", "all"):
        where.append("category_id=?")
        args.append(category_id)
    if source_type:
        where.append("source_type=?")
        args.append(source_type)
    if is_derived is not None:
        where.append("is_derived=?")
        args.append(int(is_derived))
    if q:
        if _FTS_OK:
            try:
                # 转成 FTS 前缀查询，trigram 对中文友好
                match = '"' + q.replace('"', ' ') + '"'
                ids = [r[0] for r in conn.execute("SELECT rowid FROM entries_fts WHERE entries_fts MATCH ? LIMIT 800", (match,))]
                if ids:
                    where.append("id IN (%s)" % ",".join("?" * len(ids)))
                    args.extend(ids)
                else:
                    where.append("(title LIKE ? OR content LIKE ? OR summary LIKE ?)")
                    args.extend(["%" + q + "%"] * 3)
            except Exception:
                where.append("(title LIKE ? OR content LIKE ? OR summary LIKE ?)")
                args.extend(["%" + q + "%"] * 3)
        else:
            where.append("(title LIKE ? OR content LIKE ? OR summary LIKE ?)")
            args.extend(["%" + q + "%"] * 3)
    cols = BRIEF_COLS if brief else "*"
    sql = "SELECT " + cols + " FROM entries WHERE " + " AND ".join(where) + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?"
    args.extend([max(0, int(limit)), max(0, int(offset))])
    rows = conn.execute(sql, args).fetchall()
    tmap = entry_tags_map(conn, [r["id"] for r in rows])
    return [row_to_entry(conn, r, tmap) for r in rows]


def get_entry(conn, entry_id):
    row = conn.execute("SELECT * FROM entries WHERE id=?", (entry_id,)).fetchone()
    if not row:
        return None
    tmap = entry_tags_map(conn, [entry_id])
    d = row_to_entry(conn, row, tmap)
    d["versions"] = [dict(v) for v in conn.execute(
        "SELECT version,title,note,created_at FROM entry_versions WHERE entry_id=? ORDER BY version DESC", (entry_id,))]
    d["relations"] = [dict(r) for r in conn.execute(
        "SELECT id,src_id,dst_id,type,meta,created_at FROM relations WHERE dst_id=? OR src_id=? ORDER BY id DESC", (entry_id, entry_id))]
    d["media"] = list_entry_media(conn, entry_id)
    return d


def add_entry_media(conn, entry_id, url="", local_path="", kind="image", width=0, height=0,
                    alt="", sort=0):
    """给条目挂一张图/一段视频的元信息（文件由调用方落盘）。"""
    cur = conn.execute(
        "INSERT INTO entry_media(entry_id,url,local_path,kind,width,height,alt,sort,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (entry_id, url or "", local_path or "", kind or "image", int(width or 0), int(height or 0),
         alt or "", int(sort or 0), now_iso()),
    )
    conn.commit()
    return cur.lastrowid


def list_entry_media(conn, entry_id):
    try:
        rows = conn.execute(
            "SELECT id,url,local_path,kind,width,height,alt,sort FROM entry_media "
            "WHERE entry_id=? ORDER BY sort, id", (entry_id,)).fetchall()
    except Exception:
        return []
    return [dict(r) for r in rows]


def delete_entry(conn, entry_id):
    conn.execute("DELETE FROM entries WHERE id=?", (entry_id,))
    conn.commit()


# ---------------- categories ----------------

def list_categories(conn):
    rows = [dict(r) for r in conn.execute("SELECT * FROM categories ORDER BY sort, id")]
    counts = {r["category_id"]: r["c"] for r in conn.execute(
        "SELECT category_id, COUNT(*) c FROM entries WHERE status='active' GROUP BY category_id")}
    for r in rows:
        r["count"] = counts.get(r["id"], 0)
    return rows


def uncategorized_count(conn):
    return conn.execute("SELECT COUNT(*) FROM entries WHERE status='active' AND category_id IS NULL").fetchone()[0]


def category_tree(conn):
    rows = list_categories(conn)
    by_parent = {}
    for r in rows:
        by_parent.setdefault(r["parent_id"], []).append(r)
    def build(pid):
        out = []
        for r in by_parent.get(pid, []):
            node = dict(r)
            node["children"] = build(r["id"])
            out.append(node)
        return out
    return build(None)


def create_category(conn, name, parent_id=None, description="", color=""):
    cur = conn.execute(
        "INSERT INTO categories(name,parent_id,description,color,created_at) VALUES(?,?,?,?,?)",
        (name, parent_id, description, color, now_iso()),
    )
    conn.commit()
    return cur.lastrowid


def update_category(conn, cid, name=None, parent_id="__keep__", description=None, color=None, sort=None):
    row = conn.execute("SELECT * FROM categories WHERE id=?", (cid,)).fetchone()
    if not row:
        return False
    row = dict(row)
    conn.execute(
        "UPDATE categories SET name=?, parent_id=?, description=?, color=?, sort=? WHERE id=?",
        (name if name is not None else row["name"],
         row["parent_id"] if parent_id == "__keep__" else parent_id,
         description if description is not None else row["description"],
         color if color is not None else row["color"],
         sort if sort is not None else row["sort"], cid),
    )
    conn.commit()
    return True


def delete_category(conn, cid):
    conn.execute("DELETE FROM categories WHERE id=?", (cid,))
    conn.commit()


# ---------------- structures / stats ----------------

def save_structure(conn, entry_id, scope, kind, data):
    conn.execute(
        "INSERT INTO structures(entry_id,scope,kind,data,created_at) VALUES(?,?,?,?,?)",
        (entry_id, scope, kind, json.dumps(data, ensure_ascii=False), now_iso()),
    )
    conn.commit()


def latest_structure(conn, entry_id, kind="mindmap"):
    r = conn.execute(
        "SELECT data,created_at FROM structures WHERE entry_id=? AND kind=? ORDER BY id DESC LIMIT 1",
        (entry_id, kind),
    ).fetchone()
    if not r:
        return None
    return {"data": json.loads(r["data"]), "created_at": r["created_at"]}


def stats(conn):
    g = lambda sql: conn.execute(sql).fetchone()[0]
    # 一次索引扫描同时算条目数 / 派生数 / 总字数
    row = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(CASE WHEN is_derived=1 THEN 1 ELSE 0 END),0), "
        "COALESCE(SUM(word_count),0) FROM entries WHERE status='active'").fetchone()
    by_cat = {r[0]: r[1] for r in conn.execute(
        "SELECT category_id, COUNT(*) FROM entries WHERE status='active' GROUP BY category_id")}
    return {
        "entries": row[0],
        "derived": row[1],
        "words": row[2],
        "categories": g("SELECT COUNT(*) FROM categories"),
        "uncategorized": by_cat.get(None, 0),
        "tags": g("SELECT COUNT(*) FROM tags"),
        "jobs": g("SELECT COUNT(*) FROM media_jobs"),
        "combos": g("SELECT COUNT(*) FROM relations WHERE type='combine'"),
        "files": g("SELECT COUNT(*) FROM file_sources"),
    }


# ---------------- file sources ----------------

def save_source(conn, entry_id, info, text_hash_value="", images=None, commit=True):
    """记录文件来源；同一路径重复导入时更新。"""
    conn.execute(
        """INSERT INTO file_sources(entry_id,path,folder,name,ext,kind,size,mtime,hash,images,imported_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(path) DO UPDATE SET entry_id=excluded.entry_id, folder=excluded.folder,
             size=excluded.size, mtime=excluded.mtime, hash=excluded.hash,
             images=excluded.images, imported_at=excluded.imported_at""",
        (entry_id, info["path"], info.get("folder", ""), info.get("name", ""),
         info.get("ext", ""), info.get("kind", "text"), info.get("size", 0),
         info.get("mtime", 0), text_hash_value,
         json.dumps(images or [], ensure_ascii=False), now_iso()),
    )
    if commit:
        conn.commit()


def source_by_path(conn, path):
    r = conn.execute("SELECT * FROM file_sources WHERE path=?", (path,)).fetchone()
    return dict(r) if r else None


def source_by_hash(conn, hv):
    if not hv:
        return None
    r = conn.execute("SELECT * FROM file_sources WHERE hash=? LIMIT 1", (hv,)).fetchone()
    return dict(r) if r else None


def list_sources(conn):
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM file_sources ORDER BY path")]
    for r in rows:
        try:
            r["images"] = json.loads(r.get("images") or "[]")
        except Exception:
            r["images"] = []
    return rows


def source_folders(conn):
    """按文件夹聚合：返回 [{folder,count,words,size,mtime_max}]"""
    rows = conn.execute(
        """SELECT s.folder AS folder, COUNT(*) AS count,
                  COALESCE(SUM(e.word_count),0) AS words, COALESCE(SUM(s.size),0) AS size,
                  MAX(s.mtime) AS mtime_max
           FROM file_sources s LEFT JOIN entries e ON e.id=s.entry_id
           GROUP BY s.folder ORDER BY s.folder""").fetchall()
    return [dict(r) for r in rows]


def delete_source(conn, entry_id):
    conn.execute("DELETE FROM file_sources WHERE entry_id=?", (entry_id,))
    conn.commit()


def bulk_import(conn, items, category_id=None, tags=None, attrib_fn=None, near_dup_fn=None,
                allow_duplicates=None):
    """批量导入。items=[{info, text, images}]，返回 {created, skipped, errors}

    attrib_fn(text, title) -> {"speakers": [...], "attribution": str}，用于识别说话人。
    near_dup_fn(text, title) -> None 或 (entry_id, title, similar_pct)：
        内容级兜底去重（整个库里已有高度相似的文本就跳过），由调用方注入。
    allow_duplicates: 用户人工确认「保留并入库」的重复文件路径集合；集合内的新文件
        绕过哈希重复与 near_dup 兜底，允许与已有条目同时存在（原始条目与磁盘文件都不动）。
    性能：所有写入共用一次提交，逐条用 SAVEPOINT 保证单条失败不影响整批。
    """
    created, skipped, errors = [], [], []
    allow = set(allow_duplicates or ())
    for it in items:
        info = it["info"]
        text = (it.get("text") or "").strip()
        if not text:
            skipped.append({"path": info["path"], "reason": "空文件"})
            continue
        old = source_by_path(conn, info["path"])
        if old and old.get("mtime") == info.get("mtime"):
            skipped.append({"path": info["path"], "reason": "已导入且未修改"})
            continue
        hv = it.get("hash") or ""
        bypass_dup = info["path"] in allow
        if not old and hv and not bypass_dup:
            dup = source_by_hash(conn, hv)
            if dup:
                skipped.append({"path": info["path"],
                                "reason": "内容重复：%s" % os.path.basename(dup["path"])})
                continue
        title = it.get("title") or info.get("name") or "未命名"
        # 内容级去重：与全库已有文本做相似度兜底（不只是文件哈希相同）
        if near_dup_fn and not old and not bypass_dup:
            try:
                hit = near_dup_fn(text, title)
            except Exception:  # noqa: BLE001 去重失败不影响导入
                hit = None
            if hit:
                skipped.append({"path": info["path"],
                                "reason": "内容高度相似《%s》%s%%" % (hit[1], hit[2])})
                continue
        att = {"speakers": [], "attribution": ""}
        if attrib_fn:
            try:
                att = attrib_fn(text, title) or att
            except Exception as e:  # noqa: BLE001
                errors.append({"path": info["path"], "error": "识别说话人失败: %s" % e})
        conn.execute("SAVEPOINT bulk_item")
        try:
            if old:
                eid = old["entry_id"]
                update_entry(conn, eid, title=title, content=text,
                             summary=count_and_summary(text), note="文件更新重扫",
                             attribution=att.get("attribution", ""),
                             speakers=att.get("speakers", []), commit=False)
                created.append({"path": info["path"], "entry_id": eid, "updated": True})
            else:
                eid = create_entry(
                    conn, title=title, content=text, raw_content=text,
                    summary="", source_type="file", source_url=info["path"],
                    category_id=category_id, tags=tags or ["文件导入"],
                    origin="文件：" + info["path"],
                    attribution=att.get("attribution", ""),
                    speakers=att.get("speakers", []), commit=False)
                created.append({"path": info["path"], "entry_id": eid, "updated": False})
            save_source(conn, eid, info, hv, it.get("images"), commit=False)
            set_speakers(conn, eid, att.get("speakers", []), att.get("attribution", ""), commit=False)
            conn.execute("RELEASE SAVEPOINT bulk_item")
        except Exception as e:  # noqa: BLE001 单条失败只回滚这一条
            conn.execute("ROLLBACK TO SAVEPOINT bulk_item")
            conn.execute("RELEASE SAVEPOINT bulk_item")
            errors.append({"path": info["path"], "error": "%s: %s" % (type(e).__name__, e)})
    conn.commit()
    return {"created": created, "skipped": skipped, "errors": errors}


def count_and_summary(text, max_len=120):
    t = " ".join((text or "").split())
    return t[:max_len]


def bulk_delete(conn, ids):
    ids = [int(i) for i in ids or []]
    if not ids:
        return {"deleted": 0}
    conn.execute("DELETE FROM entries WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
    conn.execute("DELETE FROM file_sources WHERE entry_id IN (%s)" % ",".join("?" * len(ids)), ids)
    conn.execute("DELETE FROM entry_speakers WHERE entry_id IN (%s)" % ",".join("?" * len(ids)), ids)
    conn.commit()
    return {"deleted": len(ids)}


# ---------------- speakers / attribution ----------------

def set_speakers(conn, entry_id, speakers, attribution=None, source="auto", keep_manual=True, commit=True):
    """写入说话人表（用于跨文章检索“某人说过什么”）。keep_manual=True 时保留人工核对过的行。"""
    if keep_manual:
        conn.execute("DELETE FROM entry_speakers WHERE entry_id=? AND source='auto'", (entry_id,))
    else:
        conn.execute("DELETE FROM entry_speakers WHERE entry_id=?", (entry_id,))
    ts = now_iso()
    for s in speakers or []:
        nm = (s.get("name") or "").strip()
        if not nm:
            continue
        conn.execute(
            """INSERT INTO entry_speakers(entry_id,name,role,speak_count,source,created_at)
               VALUES(?,?,?,?,?,?)""",
            (entry_id, nm, s.get("role", ""), int(s.get("count") or 1),
             "manual" if s.get("manual") else source, ts))
    if attribution is not None:
        conn.execute("UPDATE entries SET attribution=? WHERE id=?", (attribution or "", entry_id))
    if commit:
        conn.commit()


def entry_speakers(conn, entry_id):
    rows = [dict(r) for r in conn.execute(
        "SELECT name,role,speak_count,source FROM entry_speakers WHERE entry_id=? ORDER BY speak_count DESC, id",
        (entry_id,))]
    return rows


def list_speakers(conn, q=None, limit=200):
    """全库人物榜（v1.12）：按人名聚合，过滤角色/元数据/口头语；带所在分类与出现统计。"""
    import attrib
    sql = ("SELECT s.name AS name, MAX(s.role) AS role, COUNT(DISTINCT s.entry_id) AS entries, "
           "SUM(s.speak_count) AS speaks, COALESCE(SUM(e.word_count),0) AS words, "
           "GROUP_CONCAT(DISTINCT COALESCE(c.name, '未分类')) AS cats "
           "FROM entry_speakers s JOIN entries e ON e.id=s.entry_id AND e.status='active' "
           "LEFT JOIN categories c ON c.id=e.category_id ")
    args = []
    if q:
        sql += "WHERE s.name LIKE ? "
        args.append("%" + q + "%")
    sql += " GROUP BY s.name ORDER BY entries DESC, speaks DESC"
    out = []
    for r in conn.execute(sql, args):
        d = dict(r)
        if not attrib.is_person_name(d.get("name")):
            continue
        if int(d.get("speaks") or 0) < 2:  # 全库只出现一次的多为 ASR 误听片段，不进榜单
            continue
        d["cats"] = [x for x in (d.get("cats") or "").split(",") if x][:8]
        d["cat_count"] = len(d["cats"])
        out.append(d)
        if len(out) >= limit:
            break
    return out


def entries_by_speaker(conn, name, limit=200):
    """某个人名关联的全部文章（v1.12）：带每篇出现次数、原文片段、所在分类。"""
    ids = [r[0] for r in conn.execute(
        "SELECT DISTINCT entry_id FROM entry_speakers WHERE name=? LIMIT ?", (name, limit))]
    if not ids:
        return []
    rows = conn.execute(
        "SELECT * FROM entries WHERE status='active' AND id IN (%s) ORDER BY created_at DESC" %
        ",".join("?" * len(ids)), ids).fetchall()
    tmap = entry_tags_map(conn, ids)
    cat_names = {r["id"]: r["name"] for r in conn.execute("SELECT id,name FROM categories")}
    out = []
    for row in rows:
        e = row_to_entry(conn, row, tmap)
        content = e.get("content") or ""
        cnt = content.count(name) if name else 0
        e["hits"] = max(cnt, 1)
        idx = content.find(name) if name else -1
        if idx < 0:
            e["snippet"] = (e.get("attribution") or e.get("summary") or content[:120] or "").replace("\n", " ")
        else:
            lo = max(0, idx - 40); hi = min(len(content), idx + len(name) + 90)
            e["snippet"] = ("…" if lo > 0 else "") + content[lo:hi].replace("\n", " ") + ("…" if hi < len(content) else "")
        e["category_name"] = cat_names.get(e.get("category_id"), "") or "未分类"
        e.pop("content", None)
        e.pop("raw_content", None)
        out.append(e)
    return out


def rebuild_speakers(conn):
    """按严格人名规则重扫全库：清掉旧的自动识别噪声，保留人工核对行。"""
    import attrib
    conn.execute("DELETE FROM entry_speakers WHERE source='auto'")
    conn.commit()
    rows = conn.execute("SELECT id,title,content FROM entries WHERE status='active'").fetchall()
    ts = now_iso()
    n = 0
    kept = 0
    for r in rows:
        text = r["content"] or ""
        n += 1
        if not text.strip():
            continue
        res = attrib.detect_rules(text, r["title"] or "")
        for sp in (res.get("speakers") or []):
            nm = (sp.get("name") or "").strip()
            if not attrib.is_person_name(nm):
                continue
            conn.execute(
                "INSERT INTO entry_speakers(entry_id,name,role,speak_count,source,created_at) VALUES(?,?,?,?,?,?)",
                (r["id"], nm, sp.get("role", ""), int(sp.get("count") or 1), "auto", ts))
            kept += 1
        if n % 40 == 0:
            conn.commit()
    conn.commit()
    return {"entries": n, "speaker_rows": kept, "speakers": len(list_speakers(conn, limit=500))}
