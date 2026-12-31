#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一条（或一批）网址直接采集入库（v1.20）

支持三类来源：
1. X / Twitter 单条或一串帖子（图文、视频、引用、话题线）——走 api.fxtwitter.com，
   逐张下载图片落到本地 media 目录并登记到 entry_media，正文按 Markdown 重排。
2. 通用网页（博客、公众号、文档页）——先试 MarkItDown（保留标题层级/列表/表格），
   失败退回内置抽取器。
3. YouTube / B 站等视频页——抓标题、简介与封面，并登记为素材（转写交给「转换文本库」）。

设计取向：一次粘贴多个链接 = 一次批量入库；同一作者连续的多条 X 链接自动合并成一条
「话题线」条目，避免知识库被拆成碎片。所有网络 IO 只依赖标准库。
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(APP_DIR)
DATA_DIR = os.environ.get("ZP_DATA_DIR") or os.path.join(BASE_DIR, "data")
MEDIA_ROOT = os.path.join(DATA_DIR, "media")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
UA_BOT = "TelegramBot (like TwitterBot)"   # fxtwitter 对无 UA 请求偶发超时，Bot UA 更稳

URL_RE = re.compile(r"https?://[^\s<>\"'“”（）()\[\]【】，。；]+", re.I)
X_HOSTS = ("x.com", "twitter.com", "mobile.twitter.com", "m.twitter.com", "vxtwitter.com", "fxtwitter.com")
VIDEO_HOSTS = ("youtube.com", "youtu.be", "bilibili.com", "b23.tv", "vimeo.com", "douyin.com")

# 各种域名 → 采集方式
KIND_WEB = "web"
KIND_X = "x"
KIND_VIDEO = "video"


# ---------------------------------------------------------------- 基础
def parse_urls(text):
    """从一段粘贴文本里取出所有网址（去重、保持顺序）。"""
    raw = str(text or "")
    found = []
    for m in URL_RE.finditer(raw):
        u = m.group(0).rstrip("。，、；:!?.,;:!?")
        if u and u not in found:
            found.append(u)
    if not found and raw.strip() and re.match(r"^[A-Za-z0-9\-._]+\.[A-Za-z]{2,}/\S*$", raw.strip()):
        found = ["https://" + raw.strip()]
    return found


def _host(url):
    try:
        return (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def kind_of(url):
    host = _host(url)
    if any(host == h or host.endswith("." + h) for h in X_HOSTS):
        return KIND_X
    if any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS):
        return KIND_VIDEO
    return KIND_WEB


def x_status_id(url):
    """从 x.com/用户/status/123 或 /i/web/status/123 里取数字 id。"""
    m = re.search(r"/status(?:es)?/(\d{1,25})", str(url or ""))
    return m.group(1) if m else ""


def _get(url, timeout=45, headers=None, max_bytes=12 * 1024 * 1024):
    h = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(max_bytes), dict(r.headers)


def _get_json(url, timeout=45):
    raw, _ = _get(url, timeout=timeout, headers={"Accept": "application/json", "User-Agent": UA_BOT})
    return json.loads(raw.decode("utf-8", "replace"))


def _safe(s, limit=80):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(s or "")).strip()
    s = re.sub(r"\s+", " ", s)
    return (s or "未命名")[:limit]


def _media_dir(tag):
    d = os.path.join(MEDIA_ROOT, "x", _safe(tag, 40))
    os.makedirs(d, exist_ok=True)
    return d


def download(url, dest_dir, name, timeout=60):
    """下载一张图/一段视频。返回 (本地绝对路径, 错误)。"""
    if not url:
        return "", "空地址"
    if url.startswith("//"):
        url = "https:" + url
    ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".m4a", ".mov"):
        ext = ".mp4" if "/video" in url or "video.twimg" in url else ".jpg"
    fp = os.path.join(dest_dir, "%s%s" % (_safe(name, 60), ext))
    if os.path.isfile(fp) and os.path.getsize(fp) > 1024:
        return fp, ""
    try:
        raw, _ = _get(url, timeout=timeout)
        if not raw:
            return "", "空响应"
        with open(fp, "wb") as f:
            f.write(raw)
        return fp, ""
    except Exception as ex:  # noqa: BLE001
        return "", "%s: %s" % (type(ex).__name__, str(ex)[:120])


# ---------------------------------------------------------------- X / Twitter
def _expand_facets(tweet):
    """把 facets 里的短链/提及替换回原文，得到可直接阅读的正文。"""
    text = (tweet.get("text") or "").replace("\r", "")
    raw = (tweet.get("raw_text") or {})
    for f in (raw.get("facets") or []):
        rep = f.get("replacement") or ""
        orig = f.get("original") or ""
        if not rep:
            continue
        typ = f.get("type") or ""
        if typ == "url" and orig and orig not in rep:
            text = text.replace(rep, "%s（%s）" % (orig, rep) if len(rep) < 40 else "%s %s" % (orig, rep))
        elif typ == "media" and rep in text:
            text = text.replace(rep, "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def fetch_tweet(status_id):
    """读取一条推文的完整结构化数据。"""
    sid = str(status_id or "").strip()
    if not sid.isdigit():
        raise ValueError("不是有效的推文 id：%s" % sid)
    last = ""
    for attempt in range(3):
        try:
            data = _get_json("https://api.fxtwitter.com/i/status/%s" % sid, timeout=45)
            tw = (data or {}).get("tweet") or {}
            if tw:
                return tw
            last = "接口返回空内容"
        except Exception as ex:  # noqa: BLE001
            last = "%s: %s" % (type(ex).__name__, str(ex)[:160])
        time.sleep(1.2 + attempt)
    raise ValueError("读取推文失败（%s）：%s" % (sid, last))


def _tweet_media_items(tw):
    """统一的媒体清单：[{kind,url,thumb,width,height,duration}]。"""
    out = []
    media = tw.get("media") or {}
    for m in (media.get("all") or media.get("photos") or media.get("videos") or []):
        if not isinstance(m, dict):
            continue
        typ = (m.get("type") or "").lower()
        kind = "video" if typ in ("video", "gif") else "image"
        best = m.get("url") or ""
        if kind == "video":
            # 取码率最高的 mp4，退回 thumbnail
            fmts = [f for f in (m.get("formats") or []) if (f.get("container") or "") == "mp4"]
            fmts.sort(key=lambda f: f.get("bitrate") or 0)
            best = (fmts[-1].get("url") if fmts else "") or best
        out.append({"kind": kind, "url": best, "thumb": m.get("thumbnail_url") or "",
                    "width": int(m.get("width") or 0), "height": int(m.get("height") or 0),
                    "duration": float(m.get("duration") or 0)})
    return out


def _tweet_block(tw, idx=0, with_media=True, download_video=False):
    """把一条推文渲染成 Markdown 片段（图片另由调用方登记）。"""
    au = tw.get("author") or {}
    name = au.get("name") or au.get("screen_name") or ""
    handle = au.get("screen_name") or ""
    text = _expand_facets(tw)
    created = tw.get("created_at") or ""
    lines = []
    if idx:
        lines.append("### %d. %s" % (idx, ((text.split("\n")[0] or "")[:60] or "（无正文）")))
        lines.append("")
    if text:
        lines.append(text)
        lines.append("")
    stats = []
    for key, label in (("likes", "赞"), ("retweets", "转"), ("replies", "评"),
                       ("quotes", "引用"), ("bookmarks", "收藏"), ("views", "浏览")):
        v = tw.get(key)
        if v not in (None, ""):
            stats.append("%s %s" % (label, v))
    meta = []
    if handle:
        meta.append("@%s（%s）" % (handle, name) if name and name != handle else "@%s" % handle)
    if created:
        meta.append(created)
    if stats:
        meta.append(" · ".join(stats))
    if meta:
        lines.append("> " + " ｜ ".join(meta))
        lines.append("")
    if tw.get("url"):
        lines.append("原帖：%s" % tw["url"])
        lines.append("")
    q = tw.get("quote")
    if isinstance(q, dict) and (q.get("text") or ""):
        qa = q.get("author") or {}
        lines.append("> **引用 @%s**：%s" % (qa.get("screen_name") or "", _expand_facets(q)[:600]))
        lines.append("")
    rt = tw.get("replying_to")
    if rt:
        lines.append("> 回复 @%s" % rt)
        lines.append("")
    if with_media:
        for m in _tweet_media_items(tw):
            if m["kind"] == "video":
                if m["url"]:
                    lines.append("视频（%.0f 秒）：%s" % (m["duration"] or 0, m["url"]))
                    lines.append("")
    return "\n".join(lines).strip() + "\n"


def _tweet_title(tw, merged=0):
    au = tw.get("author") or {}
    handle = au.get("screen_name") or ""
    text = _expand_facets(tw)
    first = ""
    for seg in re.split(r"[。！？!?\n]", text):
        seg = seg.strip()
        if len(seg) >= 4:
            first = seg
            break
    if not first:
        first = (text.strip() or "（无正文）")[:40]
    first = re.sub(r"\s+", " ", first)[:46]
    prefix = "@%s" % handle if handle else "推文"
    if merged:
        return "%s 的话题线（%d 条）：%s" % (prefix, merged, first)
    return "%s：%s" % (prefix, first)


# ---------------------------------------------------------------- 通用网页
def fetch_web_markdown(url):
    """网页 → Markdown（优先 MarkItDown，失败退内置抽取）。返回 {title, markdown, engine}。"""
    import integrations
    try:
        got = integrations.md_convert(url)
        if got.get("markdown"):
            return {"title": got.get("title") or url, "markdown": got["markdown"],
                    "engine": got.get("engine") or "markitdown"}
    except Exception:  # noqa: BLE001
        pass
    import documents
    res = documents.fetch_web(url)
    text = (res.get("text") or "").strip()
    if not text:
        raise ValueError("这个页面没有抓到正文（可能需要登录），可以另存为文件后再导入")
    return {"title": res.get("title") or url, "markdown": text, "engine": "builtin"}


def _video_page(url):
    """视频页只登记标题/简介/封面，转写交给「转换文本库」。"""
    import documents
    host = _host(url)
    title, desc, cover = "", "", ""
    try:
        res = documents.fetch_web(url)
        title = res.get("title") or ""
        desc = (res.get("text") or "")[:1500]
    except Exception as ex:  # noqa: BLE001
        desc = "（页面正文抓取失败：%s）" % str(ex)[:120]
    if "youtube" in host or "youtu.be" in host:
        vid = ""
        m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{6,20})", url)
        if m:
            vid = m.group(1)
        if vid:
            cover = "https://i.ytimg.com/vi/%s/hqdefault.jpg" % vid
    md = ["# %s" % (title or url), "", "视频来源：%s" % url, ""]
    if desc:
        md += ["## 页面文字", "", desc, ""]
    md += ["## 下一步", "",
           "- 想把口播转成文字：用侧栏「转换文本库」把这个链接跑一遍，转完自动入库。",
           "- 想直接拆解知识点：入库后点「穿透整理」。", ""]
    return {"title": title or url, "markdown": "\n".join(md), "cover": cover}


# ---------------------------------------------------------------- 主流程
def ingest(conn, raw_input, want_images=True, download_video=False, auto_ai=None,
           category_id=None, force=False, per_url=False):
    """把一段（可能含多个链接的）文本全部采集入库。

    per_url=False 时，同一作者的连续 X 链接合并成一条话题线条目。
    返回 {"ok", "results":[{kind,url,entry_id,title,images,chars,duplicate,error}], "count"}
    """
    import db as _db

    urls = parse_urls(raw_input)
    if not urls:
        raise ValueError("没有识别到网址，请粘贴形如 https://x.com/用户/status/123 的链接")

    results = []
    # 1) 先按来源分类，X 的连续同作者合并
    groups = []          # [{"kind":"x","author":"","ids":[...],"urls":[...]}]
    for u in urls:
        k = kind_of(u)
        if k == KIND_X:
            sid = x_status_id(u)
            if not sid:
                results.append({"kind": "x", "url": u, "error": "这不是单条帖子链接（缺少 /status/数字）"})
                continue
            if groups and groups[-1]["kind"] == KIND_X and not per_url:
                groups[-1]["ids"].append(sid)
                groups[-1]["urls"].append(u)
            else:
                groups.append({"kind": KIND_X, "ids": [sid], "urls": [u]})
        else:
            groups.append({"kind": k, "ids": [], "urls": [u]})

    for g in groups:
        try:
            if g["kind"] == KIND_X:
                r = _ingest_x_group(conn, g, want_images, download_video, category_id, force, per_url)
            elif g["kind"] == KIND_VIDEO:
                r = _ingest_video(conn, g["urls"][0], category_id, force)
            else:
                r = _ingest_web(conn, g["urls"][0], category_id, force)
            results.extend(r)
        except Exception as ex:  # noqa: BLE001
            for u in g["urls"]:
                results.append({"kind": g["kind"], "url": u, "error": "%s: %s" % (type(ex).__name__, str(ex)[:200])})

    ok_n = len([x for x in results if x.get("entry_id")])
    return {"ok": ok_n > 0, "count": ok_n, "results": results,
            "urls": len(urls), "auto_ai": auto_ai}


def _existing(conn, url):
    row = conn.execute("SELECT id FROM entries WHERE source_url=? AND status='active' ORDER BY id LIMIT 1",
                       (url,)).fetchone()
    return row["id"] if row else None


def _ingest_web(conn, url, category_id=None, force=False):
    import db as _db
    old = None if force else _existing(conn, url)
    if old:
        return [{"kind": "web", "url": url, "entry_id": old, "duplicate": True,
                 "title": "（已存在，跳过一次）"}]
    got = fetch_web_markdown(url)
    title = _safe(got.get("title") or url, 90)
    host = _host(url)
    eid = _db.create_entry(conn, title, got["markdown"], summary="", source_type="web",
                           source_url=url, author="", platform=host,
                           category_id=category_id, note="网址采集：%s" % url)
    return [{"kind": "web", "url": url, "entry_id": eid, "title": title,
             "chars": len(got["markdown"]), "engine": got.get("engine"), "images": 0}]


def _ingest_video(conn, url, category_id=None, force=False):
    import db as _db
    old = None if force else _existing(conn, url)
    if old:
        return [{"kind": "video", "url": url, "entry_id": old, "duplicate": True,
                 "title": "（已存在，跳过一次）"}]
    got = _video_page(url)
    title = _safe(got.get("title") or url, 90)
    eid = _db.create_entry(conn, title, got["markdown"], summary="", source_type="video_url",
                           source_url=url, platform=_host(url), category_id=category_id,
                           note="视频页采集：%s" % url)
    nimg = 0
    cover = got.get("cover")
    media_errors = []
    if cover:
        d = _media_dir("video_%d" % eid)
        fp, err = download(cover, d, "cover")
        if fp:
            _db.add_entry_media(conn, eid, url=cover, local_path=fp, kind="image", alt="封面", sort=0)
            nimg = 1
        else:
            media_errors.append({"kind": "cover", "url": cover, "error": err})
    return [{"kind": "video", "url": url, "entry_id": eid, "title": title,
             "chars": len(got["markdown"]), "images": nimg, "media_errors": media_errors}]


def _ingest_x_group(conn, g, want_images=True, download_video=False, category_id=None, force=False,
                    per_url=False):
    import db as _db
    tweets = []
    errs = []
    for sid in g["ids"]:
        try:
            tweets.append(fetch_tweet(sid))
        except Exception as ex:  # noqa: BLE001
            errs.append({"kind": "x", "url": "https://x.com/i/status/%s" % sid,
                         "error": str(ex)[:200]})
    if not tweets:
        return errs or [{"kind": "x", "url": g["urls"][0], "error": "没有取到任何帖子"}]

    # 合并成一条（同作者话题线），或逐条入库
    if per_url:
        chunks = [[t] for t in tweets]
    else:
        # 按作者再分组：一条「话题线」只属于同一作者，避免把不同人的帖子硬塞进一条。
        by_auth = []
        for t in tweets:
            sn = (t.get("author") or {}).get("screen_name") or ""
            if by_auth and by_auth[-1][0] == sn:
                by_auth[-1][1].append(t)
            else:
                by_auth.append([sn, [t]])
        chunks = [c[1] for c in by_auth]
    out = []
    for chunk in chunks:
        main = chunk[0]
        handle = (main.get("author") or {}).get("screen_name") or ""
        url0 = main.get("url") or g["urls"][0]
        old = None if force else _existing(conn, url0)
        if old:
            out.append({"kind": "x", "url": url0, "entry_id": old, "duplicate": True,
                        "title": "（已存在，跳过一次）"})
            continue
        title = _tweet_title(main, merged=len(chunk) if len(chunk) > 1 else 0)
        title = _safe(title, 90)
        parts = []
        if len(chunk) > 1:
            au = main.get("author") or {}
            parts.append("# @%s 的话题线（%d 条）" % (handle, len(chunk)))
            parts.append("")
            if au.get("description"):
                parts.append("> %s" % str(au["description"]).replace("\n", " ")[:200])
                parts.append("")
        for i, tw in enumerate(chunk):
            parts.append(_tweet_block(tw, idx=i + 1 if len(chunk) > 1 else 0,
                                      download_video=download_video))
        body = re.sub(r"\n{3,}", "\n\n", "\n".join(parts)).strip() + "\n"
        au = main.get("author") or {}
        eid = _db.create_entry(
            conn, title, body, raw_content=json.dumps(chunk, ensure_ascii=False),
            summary=au.get("description") or "", source_type="x",
            source_url=url0, author=au.get("name") or handle,
            platform="x.com", category_id=category_id, note="X 采集：%s" % url0)

        # 图片/视频落盘
        nimg = 0
        nvid = 0
        media_errors = []
        d = _media_dir("tweet_%s" % (x_status_id(url0) or eid))
        sort = 0
        for ti, tw in enumerate(chunk):
            for mi, m in enumerate(_tweet_media_items(tw)):
                if m["kind"] == "image":
                    if not want_images:
                        continue
                    src = m["url"] or m["thumb"]
                    fp, err = download(src, d, "img_%d_%d" % (ti + 1, mi + 1))
                    if fp:
                        _db.add_entry_media(conn, eid, url=src, local_path=fp, kind="image",
                                            width=m["width"], height=m["height"],
                                            alt="图 %d-%d" % (ti + 1, mi + 1), sort=sort)
                        sort += 1
                        nimg += 1
                    else:
                        media_errors.append({"kind": "image", "url": src, "error": err})
                    continue
                # 视频：默认只留封面+链接，可选下载原片
                if m["thumb"]:
                    fp, err = download(m["thumb"], d, "vid_%d_%d_thumb" % (ti + 1, mi + 1))
                    if fp:
                        _db.add_entry_media(conn, eid, url=m["thumb"], local_path=fp, kind="image",
                                            width=m["width"], height=m["height"],
                                            alt="视频封面 %d-%d" % (ti + 1, mi + 1), sort=sort)
                        sort += 1
                        nimg += 1
                    else:
                        media_errors.append({"kind": "thumb", "url": m["thumb"], "error": err})
                if download_video and m["url"]:
                    fp, err = download(m["url"], d, "vid_%d_%d" % (ti + 1, mi + 1), timeout=180)
                    if fp:
                        _db.add_entry_media(conn, eid, url=m["url"], local_path=fp, kind="video",
                                            width=m["width"], height=m["height"],
                                            alt="视频 %d-%d" % (ti + 1, mi + 1), sort=sort)
                        sort += 1
                        nvid += 1
                    else:
                        media_errors.append({"kind": "video", "url": m["url"], "error": err})
        if nimg or nvid:
            # 正文末尾补一段媒体清单，Obsidian / 导出都能看到
            tail = ["", "## 媒体", ""]
            for row in _db.list_entry_media(conn, eid):
                tail.append("- %s：%s" % (row.get("kind") or "image", row.get("alt") or row.get("url")))
            try:
                _db.update_entry(conn, eid, content=body + "\n".join(tail) + "\n", note="补媒体清单")
            except Exception:
                pass
        out.append({"kind": "x", "url": url0, "entry_id": eid, "title": title,
                    "chars": len(body), "images": nimg, "videos": nvid,
                    "tweets": len(chunk), "author": handle,
                    "media_errors": media_errors})
    return errs + out
