# -*- coding: utf-8 -*-
"""产出资产包：把文本库、整理库、知识架构 / 图谱打成一个可被
Obsidian / Notion / Google 文档 / 飞书 / 腾讯文档 读取与导入的 zip。

结构（zip 内）：
  00_开始使用.md          各软件导入步骤 + 包说明
  manifest.json           机器可读清单（条目索引、路径、统计）
  索引.csv                Excel / Notion / 飞书 / 腾讯文档 可直接导入的索引表
  文本库/<分类>/<id>_<标题>.md   带 YAML frontmatter 的 Markdown（Obsidian 原生）
  整理数据库/<id>_<类型>_<标题>.md  AI 穿透 / 整理成果
  合并全文/分类_<分类>.md  按分类合并的单文件（便于 Google 文档 / 飞书 / 腾讯文档一次导入）
  知识架构/知识架构.md     主干 / 枝 / 细枝 / 叶 / 花 / 果 层级大纲
  知识图谱/知识图谱.html   浏览器直接打开的交互图谱（单文件）
  知识图谱/知识图谱.canvas Obsidian JSON Canvas
  知识图谱/知识图谱.json   图谱原始数据
  Word版/文本库合集.docx   （可选）Word 合集
"""
import os
import re
import io
import csv
import json
import html
import shutil
import zipfile
import tempfile
import datetime

import db
import aikb
import graph
import kn
from xml.sax.saxutils import escape as _xesc

SCHEMA = "zhuopao-assetpack/1"
_ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def _safe(name, fallback="未命名", limit=70):
    s = _ILLEGAL.sub(" ", str(name or "")).strip().strip(".")
    s = re.sub(r"\s+", " ", s)
    if not s:
        s = fallback
    if len(s) > limit:
        s = s[:limit].rstrip()
    return s


def _yq(v):
    """YAML 值：字符串用 JSON 双引号，数字/布尔原样。"""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    return json.dumps(str(v), ensure_ascii=False)


def _front(fields):
    out = ["---"]
    for k, v in fields.items():
        if isinstance(v, list):
            out.append("%s: %s" % (k, json.dumps([str(x) for x in v], ensure_ascii=False)))
        else:
            out.append("%s: %s" % (k, _yq(v)))
    out.append("---")
    return "\n".join(out)


def _json_list(s):
    try:
        v = json.loads(s or "[]")
        return v if isinstance(v, list) else []
    except Exception:
        return []


def _join_lines(v):
    if isinstance(v, list):
        return "\n".join(str(x) for x in v)
    return str(v or "")


def collect(conn, opts):
    """读取要打包的数据。"""
    scope = (opts.get("scope") or "all").strip()
    cat_ids = opts.get("category_ids") or []
    cats = [dict(r) for r in conn.execute("SELECT id, name, parent_id FROM categories ORDER BY sort, id").fetchall()]
    cat_map = {c["id"]: c["name"] for c in cats}
    where, args = [], []
    if scope == "category" and cat_ids:
        ph = ",".join("?" for _ in cat_ids)
        where.append("(e.category_id IN (%s))" % ph)
        args.extend(int(x) for x in cat_ids)
    elif scope == "uncategorized":
        where.append("e.category_id IS NULL")
    sql = ("SELECT e.id, e.uid, e.title, e.content, e.summary, e.source_type, e.source_url, "
           "e.author, e.platform, e.category_id, e.word_count, e.created_at, e.updated_at, "
           "e.speakers, e.attribution FROM entries e "
           + ("WHERE " + " AND ".join(where) + " " if where else "")
           + "ORDER BY e.category_id IS NULL, e.category_id, e.id")
    entries = [dict(r) for r in conn.execute(sql, args).fetchall()]
    tags = {}
    for r in conn.execute("SELECT et.entry_id, t.name FROM entry_tags et JOIN tags t ON t.id = et.tag_id"):
        tags.setdefault(r["entry_id"], []).append(r["name"])
    for e in entries:
        e["category"] = cat_map.get(e["category_id"]) or "未分类"
        e["tags"] = sorted(tags.get(e["id"], []))
    organized = []
    if opts.get("include_organized", True):
        organized = [dict(r) for r in conn.execute(
            "SELECT * FROM organize ORDER BY id DESC").fetchall()]
        if scope == "category" and cat_ids:
            names = {cat_map.get(int(c), "") for c in cat_ids}
            organized = [o for o in organized if not o.get("category") or o.get("category") in names or not names]
    kn_data = None
    try:
        kn_data = kn.tree(conn)
    except Exception:
        kn_data = {"nodes": [], "links": [], "domains": []}
    gr = None
    if opts.get("include_graph", True):
        try:
            lim = int(opts.get("graph_limit") or 320)
            gr = graph.build(conn, limit=lim)
        except Exception:
            gr = None
    return {"entries": entries, "organized": organized, "kn": kn_data, "graph": gr,
            "cats": cats, "cat_map": cat_map, "scope": scope}


def _entry_md(e):
    fm = _front({
        "title": e["title"], "id": e["id"], "uid": e.get("uid") or "",
        "category": e["category"], "tags": e.get("tags") or [],
        "source": e.get("source_type") or "", "source_url": e.get("source_url") or "",
        "author": e.get("author") or "", "platform": e.get("platform") or "",
        "word_count": int(e.get("word_count") or 0),
        "created_at": e.get("created_at") or "", "updated_at": e.get("updated_at") or "",
    })
    parts = [fm, "", "# " + (e.get("title") or "未命名"), ""]
    if e.get("summary"):
        parts += ["> **摘要**：" + str(e["summary"]).replace("\n", " "), ""]
    parts += [e.get("content") or ""]
    if e.get("source_url"):
        parts += ["", "---", "", "原链接：" + str(e["source_url"])]
    return "\n".join(parts).rstrip() + "\n"


def _org_md(o):
    parts = ["# " + (o.get("title") or "整理成果"), ""]
    meta = []
    if o.get("kind"):
        meta.append("类型：%s" % o["kind"])
    if o.get("category"):
        meta.append("分类：%s" % o["category"])
    if o.get("source"):
        meta.append("来源：%s" % o["source"])
    if o.get("model"):
        meta.append("模型：%s" % o["model"])
    if o.get("created_at"):
        meta.append("时间：%s" % o["created_at"])
    if o.get("entry_id"):
        meta.append("关联文本 id：%s" % o["entry_id"])
    if meta:
        parts += ["> " + " ｜ ".join(meta), ""]
    if o.get("summary"):
        parts += ["## 摘要", "", str(o["summary"]), ""]
    if o.get("structure"):
        parts += ["## 结构", "", str(o["structure"]), ""]
    theses = _json_list(o.get("theses"))
    if theses:
        parts += ["## 核心论点", ""] + ["- " + str(x) for x in theses] + [""]
    questions = _json_list(o.get("questions"))
    if questions:
        parts += ["## 问题", ""]
        for q in questions:
            if isinstance(q, dict):
                qtxt = q.get("q") or q.get("question") or q.get("text") or json.dumps(q, ensure_ascii=False)
                parts.append("- " + str(qtxt))
            else:
                parts.append("- " + str(q))
        parts.append("")
    if o.get("answer"):
        parts += ["## 解答", "", str(o["answer"]), ""]
    if o.get("content"):
        parts += ["## 正文", "", str(o["content"]), ""]
    return "\n".join(parts).rstrip() + "\n"


def _kn_md(kn_data):
    nodes = kn_data.get("nodes") or []
    links = kn_data.get("links") or []
    if not nodes:
        return "# 知识架构\n\n（暂未建立知识节点。可在「知识架构」里导入教材 / 文本后自动识别生成。）\n"
    by_domain = {}
    for n in nodes:
        by_domain.setdefault(n.get("domain") or "未分领域", []).append(n)
    by_parent = {}
    ids = {n["id"] for n in nodes}
    roots = []
    for n in nodes:
        pid = n.get("parent_id")
        if pid and pid in ids:
            by_parent.setdefault(pid, []).append(n)
        else:
            roots.append(n)
    lines = ["# 知识架构", "", "> 节点层级：主干 / 枝 / 细枝 / 叶 / 花 / 果。由文本库自动识别与人工整理生成。", ""]
    kind_label = {"trunk": "主干", "branch": "枝", "twig": "细枝", "leaf": "叶", "flower": "花", "fruit": "果"}

    def walk(n, depth):
        ind = "  " * depth
        k = kind_label.get(n.get("kind"), n.get("kind") or "")
        t = n.get("title") or "未命名"
        lines.append("%s- **%s**（%s）" % (ind, t, k))
        if n.get("summary"):
            lines.append("%s  - %s" % (ind, str(n["summary"]).replace("\n", " ")))
        if n.get("body"):
            body = str(n["body"]).strip().replace("\n", "\n" + "  " * (depth + 2))
            lines.append("%s  - 内容：%s" % (ind, body))
        for c in sorted(by_parent.get(n["id"], []), key=lambda x: (x.get("sort") or 0, x["id"])):
            walk(c, depth + 1)

    for dom in sorted(by_domain.keys()):
        lines += ["", "## " + dom, ""]
        dnodes = by_domain[dom]
        droots = [n for n in dnodes if not n.get("parent_id") or n["parent_id"] not in ids]
        for n in sorted(droots, key=lambda x: (x.get("sort") or 0, x["id"])):
            walk(n, 0)
    if links:
        lines += ["", "## 关联关系", ""]
        for l in links:
            s = l.get("src_title") or l.get("src_id")
            d = l.get("dst_title") or l.get("dst_id")
            lab = l.get("label") or l.get("relation") or ""
            lines.append("- **%s** → **%s**  %s" % (s, d, ("（%s）" % lab) if lab else ""))
    return "\n".join(lines).rstrip() + "\n"


def _readme(stats, opts, exported_at):
    os_win = os.name == "nt"
    return """# 助跑AI 文本知识库 · 资产包

导出时间：{exported_at}
导出范围：{scope_desc}
内容统计：文本 {entries} 篇 ｜ 分类 {categories} 个 ｜ 整理成果 {organized} 份 ｜ 知识节点 {kn} 个 ｜ 图谱节点 {gn} 个

这是一份**自包含、只读、可分享**的知识资产包：解压后不依赖原程序，可被 Obsidian、Notion、Google 文档、飞书、腾讯文档等直接读取或导入。包内**不含 API 密钥、登录信息与程序配置**，可以放心分享。

## 包内结构

| 目录 / 文件 | 内容 | 适合 |
|---|---|---|
| `文本库/分类名/编号_标题.md` | 每篇文本一个 Markdown，带 YAML 头（标题、分类、标签、来源、时间、字数等） | Obsidian、任意 Markdown 编辑器 |
| `整理数据库/` | AI 穿透、整理、问答的成果（摘要、结构、论点、问题、解答、正文） | 全部文档软件 |
| `合并全文/分类_分类名.md` | 按分类合并的大文件，一次导入即可 | Google 文档、飞书文档、腾讯文档、Notion |
| `索引.csv` | 每篇文本一行的索引表（标题、分类、标签、来源、字数、路径、摘要） | Excel、Notion 数据库、飞书多维表格、腾讯文档表格 |
| `知识架构/知识架构.md` | 主干 / 枝 / 细枝 / 叶 / 花 / 果 层级大纲 + 关联关系 | Obsidian、飞书知识库、Notion 页面 |
| `知识图谱/知识图谱.html` | 浏览器直接打开的单文件交互图谱 | 任何浏览器、分享给他人 |
| `知识图谱/知识图谱.canvas` | Obsidian 原生 JSON Canvas | Obsidian |
| `知识图谱/知识图谱.json` | 图谱原始数据（节点 / 连线） | 二次开发、其他工具 |
| `Word版/` | 文本合集 .docx（勾选时才生成） | Google 文档、飞书、腾讯文档、Word |
| `manifest.json` | 本包的机器可读清单（文件列表、条目路径、统计） | 程序化读取 |

## 各软件怎么用

### Obsidian（最推荐，开箱即用）
1. 解压整个 zip 得到一个文件夹；
2. 打开 Obsidian → 左下角「打开其他仓库」→「打开本地仓库」→ 选择解压出的文件夹（或只选 `文本库` 所在目录）；
3. 左侧文件列表按分类显示所有文本，带标签与属性；`知识图谱/知识图谱.canvas` 双击即可在画布中查看节点与连线；`知识架构/知识架构.md` 是层级大纲。

### Notion
- 导入单篇或合集：Notion 左侧「导入」→「Markdown & CSV」→ 选择 `合并全文/分类_*.md` 或整个解压文件夹里的 `.md` 文件（可多选）；
- 建数据库：导入 `索引.csv`，每行成为一条数据库记录，再按「文本库路径」打开对应正文；
- 也可导入 `Word版/*.docx`。

### 飞书文档 / 飞书知识库
- 云盘「上传」→ 上传 `Word版/*.docx` 或 `合并全文/*.md`，然后在线打开；
- 需要批量建文档时，逐个上传 `合并全文/` 下的分类文件；`索引.csv` 上传到「云文档 / 表格」或导入多维表格。

### 腾讯文档
- 「导入」→ 选择 `Word版/*.docx` 或 `合并全文/*.md` 生成在线文档；
- 导入 `索引.csv` 生成在线表格作为目录。

### Google 文档 / Google 云端硬盘
- 上传 `Word版/*.docx` 到云端硬盘，右键「用 Google 文档打开」（可转换格式）；
- `索引.csv` 上传到「Google 表格」；`合并全文/*.md` 可作为文本导入；
- `知识图谱/知识图谱.html` 可在浏览器直接打开，或上传后分享链接。

### 纯文本 / 其他笔记软件
- `文本库/` 下全是标准 Markdown + YAML 头，任何支持 Markdown 的软件（Logseq、Typora、VS Code、思源、印象笔记等）都能直接读取。

## 关联关系说明
- 每篇文本的 YAML 头里有 `category` 与 `tags`，可按分类、标签建立目录或数据库视图；
- `知识图谱.json` 的 `links` 数组记录分类—条目—知识节点的关联；`知识架构.md` 末尾列出节点间关联关系；
- 整理成果里记录「关联文本 id」，可与 `manifest.json` 里的 `entries[].id` 对应。

## 安全与隐私
- 资产包只包含你的文本内容与整理成果的**副本**，不会改动原数据库；
- 不含 AI 接口密钥、转写配置、备份文件与程序日志；分享前请自行确认内容脱敏。
""".format(
        exported_at=exported_at,
        scope_desc=("全部文本" if opts.get("scope") in (None, "", "all") else
                    ("未分类文本" if opts.get("scope") == "uncategorized" else "选定分类")),
        entries=stats["entries"], categories=stats["categories"],
        organized=stats["organized"], kn=stats["kn_nodes"], gn=stats["graph_nodes"],
    )


def _p(text, size=21, bold=False, before=0, after=80, first_indent=0):
    """生成一个 OOXML 段落（直接格式，不依赖 styles.xml）。"""
    rpr = "<w:rPr>%s<w:sz w:val=\"%d\"/><w:szCs w:val=\"%d\"/></w:rPr>" % (
        "<w:b/>" if bold else "", size, size)
    ppr = "<w:pPr><w:spacing w:before=\"%d\" w:after=\"%d\"/><w:ind w:firstLine=\"%d\"/></w:pPr>" % (before, after, first_indent)
    return ("<w:p>%s<w:r>%s<w:t xml:space=\"preserve\">%s</w:t></w:r></w:p>"
            % (ppr, rpr, _xesc(text or "")))


def _fast_docx(entries, path, title):
    """轻量高速 docx：纯 OOXML 直接写入，889 篇约 1~2 秒，Word / WPS / 腾讯文档 / 飞书 / Google 文档均可打开。"""
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>']
    out.append(_p(title, size=40, bold=True, after=200))
    out.append(_p("共 %d 篇 · 助跑AI 文本知识库资产包" % len(entries), size=18, after=300))
    for e in entries:
        out.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
        out.append(_p(e.get("title") or "未命名", size=32, bold=True, after=100))
        info = "分类：%s ｜ 来源：%s ｜ %s 字 ｜ %s" % (
            e.get("category") or "未分类", e.get("source_type") or "",
            int(e.get("word_count") or 0), (e.get("created_at") or "")[:10])
        out.append(_p(info, size=17, after=160))
        if e.get("summary"):
            out.append(_p("摘要：" + str(e["summary"]).replace("\n", " "), size=19, after=120))
        for raw in (e.get("content") or "").splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("#"):
                out.append(_p(line.lstrip("#").strip(), size=26, bold=True, before=120, after=60))
            elif re.match(r"^[-*]\s+", line):
                out.append(_p("· " + re.sub(r"^[-*]\s+", "", line), size=21, after=40))
            else:
                out.append(_p(line, size=21, after=60, first_indent=420))
    out.append('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" '
               'w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>')
    out.append('</w:body></w:document>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", "".join(out))
    return path


def build(conn, opts=None):
    opts = dict(opts or {})
    exported_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    data = collect(conn, opts)
    entries = data["entries"]
    organized = data["organized"]
    cats = data["cats"]
    cat_map = data["cat_map"]
    scope = data["scope"]

    # 输出根：exe 同级 助跑AI_产出\资产包
    out_base = os.path.join(aikb.out_dir(), "资产包")
    os.makedirs(out_base, exist_ok=True)
    zip_name = "助跑AI资产包_%s.zip" % stamp
    zip_path = os.path.join(out_base, zip_name)
    i = 2
    while os.path.exists(zip_path):
        zip_name = "助跑AI资产包_%s_%d.zip" % (stamp, i)
        zip_path = os.path.join(out_base, zip_name)
        i += 1

    tmp = tempfile.mkdtemp(prefix="zp_pack_")
    stats = {"entries": len(entries), "categories": len({e["category"] for e in entries}),
             "organized": len(organized), "kn_nodes": len(data["kn"].get("nodes") or []),
             "graph_nodes": len((data["graph"] or {}).get("nodes") or [])}
    contents = []
    manifest = {
        "schema": SCHEMA, "app": "助跑AI 文本知识库", "app_version": db.load_config().get("version", ""),
        "exported_at": exported_at, "scope": scope, "options": opts,
        "stats": stats, "entries": [], "files": [],
    }
    entry_paths = {}
    entry_map = {}
    for e in entries:
        rel = os.path.join("文本库", _safe(e["category"], "未分类"), "%d_%s.md" % (e["id"], _safe(e["title"])))
        entry_paths[e["id"]] = rel.replace(os.sep, "/")
        entry_map[e["id"]] = e
        manifest["entries"].append({
            "id": e["id"], "title": e["title"], "category": e["category"],
            "tags": e.get("tags") or [], "path": entry_paths[e["id"]],
            "word_count": int(e.get("word_count") or 0),
            "source_type": e.get("source_type") or "",
            "created_at": e.get("created_at") or "",
        })
    try:
        # 1) 文本库（带 frontmatter）
        if opts.get("include_entries", True):
            for e in entries:
                rel = entry_paths[e["id"]]
                full = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w", encoding="utf-8") as f:
                    f.write(_entry_md(e))
            contents.append({"group": "文本库/", "desc": "分类目录下的 Markdown（Obsidian 原生）", "count": len(entries)})

        # 2) 整理数据库
        if opts.get("include_organized", True) and organized:
            for o in organized:
                rel = os.path.join("整理数据库", "%d_%s_%s.md" % (o["id"], _safe(o.get("kind") or "整理", "整理", 20), _safe(o.get("title") or "整理成果")))
                full = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w", encoding="utf-8") as f:
                    f.write(_org_md(o))
            contents.append({"group": "整理数据库/", "desc": "AI 穿透 / 整理 / 问答成果", "count": len(organized)})

        # 3) 合并全文（按分类）
        if opts.get("include_merged", True) and entries:
            by_cat = {}
            for e in entries:
                by_cat.setdefault(e["category"], []).append(e)
            for cat, items in sorted(by_cat.items()):
                rel = os.path.join("合并全文", "分类_%s.md" % _safe(cat, "未分类"))
                full = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w", encoding="utf-8") as f:
                    f.write("# 分类：%s\n\n共 %d 篇\n\n" % (cat, len(items)))
                    for e in items:
                        f.write("---\n\n## %s\n\n> 来源：%s ｜ %s ｜ %s 字\n\n%s\n\n" % (
                            e.get("title") or "未命名", e.get("source_type") or "",
                            e.get("created_at") or "", e.get("word_count") or 0,
                            e.get("content") or ""))
            contents.append({"group": "合并全文/", "desc": "按分类合并的大文件", "count": len(by_cat)})

        # 4) 索引.csv
        if opts.get("include_csv", True) and entries:
            rel = "索引.csv"
            full = os.path.join(tmp, rel)
            with open(full, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(["标题", "分类", "标签", "来源", "作者", "平台", "字数", "创建时间", "更新时间", "摘要", "文本库路径", "原文链接"])
                for m in manifest["entries"]:
                    e = entry_map.get(m["id"]) or {}
                    w.writerow([e["title"], e["category"], "、".join(e.get("tags") or []),
                                e.get("source_type") or "", e.get("author") or "", e.get("platform") or "",
                                e.get("word_count") or 0, e.get("created_at") or "", e.get("updated_at") or "",
                                (e.get("summary") or "").replace("\n", " "), m["path"], e.get("source_url") or ""])
            contents.append({"group": "索引.csv", "desc": "Excel / Notion / 飞书 / 腾讯文档 索引表", "count": len(entries)})

        # 5) 知识架构
        if opts.get("include_kn", True):
            rel = os.path.join("知识架构", "知识架构.md")
            full = os.path.join(tmp, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(_kn_md(data["kn"]))
            contents.append({"group": "知识架构/", "desc": "主干/枝/细枝/叶/花/果 层级大纲 + 关联", "count": stats["kn_nodes"]})

        # 6) 知识图谱（HTML + Canvas + JSON）
        if opts.get("include_graph", True) and data["graph"]:
            gd = data["graph"]
            gdir = os.path.join(tmp, "知识图谱")
            os.makedirs(gdir, exist_ok=True)
            try:
                graph.write_html(gd, os.path.join(gdir, "知识图谱.html"), title="助跑AI 知识图谱")
            except Exception:
                pass
            try:
                with open(os.path.join(gdir, "知识图谱.canvas"), "w", encoding="utf-8") as f:
                    json.dump(graph.canvas_from(gd), f, ensure_ascii=False, indent=1)
            except Exception:
                pass
            with open(os.path.join(gdir, "知识图谱.json"), "w", encoding="utf-8") as f:
                json.dump(gd, f, ensure_ascii=False, indent=1)
            contents.append({"group": "知识图谱/", "desc": "HTML 交互图谱 + Obsidian canvas + JSON", "count": stats["graph_nodes"]})

        # 7) Word 合集（可选）
        if opts.get("include_docx") and entries:
            try:
                wdir = os.path.join(tmp, "Word版")
                os.makedirs(wdir, exist_ok=True)
                _fast_docx(entries, os.path.join(wdir, "文本库合集.docx"), title="助跑AI 文本库合集（%s）" % exported_at[:10])
                contents.append({"group": "Word版/", "desc": "文本库合集 .docx", "count": len(entries)})
            except Exception as ex:  # noqa: BLE001
                contents.append({"group": "Word版/", "desc": "生成失败：%s" % ex, "count": 0})

        # 8) 说明与清单
        readme = _readme(stats, opts, exported_at)
        with open(os.path.join(tmp, "00_开始使用.md"), "w", encoding="utf-8") as f:
            f.write(readme)
        with open(os.path.join(tmp, "manifest.json"), "w", encoding="utf-8") as f:
            pass  # placeholder, rewritten after file list
        manifest["contents"] = contents

        # 打包 zip（先列出所有文件填充 manifest.files）
        files = []
        for base, _dirs, names in os.walk(tmp):
            for fn in sorted(names):
                if fn == "manifest.json" and os.path.abspath(base) == os.path.abspath(tmp):
                    continue
                p = os.path.join(base, fn)
                rel = os.path.relpath(p, tmp).replace(os.sep, "/")
                files.append((p, rel))
        manifest["files"] = sorted([rel for _p, rel in files] + ["manifest.json"])
        with open(os.path.join(tmp, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)
        files.append((os.path.join(tmp, "manifest.json"), "manifest.json"))
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for p, rel in files:
                if rel.endswith(".docx") or rel.endswith(".zip"):
                    z.write(p, rel, compress_type=zipfile.ZIP_STORED)
                else:
                    z.write(p, rel)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    size = os.path.getsize(zip_path)
    try:
        aikb.record_output(conn, zip_name, "资产包", "zip", zip_path, meta=json.dumps({"stats": stats, "contents": contents}, ensure_ascii=False))
        conn.commit()
    except Exception:
        pass
    return {"ok": True, "name": zip_name, "path": zip_path, "size": size,
            "exported_at": exported_at, "stats": stats, "contents": contents,
            "scope": scope, "word_count": sum(int(e.get("word_count") or 0) for e in entries)}
