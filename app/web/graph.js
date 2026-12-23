/* 文本数据库 · 知识图谱（力导向 + 动效） */
const GP_COLOR = {
  category: '#0071e3', folder: '#8e8e93', entry: '#2f9e6f', kn: '#5b8def',
  domain: '#0071e3', keyword: '#e0a13a',
};
const GP_LABEL = { category: '分类', folder: '来源目录', entry: '文本条目', kn: '知识节点', domain: '领域', keyword: '关键词' };
const GP_ORDER = ['category', 'folder', 'entry', 'kn', 'domain', 'keyword'];
/* v1.12 色系统一：同领域同色系，分支按层级深浅变化（知识架构与知识图谱共用） */
const GP_FAMILY_PALETTE = [
  { h: 212, s: 72 }, { h: 268, s: 58 }, { h: 158, s: 52 }, { h: 28, s: 78 },
  { h: 340, s: 62 }, { h: 188, s: 62 }, { h: 48, s: 80 }, { h: 120, s: 45 },
  { h: 300, s: 52 }, { h: 0, s: 62 }, { h: 236, s: 55 }, { h: 80, s: 55 },
];
function gpFamilyBase(family) {
  const s = String(family || '未分领域');
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return GP_FAMILY_PALETTE[h % GP_FAMILY_PALETTE.length];
}
function gpDomainColor(family, depth) {
  const fam = String(family || '未分领域');
  if (fam === '关键词') return '#b6b6c0';
  if (fam === '来源目录') return '#8e8e93';
  const p = gpFamilyBase(fam);
  const lv = Math.max(0, Math.min(4, (depth || 1) - 1));
  const l = 44 + lv * 8;
  const sa = Math.max(34, p.s - lv * 9);
  return 'hsl(' + p.h + ',' + sa + '%,' + l + '%)';
}
function gpState() {
  if (!state.graph) state.graph = { scope: 'all', limit: 320, search: '' };
  return state.graph;
}
function gpBaseName(p) {
  const parts = String(p || '').split(String.fromCharCode(92)).join('/').split('/');
  return parts[parts.length - 1] || p;
}
async function renderGraph(c) {
  const g = gpState();
  c.innerHTML = '<div class="empty"><span class="spin"></span> 正在编织知识图谱…</div>';
  let data;
  try {
    data = await api('/kn/graph?limit=' + g.limit + (g.scope === 'kn' ? '&entries=0' : ''));
  } catch (e) { c.innerHTML = '<div class="empty">图谱加载失败：' + esc(e.message) + '</div>'; return; }
  if (!data.nodes.length) {
    c.innerHTML = ''
      + '<div class="card" style="padding:34px 26px;text-align:center">'
      + '  <div style="font-size:34px;line-height:1">◌</div>'
      + '  <div style="font-size:15px;font-weight:650;margin-top:10px">这张网还空着</div>'
      + '  <div class="hint" style="max-width:520px;margin:8px auto 0;line-height:1.9">'
      + '    图谱把「分类 → 来源目录 → 条目 → 关键词 → 知识节点」自动串起来。<br>'
      + '    先在「知识架构」里新建节点、或从文本库导入条目，回来这里就会自动长成一张网。'
      + '  </div>'
      + '  <div style="margin-top:16px;display:flex;gap:8px;justify-content:center;flex-wrap:wrap">'
      + '    <button class="btn btn-primary btn-sm" id="gpGoKn">去知识架构建节点</button>'
      + '    <button class="btn btn-sm" id="gpGoLib">去文本库看看</button>'
      + '  </div>'
      + '</div>';
    const a = $('#gpGoKn'), b = $('#gpGoLib');
    if (a) a.onclick = () => setView('knowledge');
    if (b) b.onclick = () => setView('library');
    return;
  }
  const scopeAll = g.scope === 'all';
  c.innerHTML = ''
    + '<div class="gp">'
    + '  <div class="gp-bar">'
    + '    <div class="seg" id="gpScope">'
    + '      <button data-scope="all" class="' + (scopeAll ? 'active' : '') + '">全库网络</button>'
    + '      <button data-scope="kn" class="' + (scopeAll ? '' : 'active') + '">仅知识架构</button>'
    + '    </div>'
    + '    <input class="gp-search" id="gpSearch" placeholder="搜索节点，回车定位" value="' + esc(g.search) + '">'
    + '    <span class="gp-count" id="gpCount"></span>'
    + '    <span style="flex:1"></span>'
    + '    <button class="btn btn-sm" id="gpRelayout">重新布局</button>'
    + '    <button class="btn btn-sm" id="gpExport"><svg><use href="#i-download"/></svg> 导出图谱</button>'
    + '    <button class="btn btn-sm" id="gpOpen"><svg><use href="#i-folder"/></svg> 打开图谱文件夹</button>'
    + '  </div>'
    + '  <div class="gp-body">'
    + '    <aside class="gp-side">'
    + '      <div class="gps-head"><span>图谱索引</span><button class="btn btn-sm btn-ghost" id="gpSideClear" hidden>取消选择</button></div>'
    + '      <input class="gps-filter" id="gpFilter" placeholder="筛选条目…">'
    + '      <div class="gp-side-list" id="gpSideList"></div>'
    + '    </aside>'
    + '    <div class="gp-stage">'
    + '      <canvas id="gpCanvas"></canvas>'
    + '      <div class="gp-legend" id="gpLegend"></div>'
    + '      <div class="gp-hint">左侧索引点选 · 滚轮缩放 · 拖空白平移 · 拖节点微调 · 单击看详情</div>'
    + '      <div class="gp-drawer" id="gpDrawer" hidden></div>'
    + '    </div>'
    + '  </div>'
    + '</div>';

  const canvas = $('#gpCanvas');
  const stage = canvas.parentElement;
  const ctx = canvas.getContext('2d');
  const DPR = Math.min(2, window.devicePixelRatio || 1);
  const nodes = data.nodes.map(n => ({ ...n, x: n.x || 0, y: n.y || 0, vx: 0, vy: 0, r: 8 + Math.min(22, Math.sqrt(n.weight || 1) * 4.2) }));
  const byId = new Map(nodes.map(n => [n.id, n]));
  const links = data.links.filter(l => byId.has(l.source) && byId.has(l.target));
  const adj = new Map();
  const bump = (a, b) => { if (!adj.has(a)) adj.set(a, new Set()); adj.get(a).add(b); };
  links.forEach(l => { bump(l.source, l.target); bump(l.target, l.source); });

  let W = 0, H = 0, hover = null, sel = null, drag = null, pan = null, ticks = 0;
  const view = { x: 0, y: 0, k: 1, inited: false };
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  function resize() {
    const rect = stage.getBoundingClientRect();
    W = Math.max(320, rect.width); H = Math.max(340, rect.height);
    canvas.width = Math.round(W * DPR); canvas.height = Math.round(H * DPR);
    canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    if (!view.inited) { view.x = W / 2; view.y = H / 2; view.k = clamp(W / 1500, 0.45, 1); view.inited = true; }
  }
  resize();
  if (window.ResizeObserver) new ResizeObserver(resize).observe(stage);
  else window.addEventListener('resize', resize);

  const toWorld = (px, py) => ({ x: (px - view.x) / view.k, y: (py - view.y) / view.k });

  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    const r = canvas.getBoundingClientRect();
    const p = toWorld(e.clientX - r.left, e.clientY - r.top);
    view.k = clamp(view.k * Math.exp(-e.deltaY * 0.0016), 0.12, 4);
    view.x = e.clientX - r.left - p.x * view.k;
    view.y = e.clientY - r.top - p.y * view.k;
  }, { passive: false });

  canvas.addEventListener('mousedown', e => {
    const r = canvas.getBoundingClientRect();
    const p = toWorld(e.clientX - r.left, e.clientY - r.top);
    const n = pick(p.x, p.y);
    if (n) { drag = { n: n, dx: n.x - p.x, dy: n.y - p.y }; n.fixed = true; select(n); }
    else { pan = { x: e.clientX - view.x, y: e.clientY - view.y }; canvas.classList.add('dragging'); }
  });
  canvas.addEventListener('mousemove', e => {
    const r = canvas.getBoundingClientRect();
    if (drag) { const p = toWorld(e.clientX - r.left, e.clientY - r.top); drag.n.x = p.x + drag.dx; drag.n.y = p.y + drag.dy; drag.n.vx = 0; drag.n.vy = 0; return; }
    if (pan) { view.x = e.clientX - pan.x; view.y = e.clientY - pan.y; return; }
    const p = toWorld(e.clientX - r.left, e.clientY - r.top);
    hover = pick(p.x, p.y);
    canvas.style.cursor = hover ? 'pointer' : 'grab';
  });
  const endDrag = () => { if (drag) { drag.n.fixed = false; drag = null; } pan = null; canvas.classList.remove('dragging'); };
  canvas.addEventListener('mouseup', endDrag);
  canvas.addEventListener('mouseleave', () => { endDrag(); hover = null; });

  function pick(wx, wy) {
    let best = null, bd = 1e9;
    for (let i = 0; i < nodes.length; i++) {
      const n = nodes[i], dx = n.x - wx, dy = n.y - wy, d = dx * dx + dy * dy;
      const rr = (n.r + 8) * (n.r + 8);
      if (d < rr && d < bd) { bd = d; best = n; }
    }
    return best;
  }

  function step() {
    ticks++;
    const cell = 100, grid = new Map();
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      a.fx = a.fixed ? 0 : -a.x * 0.0015;
      a.fy = a.fixed ? 0 : -a.y * 0.0015;
      const key = ((a.x / cell) | 0) + ',' + ((a.y / cell) | 0);
      if (!grid.has(key)) grid.set(key, []);
      grid.get(key).push(a);
    }
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i], gx = (a.x / cell) | 0, gy = (a.y / cell) | 0;
      for (let ix = -1; ix <= 1; ix++) {
        for (let iy = -1; iy <= 1; iy++) {
          const arr = grid.get((gx + ix) + ',' + (gy + iy));
          if (!arr) continue;
          for (let j = 0; j < arr.length; j++) {
            const b = arr[j];
            if (a === b) continue;
            let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
            if (d2 < 4) { dx = (Math.random() - 0.5) * 2; dy = (Math.random() - 0.5) * 2; d2 = dx * dx + dy * dy; }
            if (d2 > 26000) continue;
            const dd = Math.sqrt(d2), f = (620 * (a.r + b.r) / 70) / d2;
            a.fx += (dx / dd) * f; a.fy += (dy / dd) * f;
          }
        }
      }
    }
    for (let i = 0; i < links.length; i++) {
      const l = links[i], a = byId.get(l.source), b = byId.get(l.target);
      if (!a || !b) continue;
      let dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1;
      const rest = 46 + (a.r + b.r) * 1.4 + (l.type === 'keyword' ? 40 : l.type === 'belongs' ? 10 : 0);
      const f = (d - rest) * (l.type === 'keyword' ? 0.006 : 0.01) * (l.weight || 1);
      dx /= d; dy /= d;
      a.fx += dx * f; a.fy += dy * f; b.fx -= dx * f; b.fy -= dy * f;
    }
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      if (a.fixed) continue;
      a.vx = (a.vx + a.fx + (Math.random() - 0.5) * 0.05) * 0.87;
      a.vy = (a.vy + a.fy + (Math.random() - 0.5) * 0.05) * 0.87;
      a.vx = clamp(a.vx, -26, 26); a.vy = clamp(a.vy, -26, 26);
      a.x += a.vx; a.y += a.vy;
    }
  }

  function cssVar(name, fb) {
    const v = getComputedStyle(document.body).getPropertyValue(name).trim();
    return v || fb;
  }
  function nodeColor(n) { return gpDomainColor(n.family || n.domain || '', n.depth || 1); }

  function draw() {
    const bg = cssVar('--bg', '#f5f5f7');
    const text = cssVar('--text', '#1d1d1f');
    const line = cssVar('--border', 'rgba(0,0,0,.10)');
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    ctx.save();
    ctx.translate(view.x, view.y); ctx.scale(view.k, view.k);
    const focus = hover || sel;
    const nb = focus ? adj.get(focus.id) : null;
    for (let i = 0; i < links.length; i++) {
      const l = links[i], a = byId.get(l.source), b = byId.get(l.target);
      const hot = focus && (l.source === focus.id || l.target === focus.id);
      ctx.strokeStyle = hot ? (GP_COLOR[a.type] || '#5b8def') : line;
      ctx.globalAlpha = focus ? (hot ? 0.9 : 0.10) : 0.5;
      ctx.lineWidth = (hot ? 1.9 : 1) / Math.max(0.55, view.k);
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      if (hot) {
        for (let k = 0; k < 2; k++) {
          const p = ((ticks * 0.006 + k * 0.5) % 1);
          const px = a.x + (b.x - a.x) * p, py = a.y + (b.y - a.y) * p;
          ctx.globalAlpha = 0.95; ctx.fillStyle = GP_COLOR[a.type] || '#5b8def';
          ctx.beginPath(); ctx.arc(px, py, 2.6 / Math.max(0.6, view.k), 0, 7); ctx.fill();
        }
      }
    }
    ctx.globalAlpha = 1;
    const scale = 1 / Math.max(0.75, Math.min(1.5, view.k));
    for (let i = 0; i < nodes.length; i++) {
      const n = nodes[i], col = nodeColor(n);
      const isFocus = focus && focus.id === n.id;
      const near = !focus || isFocus || (nb && nb.has(n.id));
      ctx.globalAlpha = near ? 1 : 0.20;
      if (isFocus) {
        ctx.beginPath(); ctx.arc(n.x, n.y, n.r + 12, 0, 7);
        ctx.globalAlpha = 0.20; ctx.fillStyle = col; ctx.fill(); ctx.globalAlpha = 1;
        ctx.beginPath(); ctx.arc(n.x, n.y, n.r + 5, 0, 7);
        ctx.lineWidth = 2.2 / Math.max(0.6, view.k); ctx.strokeStyle = col; ctx.stroke();
      }
      ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, 7);
      ctx.fillStyle = col; ctx.fill();
      ctx.lineWidth = 1.4 / Math.max(0.6, view.k);
      ctx.strokeStyle = 'rgba(255,255,255,.8)'; ctx.stroke();
      const showLabel = isFocus || (near && (view.k > 1.2 || n.r > 15 || n.type !== 'entry'));
      if (showLabel) {
        ctx.font = (isFocus ? '600 ' : '') + (12 * scale) + 'px -apple-system,"PingFang SC","Microsoft YaHei",sans-serif';
        ctx.fillStyle = text; ctx.globalAlpha = near ? 0.94 : 0.28;
        const label = n.label.length > 18 ? n.label.slice(0, 18) + '…' : n.label;
        ctx.fillText(label, n.x + n.r + 5, n.y + 4);
      }
    }
    ctx.globalAlpha = 1;
    ctx.restore();
  }

  function loop() {
    if (!document.body.contains(canvas)) return;
    step(); draw();
    requestAnimationFrame(loop);
  }
  loop();

  const counts = data.stats.by_type || {};
  $('#gpCount').textContent = data.stats.nodes + ' 节点 · ' + data.stats.links + ' 条串联';
  (function () {
    const famCount = {};
    nodes.forEach(n => { const f = n.family || n.domain || '未分领域'; famCount[f] = (famCount[f] || 0) + 1; });
    const tops = Object.keys(famCount).sort((a, b) => famCount[b] - famCount[a]).slice(0, 10);
    $('#gpLegend').innerHTML = tops.map(f =>
      '<span><i style="background:' + gpDomainColor(f, 1) + '"></i>' + esc(f) + ' <b>' + famCount[f] + '</b></span>'
    ).join('');
  })();

  function paintSide() {
    const box = $('#gpSideList');
    if (!box) return;
    const q = ($('#gpFilter') && $('#gpFilter').value || '').trim().toLowerCase();
    let html = '';
    GP_ORDER.forEach(t => {
      let arr = nodes.filter(n => n.type === t);
      if (q) arr = arr.filter(n => String(n.label).toLowerCase().indexOf(q) >= 0 || String(n.domain || '').toLowerCase().indexOf(q) >= 0);
      if (!arr.length) return;
      arr.sort((a, b) => (b.weight || 1) - (a.weight || 1));
      html += '<div class="gps-group"><div class="gps-h">' + GP_LABEL[t] + ' <b>' + arr.length + '</b></div>';
      arr.slice(0, 220).forEach(n => {
        html += '<div class="gps-item' + (sel && sel.id === n.id ? ' on' : '') + '" data-node="' + esc(n.id) + '">'
          + '<i style="background:' + nodeColor(n) + '"></i><span title="' + esc(n.label) + '">' + esc(n.label) + '</span>'
          + (n.domain ? '<em>' + esc(n.domain) + '</em>' : '') + '</div>';
      });
      html += '</div>';
    });
    box.innerHTML = html || '<div class="gpd-empty">没有匹配的节点</div>';
    $$('#gpSideList .gps-item').forEach(el => el.onclick = () => {
      const t = byId.get(el.dataset.node);
      if (!t) return;
      select(t);
      centerOn(t);
    });
    const clr = $('#gpSideClear');
    if (clr) clr.hidden = !sel;
  }
  function centerOn(t) {
    view.x = W / 2 - t.x * view.k; view.y = H / 2 - t.y * view.k;
  }

  function select(n) {
    sel = n;
    paintSide();
    const drawer = $('#gpDrawer');
    if (!n) { drawer.hidden = true; return; }
    const rel = Array.from(adj.get(n.id) || []).map(id => byId.get(id)).filter(Boolean);
    const shown = rel.slice(0, 40);
    const meta = [GP_LABEL[n.type] || n.type];
    if (n.kind_label) meta.push(n.kind_label);
    if (n.words) meta.push(words(n.words) + ' 字');
    if (n.domain) meta.push(n.domain);
    drawer.hidden = false;
    drawer.innerHTML = ''
      + '<div class="gpd-head"><span class="gpd-dot" style="background:' + nodeColor(n) + '"></span>'
      + '<div style="flex:1;min-width:0"><div class="gpd-t">' + esc(n.label) + '</div>'
      + '<div class="gpd-m">' + esc(meta.join(' · ')) + '</div></div>'
      + '<button class="icon-btn" id="gpdClose"><svg><use href="#i-x"/></svg></button></div>'
      + '<div class="gpd-acts">'
      + (n.entry_id ? '<button class="btn btn-sm btn-primary" data-goto="entry">在文本库打开</button>' : '')
      + (n.kn_id ? '<button class="btn btn-sm btn-primary" data-goto="kn">在知识架构打开</button>' : '')
      + (n.path ? '<button class="btn btn-sm" data-goto="folder">打开该来源目录</button>' : '')
      + '</div>'
      + '<div class="gpd-sec">串联 ' + rel.length + ' 个' + (rel.length > shown.length ? '（前 40）' : '') + '</div>'
      + '<div class="gpd-list">'
      + (shown.map(r => '<div class="gpd-item" data-node="' + esc(r.id) + '"><i style="background:' + nodeColor(r) + '"></i>'
        + '<span>' + esc(r.label) + '</span><em>' + (GP_LABEL[r.type] || r.type) + '</em></div>').join('')
        || '<div class="gpd-empty">还没有串联。去知识架构里加关联，或写同主题的条目自动被关键词串起来。</div>')
      + '</div>';
    drawer.querySelector('#gpdClose').onclick = () => { sel = null; drawer.hidden = true; paintSide(); };
    drawer.querySelectorAll('[data-goto]').forEach(b => b.onclick = () => {
      const t = b.dataset.goto;
      if (t === 'entry') { state.currentEntryId = n.entry_id; state.libCat = 'all'; setView('library'); }
      else if (t === 'kn') setView('knowledge');
      else if (t === 'folder' && n.path) api('/lib/open', { method: 'POST', body: { rel: '' } }).catch(() => { });
    });
    drawer.querySelectorAll('[data-node]').forEach(el => el.onclick = () => {
      const t = byId.get(el.dataset.node);
      if (!t) return;
      select(t);
      centerOn(t);
      paintSide();
    });
  }
  $('#gpFilter').oninput = () => paintSide();
  $('#gpSideClear').onclick = () => { select(null); };
  paintSide();

  $$('#gpScope button').forEach(b => b.onclick = () => { g.scope = b.dataset.scope; renderGraph(c); });
  $('#gpRelayout').onclick = () => {
    nodes.forEach(n => { n.vx = 0; n.vy = 0; n.x = (Math.random() - 0.5) * 900; n.y = (Math.random() - 0.5) * 700; });
    view.x = W / 2; view.y = H / 2; view.k = clamp(W / 1600, 0.5, 1);
    paintSide();
  };
  $('#gpSearch').onkeydown = e => {
    if (e.key !== 'Enter') return;
    g.search = e.target.value;
    const q = e.target.value.trim().toLowerCase();
    if (!q) return;
    const hit = nodes.find(n => String(n.label).toLowerCase().indexOf(q) >= 0);
    if (!hit) { toast('没找到「' + e.target.value + '」'); return; }
    select(hit);
    centerOn(hit);
  };
  $('#gpExport').onclick = async () => {
    try {
      const r = await api('/graph/export', { method: 'POST', body: {} });
      toast('已导出交互版图谱：' + gpBaseName(r.html));
      setView('outputs');
    } catch (e) { toast('导出失败：' + e.message, 'err'); }
  };
  $('#gpOpen').onclick = async () => {
    try { await api('/lib/open', { method: 'POST', body: { rel: '02_知识架构' } }); toast('已打开图谱文件夹'); }
    catch (e) { toast(e.message, 'err'); }
  };
}
