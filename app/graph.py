#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识图谱：把「领域 / 知识节点 / 文本库条目 / 来源目录 / 关键词」织成一张可导出的网。

- 后端只做数据与初始坐标，前端做物理动效（弹簧 + 斥力 + 拖拽 + 缩放）。
- 同一份数据可导出成自包含 HTML（文件库\02_知识架构\知识图谱.html），
  也能导出成 JSON Canvas（Obsidian 原生可读）。
"""
import hashlib
import json
import math
import os
import re

import db

KINDS = {
    "trunk": "主干", "branch": "枝", "twig": "细枝", "leaf": "叶",
    "flower": "花", "fruit": "果", "mainroot": "主根", "rootlet": "细根",
}
ROOT_KINDS = {"mainroot", "rootlet"}
RELATIONS = {"explicit": "显性", "implicit": "隐性", "cross": "跨域交叠", "merge": "融合来源"}

STOP = {
    "视频", "课程", "字幕", "笔记", "资料", "合集", "更新", "全套", "上的", "转存",
    "容易", "和谐", "老师", "分的", "节", "版", "篇", "整理", "精编", "汇总",
    "速转存", "容易和谐", "查理更新", "全套课程", "持续更新", "高清", "完整版",
}
BAD_TAIL = ("更新", "转存", "和谐", "全集", "全套", "打包", "下载", "链接")
ASCII_STOP = {"https", "http", "www", "com", "cn", "txt", "md", "json", "html", "zh", "en", "the", "and"}

TYPE_LABEL = {
    "category": "分类", "folder": "来源目录", "entry": "文本条目",
    "kn": "知识节点", "domain": "领域", "keyword": "关键词",
}


def _short_folder(p):
    segs = [s for s in re.split(r"[\\/]+", str(p or "")) if s and not s.endswith(":")]
    if not segs:
        return "未归目录"
    label = " / ".join(segs[-2:])
    return label if len(label) <= 22 else label[-22:]


def _seed(nid):
    h = hashlib.md5(str(nid).encode("utf-8")).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


def build(conn, limit=320, with_entries=True):
    """返回 {nodes, links, stats}。node 带初始 x/y，便于首帧就散得开。"""
    try:
        conn.execute("SELECT 1 FROM kn_nodes LIMIT 1")
    except Exception:
        pass

    nodes, links, index = [], [], {}

    def add(nid, label, ntype, weight=1, **extra):
        if nid in index:
            return index[nid]
        n = {"id": nid, "label": label, "type": ntype, "weight": max(1, int(weight or 1))}
        n.update(extra)
        index[nid] = n
        nodes.append(n)
        return n

    def link(a, b, ltype, weight=1):
        if a in index and b in index and a != b:
            links.append({"source": a, "target": b, "type": ltype, "weight": weight})

    # ---- 分类
    cat_counts = {}
    for r in conn.execute("SELECT category_id, COUNT(*) FROM entries GROUP BY category_id"):
        cat_counts[r[0]] = r[1]
    for r in conn.execute("SELECT id, name FROM categories ORDER BY sort, id"):
        if not cat_counts.get(r["id"]):
            continue  # 空分类不画，避免出现孤立圆点
        add("cat:%d" % r["id"], r["name"], "category", cat_counts[r["id"]], family=r["name"], depth=0)

    # ---- 条目 + 来源目录
    entries = []
    if with_entries:
        sql = ("SELECT e.id, e.title, e.word_count, e.category_id, e.source_type, "
               "COALESCE(fs.folder, '') AS folder FROM entries e "
               "LEFT JOIN file_sources fs ON fs.entry_id = e.id "
               "ORDER BY e.word_count DESC, e.id DESC LIMIT ?")
        entries = [dict(r) for r in conn.execute(sql, (int(limit),)).fetchall()]
        # 知识节点溯源到的条目必须上图，哪怕它不在按体量截取的这批里
        have = {e["id"] for e in entries}
        refs = []
        for r in conn.execute("SELECT source_ref FROM kn_nodes WHERE source_kind='entry'"):
            s = str(r[0] or "")
            if s.isdigit() and int(s) not in have:
                refs.append(int(s))
        if refs:
            marks = ",".join("?" * len(refs))
            q2 = ("SELECT e.id, e.title, e.word_count, e.category_id, e.source_type, "
                  "COALESCE(fs.folder, '') AS folder FROM entries e "
                  "LEFT JOIN file_sources fs ON fs.entry_id = e.id WHERE e.id IN (" + marks + ")")
            entries.extend(dict(r) for r in conn.execute(q2, refs).fetchall())

    folder_counts = {}
    for e in entries:
        if e["folder"]:
            folder_counts[e["folder"]] = folder_counts.get(e["folder"], 0) + 1
    top_folders = [f for f, _n in sorted(folder_counts.items(), key=lambda kv: -kv[1])[:12]]
    folder_ids = {}
    for i, f in enumerate(top_folders):
        fid = "dir:%d" % i
        folder_ids[f] = fid
        add(fid, _short_folder(f), "folder", folder_counts[f], path=f, family="来源目录", depth=0)

    # v1.12：条目继承它所属知识节点的领域色系（上下颜色统一）
    cat_map = {}
    try:
        cat_map = {r["id"]: r["name"] for r in conn.execute("SELECT id,name FROM categories")}
    except Exception:
        pass
    kn_entry_dom = {}
    for r in conn.execute("SELECT domain, source_kind, source_ref FROM kn_nodes WHERE source_kind='entry'"):
        ref = str(r["source_ref"] or "")
        if ref.isdigit():
            kn_entry_dom.setdefault(int(ref), []).append(r["domain"] or "未分领域")
    for e in entries:
        nid = "e:%d" % e["id"]
        doms = kn_entry_dom.get(e["id"]) or []
        fam = (max(set(doms), key=doms.count) if doms else None) or cat_map.get(e["category_id"]) or (e["source_type"] or "文本库")
        add(nid, (e["title"] or "未命名")[:48], "entry", max(1, (e["word_count"] or 0) // 900),
            entry_id=e["id"], words=e["word_count"] or 0, source_type=e["source_type"],
            family=fam, depth=1, category=cat_map.get(e["category_id"], ""))
        if e["folder"] in folder_ids:
            link(nid, folder_ids[e["folder"]], "belongs")
        if e["category_id"]:
            link(nid, "cat:%d" % e["category_id"], "category")

    # ---- 知识节点（领域 / 层级 / 关联）
    kn_rows = [dict(r) for r in conn.execute("SELECT * FROM kn_nodes ORDER BY domain, sort, id").fetchall()]
    kn_ids = {r["id"] for r in kn_rows}
    domains = {}
    for r in kn_rows:
        domains[r["domain"] or "未分领域"] = domains.get(r["domain"] or "未分领域", 0) + 1
    for name, cnt in sorted(domains.items(), key=lambda kv: -kv[1]):
        add("dom:" + name, name, "domain", cnt, family=name, depth=0)
    degree = {}
    for r in conn.execute("SELECT src_id, dst_id FROM kn_links"):
        degree[r[0]] = degree.get(r[0], 0) + 1
        degree[r[1]] = degree.get(r[1], 0) + 1
    parent_of = {r["id"]: r.get("parent_id") for r in kn_rows}
    def _kdepth(kid):
        d, seen = 0, set()
        while parent_of.get(kid) and kid not in seen and d < 12:
            seen.add(kid); kid = parent_of[kid]; d += 1
        return d
    for r in kn_rows:
        nid = "k:%d" % r["id"]
        add(nid, (r["title"] or "未命名")[:48], "kn", 1 + degree.get(r["id"], 0),
            kn_id=r["id"], kind=r["kind"], kind_label=KINDS.get(r["kind"], r["kind"]),
            domain=r["domain"] or "未分领域", family=r["domain"] or "未分领域",
            depth=1 + _kdepth(r["id"]), status=r["status"],
            implicit=r["kind"] in ROOT_KINDS)
        link(nid, "dom:" + (r["domain"] or "未分领域"), "domain")
        if r["parent_id"] in kn_ids:
            link("k:%d" % r["parent_id"], nid, "parent")
        ref = str(r.get("source_ref") or "")
        if ref.isdigit() and ("e:%s" % ref) in index:
            link(nid, "e:%s" % ref, "source")
    for r in conn.execute("SELECT src_id, dst_id, relation, label FROM kn_links ORDER BY id"):
        a, b = "k:%d" % r["src_id"], "k:%d" % r["dst_id"]
        link(a, b, r["relation"] or "explicit")

    # ---- 关键词：把散条目串起来
    df, toks = {}, {}
    for e in entries:
        words = set()
        for w in re.split(r"[\s\W_]+", e["title"] or ""):
            w = w.strip()
            if len(w) < 2 or len(w) > 10 or w in STOP:
                continue
            if re.search(r"\d", w) or w.endswith(BAD_TAIL):
                continue
            if w.isascii() and (len(w) <= 3 or w.lower() in ASCII_STOP):
                continue
            words.add(w)
        toks[e["id"]] = words
        for w in words:
            df[w] = df.get(w, 0) + 1
    cap_hi = max(8, int(len(entries) * 0.34))
    kws = sorted([w for w, n in df.items() if 4 <= n <= cap_hi], key=lambda w: (-df[w], w))[:44]
    for w in kws:
        add("kw:" + w, w, "keyword", df[w], family="关键词", depth=0)
    for e in entries:
        hit = [w for w in kws if w in toks.get(e["id"], ())][:3]
        for w in hit:
            link("e:%d" % e["id"], "kw:" + w, "keyword")

    _layout(nodes, index)
    stats = {}
    for n in nodes:
        stats[n["type"]] = stats.get(n["type"], 0) + 1
    return {
        "nodes": nodes, "links": links,
        "stats": {"nodes": len(nodes), "links": len(links), "by_type": stats,
                  "entries": len(entries), "kn": len(kn_rows), "keywords": len(kws)},
        "type_label": TYPE_LABEL,
        "relation_label": RELATIONS,
    }


def _layout(nodes, index):
    """确定性初值：分类/目录/领域排内环，条目围着自己的锚点，关键词甩到外圈。"""
    anchors = [n for n in nodes if n["type"] in ("category", "folder", "domain")]
    n_anchor = max(1, len(anchors))
    for i, n in enumerate(anchors):
        ang = 2 * math.pi * i / n_anchor
        r = 190 if n["type"] != "domain" else 120
        n["x"], n["y"] = math.cos(ang) * r, math.sin(ang) * r
    for n in nodes:
        if n["type"] != "entry":
            continue
        s = _seed(n["id"])
        ang = 2 * math.pi * s
        rad = 250 + 210 * _seed(n["id"] + "r")
        n["x"], n["y"] = math.cos(ang) * rad, math.sin(ang) * rad
    for n in nodes:
        if n["type"] != "kn":
            continue
        s = _seed(n["id"])
        n["x"] = (s - 0.5) * 320
        n["y"] = (_seed(n["id"] + "y") - 0.5) * 320
    for i, n in enumerate([x for x in nodes if x["type"] == "keyword"]):
        ang = 2 * math.pi * i / max(1, len([x for x in nodes if x["type"] == "keyword"]))
        n["x"], n["y"] = math.cos(ang) * 620, math.sin(ang) * 620


def canvas_from(data):
    """把图谱转成 JSON Canvas，供 Obsidian 画布直接打开。"""
    cols = {}
    out_nodes, out_edges = [], []
    for n in data["nodes"]:
        t = n["type"]
        col = {"category": "#5b8def", "folder": "#8e8e93", "entry": "#2f9e6f",
               "kn": "#5b8def", "domain": "#0071e3", "keyword": "#e0a13a"}.get(t, "#888")
        if n.get("implicit"):
            col = "#c8a06a"
        out_nodes.append({"id": n["id"], "type": "text", "text": n["label"],
                          "x": int(n["x"]), "y": int(n["y"]),
                          "width": 60 + 7 * len(n["label"][:14]), "height": 44, "color": col})
        cols[n["id"]] = col
    for i, l in enumerate(data["links"]):
        out_edges.append({"id": "e%d" % i, "fromNode": l["source"], "toNode": l["target"],
                          "color": cols.get(l["source"], "#888")})
    return {"nodes": out_nodes, "edges": out_edges}


def write_html(data, path, title="知识图谱"):
    html = HTML_TEMPLATE.replace("__TITLE__", title).replace(
        "__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


HTML_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--bg:#f5f5f7;--panel:#fff;--text:#1d1d1f;--muted:#6e6e73;--line:rgba(0,0,0,.08);--accent:#0071e3}
@media (prefers-color-scheme:dark){:root{--bg:#0e0f12;--panel:#16181d;--text:#e8eaf0;--muted:#8b8f9a;--line:#24262d;--accent:#4c9aff}}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--text);
font-family:-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
#hud{position:fixed;left:16px;top:14px;z-index:5;background:color-mix(in srgb,var(--panel) 88%,transparent);
border:1px solid var(--line);border-radius:14px;padding:10px 14px;backdrop-filter:blur(12px);font-size:12px;
box-shadow:0 6px 24px rgba(0,0,0,.08)}
#hud b{font-size:13px;letter-spacing:-.01em}
#hud .m{color:var(--muted);margin-top:3px;font-variant-numeric:tabular-nums}
#tips{position:fixed;right:14px;bottom:12px;z-index:5;font-size:11px;color:var(--muted);
background:color-mix(in srgb,var(--panel) 80%,transparent);border:1px solid var(--line);
border-radius:10px;padding:6px 10px}
canvas{display:block;width:100vw;height:100vh;cursor:grab}
canvas.drag{cursor:grabbing}
</style></head><body>
<div id="hud"><b>__TITLE__</b><div class="m" id="hudm"></div></div>
<div id="tips">滚轮缩放 · 拖拽空白平移 · 拖节点微调 · 悬停高亮关联</div>
<canvas id="cv"></canvas>
<script>
const DATA = __DATA__;
const cv = document.getElementById('cv'), ctx = cv.getContext('2d');
const COLOR = {category:'#5b8def',folder:'#8e8e93',entry:'#2f9e6f',kn:'#5b8def',
  domain:'#0071e3',keyword:'#e0a13a'};
const nodes = DATA.nodes.map(n=>({...n,x:n.x,y:n.y,vx:0,vy:0,
  r:6+Math.min(16,Math.sqrt(n.weight||1)*3.6)}));
const byId = new Map(nodes.map(n=>[n.id,n]));
const links = DATA.links.filter(l=>byId.has(l.source)&&byId.has(l.target));
const adj = new Map();
links.forEach(l=>{(adj.get(l.source)||adj.set(l.source,new Set()).get(l.source)).add(l.target);
(adj.get(l.target)||adj.set(l.target,new Set()).get(l.target)).add(l.source);});
let W=0,H=0,DPR=Math.min(2,window.devicePixelRatio||1);
function resize(){W=innerWidth;H=innerHeight;cv.width=W*DPR;cv.height=H*DPR;
  ctx.setTransform(DPR,0,0,DPR,0,0);}
resize();addEventListener('resize',resize);
let view={x:0,y:0,k:1}, hover=null, drag=null, panning=null, t=0;
function toWorld(px,py){return {x:(px-view.x)/view.k, y:(py-view.y)/view.k};}
cv.addEventListener('wheel',e=>{e.preventDefault();
  const p=toWorld(e.clientX,e.clientY), f=Math.exp(-e.deltaY*0.0016);
  view.k=Math.max(.12,Math.min(4,view.k*f));
  view.x=e.clientX-p.x*view.k; view.y=e.clientY-p.y*view.k;},{passive:false});
cv.addEventListener('mousedown',e=>{
  const p=toWorld(e.clientX,e.clientY); const n=pick(p.x,p.y);
  if(n){drag={n,dx:n.x-p.x,dy:n.y-p.y}; n.fixed=true;} else {panning={x:e.clientX-view.x,y:e.clientY-view.y}; cv.classList.add('drag');}
});
addEventListener('mousemove',e=>{
  if(drag){const p=toWorld(e.clientX,e.clientY); drag.n.x=p.x+drag.dx; drag.n.y=p.y+drag.dy; drag.n.vx=drag.n.vy=0; return;}
  if(panning){view.x=e.clientX-panning.x; view.y=e.clientY-panning.y; return;}
  const p=toWorld(e.clientX,e.clientY); const n=pick(p.x,p.y);
  hover=n; cv.style.cursor=n?'pointer':'grab';
});
addEventListener('mouseup',()=>{if(drag){drag.n.fixed=false;} drag=null;panning=null;cv.classList.remove('drag');});
function pick(wx,wy){
  let best=null,bd=1e9;
  for(const n of nodes){const dx=n.x-wx,dy=n.y-wy,d=dx*dx+dy*dy,
    rr=(n.r+8)**2; if(d<rr&&d<bd){bd=d;best=n;}}
  return best;
}
function step(){
  t++;
  const n=nodes.length;
  for(const a of nodes){
    let fx=0,fy=0;
    if(!a.fixed){
      fx-=a.x*0.0016; fy-=a.y*0.0016;
    }
    a.fx=fx; a.fy=fy;
  }
  // 斥力（网格近似）
  const cell=90, grid=new Map();
  for(const a of nodes){const k=((a.x/cell)|0)+','+((a.y/cell)|0);
    (grid.get(k)||grid.set(k,[]).get(k)).push(a);}
  for(const a of nodes){
    const gx=(a.x/cell)|0, gy=(a.y/cell)|0;
    for(let ix=-1;ix<=1;ix++)for(let iy=-1;iy<=1;iy++){
      const arr=grid.get((gx+ix)+','+(gy+iy)); if(!arr)continue;
      for(const b of arr){ if(a===b)continue;
        let dx=a.x-b.x,dy=a.y-b.y,d2=dx*dx+dy*dy;
        if(d2<1e-4){dx=(Math.random()-.5);dy=(Math.random()-.5);d2=dx*dx+dy*dy;}
        if(d2>22000)continue;
        const f=(900*(a.r+b.r)/60)/d2, dd=Math.sqrt(d2);
        a.fx+=dx/dd*f; a.fy+=dy/dd*f;
      }
    }
  }
  // 弹簧
  for(const l of links){
    const a=byId.get(l.source), b=byId.get(l.target);
    if(!a||!b)continue;
    let dx=b.x-a.x, dy=b.y-a.y, d=Math.hypot(dx,dy)||1;
    const rest=52+ (a.r+b.r)*1.5 + (l.type==='keyword'?34:0);
    const f=(d-rest)*0.008*(l.weight||1);
    dx/=d;dy/=d;
    a.fx+=dx*f;a.fy+=dy*f;b.fx-=dx*f;b.fy-=dy*f;
  }
  for(const a of nodes){
    if(a.fixed)continue;
    a.vx=(a.vx+a.fx)*0.86; a.vy=(a.vy+a.fy)*0.86;
    a.vx=Math.max(-28,Math.min(28,a.vx)); a.vy=Math.max(-28,Math.min(28,a.vy));
    a.x+=a.vx; a.y+=a.vy;
  }
}
function draw(){
  ctx.clearRect(0,0,W,H);
  const bg=getComputedStyle(document.documentElement).getPropertyValue('--bg').trim();
  ctx.fillStyle=bg; ctx.fillRect(0,0,W,H);
  ctx.save(); ctx.translate(view.x,view.y); ctx.scale(view.k,view.k);
  const dim=getComputedStyle(document.documentElement).getPropertyValue('--line').trim();
  const nb=hover?adj.get(hover.id):null;
  // 边
  for(const l of links){
    const a=byId.get(l.source), b=byId.get(l.target);
    const hot=hover&&(l.source===hover.id||l.target===hover.id);
    ctx.strokeStyle=hot?COLOR[a.type]||'#5b8def':dim;
    ctx.globalAlpha=hover?(hot?0.95:0.12):0.55;
    ctx.lineWidth=(hot?1.8:1)/Math.max(.6,view.k);
    ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();
    if(hot){ // 流动的光点：串联的动态感
      for(let i=0;i<2;i++){
        const p=((t*0.006+i*0.5)%1);
        const px=a.x+(b.x-a.x)*p, py=a.y+(b.y-a.y)*p;
        ctx.globalAlpha=.9;ctx.fillStyle=COLOR[a.type]||'#5b8def';
        ctx.beginPath();ctx.arc(px,py,2.6/Math.max(.7,view.k),0,7);ctx.fill();
      }
    }
  }
  ctx.globalAlpha=1;
  // 节点
  for(const n of nodes){
    const col=n.implicit?'#c8a06a':(COLOR[n.type]||'#888');
    const isHover=hover&&hover.id===n.id;
    const near=!hover||isHover||(nb&&nb.has(n.id));
    ctx.globalAlpha=near?1:0.22;
    if(isHover){
      ctx.beginPath();ctx.arc(n.x,n.y,n.r+9,0,7);
      ctx.fillStyle=col;ctx.globalAlpha=.16;ctx.fill();ctx.globalAlpha=1;
    }
    ctx.beginPath();ctx.arc(n.x,n.y,n.r,0,7);
    ctx.fillStyle=col;
    if(n.type==='keyword'||n.type==='entry'||n.type==='kn'){
      ctx.fill();
    } else {ctx.fill();}
    ctx.lineWidth=1.5/Math.max(.7,view.k);
    ctx.strokeStyle='rgba(255,255,255,.75)';ctx.stroke();
    const showLabel=isHover||near&&(n.r>9||view.k>1.15||n.type!=='entry');
    if(showLabel){
      ctx.font=(isHover?'600 ':'')+(11/Math.max(.75,Math.min(1.6,view.k)))+'px -apple-system,"PingFang SC",sans-serif';
      ctx.fillStyle=getComputedStyle(document.documentElement).getPropertyValue('--text').trim();
      ctx.globalAlpha=near?0.92:0.3;
      const label=n.label.length>16?n.label.slice(0,16)+'…':n.label;
      ctx.fillText(label,n.x+n.r+5,n.y+4);
      ctx.globalAlpha=near?1:0.22;
    }
  }
  ctx.restore();
}
const hudm=document.getElementById('hudm');
hudm.textContent=DATA.stats.nodes+' 个节点 · '+DATA.stats.links+' 条串联 · '+
  '分类'+((DATA.stats.by_type.category)||0)+' / 目录'+((DATA.stats.by_type.folder)||0)+
  ' / 条目'+((DATA.stats.by_type.entry)||0)+' / 知识节点'+((DATA.stats.by_type.kn)||0);
function loop(){step();draw();requestAnimationFrame(loop);}
loop();
</script></body></html>
"""
