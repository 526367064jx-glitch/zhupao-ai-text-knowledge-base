# -*- coding: utf-8 -*-
"""内容级近重复检测：用 64 位 SimHash 给全库文本做语义指纹。

新导入的文本先算指纹，再和「已有全部条目」+「本批已保留条目」比对：
汉明距离 ≤ 阈值（默认 6/64，约 ≥90% 相似）即判为重复，跳过不导。
指纹持久化在 content_fingerprints 表，只对缺失条目增量重建——打开即用、不阻塞。
"""
import datetime
import hashlib
import re

_TOKEN = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+")
_URL = re.compile(r"https?://\S+")
_MASK64 = (1 << 64) - 1
MAX_TOKENS = 2000


def _tokens(text):
    return _TOKEN.findall(_URL.sub(" ", text or ""))


def simhash64(text):
    """64 位 SimHash：逐 token 取 64 位哈希，按位加权投票。

    为速度起见，超长文本先均匀采样到最多 MAX_TOKENS 个 token（近重复判定足够，不影响准确度）。
    """
    v = [0] * 64
    toks = _tokens(text)
    if not toks:
        return 0
    if len(toks) > MAX_TOKENS:
        step = len(toks) / float(MAX_TOKENS)
        toks = [toks[int(i * step)] for i in range(MAX_TOKENS)]
    for tok in toks:
        h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest(), "little")
        for i in range(64):
            v[i] += 1 if (h >> i) & 1 else -1
    fp = 0
    for i in range(64):
        if v[i] > 0:
            fp |= (1 << i)
    return fp


def hamming(a, b):
    return bin(a ^ b).count("1")


def ensure_table(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS content_fingerprints(
             entry_id INTEGER PRIMARY KEY, fp INTEGER NOT NULL,
             wc INTEGER DEFAULT 0, updated_at TEXT)""")


def rebuild_missing(conn):
    """只给还没有指纹的 active 条目补算指纹（增量，不重复计算）。返回条数。"""
    ensure_table(conn)
    rows = conn.execute(
        "SELECT e.id AS id, e.content AS content FROM entries e "
        "LEFT JOIN content_fingerprints f ON f.entry_id=e.id "
        "WHERE e.status='active' AND e.is_derived=0 AND f.entry_id IS NULL").fetchall()
    if not rows:
        return 0
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for r in rows:
        ctext = r["content"] or ""
        fp = simhash64(ctext)
        # SQLite INTEGER 是有符号 64 位，超过 2^63 会溢出，这里转成有符号存，读回时再还原。
        signed = fp if fp < (1 << 63) else fp - (1 << 64)
        conn.execute(
            "INSERT OR REPLACE INTO content_fingerprints(entry_id,fp,wc,updated_at) VALUES(?,?,?,?)",
            (r["id"], signed, len(ctext), ts))
    conn.commit()
    return len(rows)


def load_fps(conn):
    """载入全库指纹池 [(fp, entry_id, title)]，用于比对。"""
    ensure_table(conn)
    rows = conn.execute(
        "SELECT f.fp AS fp, e.id AS id, e.title AS title FROM content_fingerprints f "
        "JOIN entries e ON e.id=f.entry_id WHERE e.status='active'").fetchall()
    return [((int(r["fp"]) & _MASK64), r["id"], r["title"] or "") for r in rows]


def match(fp, pool, threshold=6):
    """在 pool 里找最相似的指纹；返回 (entry_id, title, 相似度%) 或 None。"""
    best = None
    for pfp, pid, title in pool:
        d = hamming(fp, pfp)
        if d <= threshold and (best is None or d < best[0]):
            best = (d, pid, title)
    if not best:
        return None
    pct = int(round((64 - best[0]) / 64 * 100))
    return (best[1], best[2], pct)
