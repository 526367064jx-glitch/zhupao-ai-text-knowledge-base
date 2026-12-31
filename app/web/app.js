/* 文本数据库 · 前端逻辑 */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

const state = {
  view: 'dashboard',
  categories: { tree: [], flat: [] },
  entries: [],
  search: '',
  libCat: 'all',
  currentEntryId: null,
  currentEntry: null,
  jobs: [],
  jobTimer: null,
  entriesLoaded: false,
  selection: new Set(),        // 批量勾选
  tabs: [],                    // 多文件打开的标签
  activeTab: null,
  files: { root: '', list: [], dirsCache: null },
  reader: { id: null, size: 16, theme: 'night' },
  spkQuery: '',
  masSlug: null, mas: {}, masTimer: null,
  libMulti: false,             // 文本库多选模式（默认关闭）
  libWatch: [],                // 已添加的观察文件夹
  libFolder: null,             // 当前选中的文件夹 id
  libFolderSel: new Set(),     // 文件夹树中勾选的文件路径
  transcribeKind: 'audio',     // audio | video
  convertTab: 'audio',         // convert 页签：audio | video | image | web
  transcribeFile: null,        // 转写待上传的本地文件
  skills: [], skillsMax: 8,    // 自由模板
  ocrText: '', ocrName: '',    // 图片转文本
};
try { state.libMulti = localStorage.getItem('zp_lib_multi') === '1'; } catch (e) { }

const VIEW_META = {
  dashboard: ['总览', '知识库概览与快捷入口'],
  library: ['文本库', '条目 + 产出，一站管完'],
  organize: ['整理数据库', 'AI 穿透整理的结果：分类 · 标注 · 问题与解答 · 结构图 · 会话记录'],
  agent: ['新会话', '告诉 AI 想要什么知识，直接调用本地知识库生成逻辑图 / 架构图 / 文档'],
  files: ['文件工作台', '单文件工作台 · 阅读 / 整理 / 风暴'],
  reader: ['沉浸阅读', '彩色排版 · 长文舒适读'],
  speakers: ['人物库', '谁说的话 · 观点来源追溯'],
  pipeline: ['内容流水线', '单文件 / 多文件 / 领域成稿'],
  convert: ['转换文本库', '音频 / 视频 / 图片 / 网页视频 → 文本'],
  transcribe: ['转写工坊', '音频 / 视频 / 网页视频 → 文本'],
  ocr: ['图片转文本', '截图 / 照片 / 扫描件 → 提取文字 → 入库整理'],
  combine: ['组合工坊', '（已并入 内容流水线 → 多文件）'],
  storm: ['思维风暴', '（已并入 思维整理风暴）'],
  refine: ['思想整理', '（已并入 思维整理风暴）'],
  studio: ['思维整理风暴', '风暴 + 思想整理 · 单篇或多篇'],
  domains: ['领域管理', '按内容划分领域 · 归入知识架构'],
  structure: ['结构图', '组织架构图 · 思维导图'],
  knowledge: ['知识架构', '组织架构树 · 思维逻辑图 · 批注溯源 · 融合'],
  knowtree: ['知识树', '领域 → 主题 → 知识点 · 点开看具体内容与知识脉络'],
  orbit: ['知识轮盘', '转动圆盘 · 领域 → 主题 → 知识点 · 点开看内容与脉络'],
  dedup: ['查重去重', '就在本页扫描、对比、处理重复知识点 · 放入文件时自动强制查重'],
  ingest: ['网址采集', '帖子 / 网页 / 视频链接 → 入库并自动挂上知识树'],
  caps: ['能力中心', 'MarkItDown / QMD / Defuddle / Knap / 画布 / 数据视图 · 点开就能调用'],
  graph: ['知识图谱', '串联成网 · 动态关联 · 可导出'],
  outputs: ['产出与文件库', '产出归档 · 导出导入 · 整库备份'],
  settings: ['设置', 'AI 模型与引擎配置'],
};

/* ---------------- 基础 ---------------- */
async function api(path, opts = {}) {
  const o = { headers: { 'Content-Type': 'application/json' }, ...opts };
  if (o.body && typeof o.body !== 'string') o.body = JSON.stringify(o.body);
  const res = await fetch('/api' + path, o);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || ('请求失败 ' + res.status));
  return data;
}
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
function fmtDate(s) { return (s || '').replace('T', ' ').slice(0, 16); }
function words(n) { return n >= 10000 ? (n / 10000).toFixed(1) + '万' : (n || 0); }
function toast(msg, type = '') {
  const w = $('#toastWrap'); const d = document.createElement('div');
  d.className = 'toast ' + type; d.innerHTML = `<span class="td"></span><span>${esc(msg)}</span>`;
  w.appendChild(d); setTimeout(() => { d.style.opacity = '0'; d.style.transform = 'translateX(20px)'; d.style.transition = '.3s'; setTimeout(() => d.remove(), 300); }, 3200);
}
function inlineMd(s) {
  let e = esc(s);
  e = e.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  e = e.replace(/`(.+?)`/g, '<code>$1</code>');
  e = e.replace(/(^|\s)(#[^\s#]+)/g, '$1<span class="h-hashtag">$2</span>');
  return e;
}
function md(t) {
  if (!t) return '';
  const lines = String(t).replace(/\r/g, '').split('\n');
  let html = '', list = null;
  const close = () => { if (list) { html += `</${list}>`; list = null; } };
  for (const raw of lines) {
    const line = raw.replace(/\s+$/, '');
    if (!line.trim()) { close(); continue; }
    let m;
    if ((m = line.match(/^(#{1,6})\s+(.*)$/))) { close(); const lv = Math.min(m[1].length + 1, 6); html += `<h${lv}>${inlineMd(m[2])}</h${lv}>`; continue; }
    if ((m = line.match(/^\s*[-*]\s+(.*)$/))) { if (list !== 'ul') { close(); html += '<ul>'; list = 'ul'; } html += `<li>${inlineMd(m[1])}</li>`; continue; }
    if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) { if (list !== 'ol') { close(); html += '<ol>'; list = 'ol'; } html += `<li>${inlineMd(m[1])}</li>`; continue; }
    if ((m = line.match(/^>\s?(.*)$/))) { close(); html += `<blockquote>${inlineMd(m[1])}</blockquote>`; continue; }
    close(); html += `<p>${inlineMd(line)}</p>`;
  }
  close(); return html;
}
function openDialog(title, bodyHtml, buttons = []) {
  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = `<div class="modal"><div class="modal-head"><h3>${esc(title)}</h3>
    <button class="icon-btn" data-close><svg><use href="#i-x"/></svg></button></div>
    <div class="modal-body">${bodyHtml}</div><div class="modal-foot"></div></div>`;
  document.body.appendChild(mask);
  const close = () => mask.remove();
  mask.querySelector('[data-close]').onclick = close;
  mask.addEventListener('click', e => { if (e.target === mask) close(); });
  const foot = mask.querySelector('.modal-foot');
  const sp = document.createElement('div'); sp.className = 'spacer'; foot.appendChild(sp);
  buttons.forEach(b => {
    const el = document.createElement('button');
    el.className = 'btn ' + (b.cls || ''); el.textContent = b.text;
    el.onclick = () => (b.onClick ? b.onClick(mask, close) : close());
    foot.appendChild(el);
  });
  return { mask, close, body: mask.querySelector('.modal-body') };
}
function copyText(t) {
  navigator.clipboard.writeText(t).then(() => toast('已复制到剪贴板')).catch(() => toast('复制失败', 'err'));
}

/* ---------------- 树渲染 ---------------- */
function treeHtml(node, kind) {
  const children = node.children || [];
  let label, cls = 'node', extra = '';
  if (kind === 'org') {
    if (node.type === 'root') { cls += ' root'; }
    else if (node.type === 'category') { cls += ' cat'; }
    else { cls += ' entry'; }
    if (node.type === 'entry') {
      extra = `<span class="date">${esc((node.created_at || '').slice(0, 10))}</span>`;
    } else if (node.count != null) {
      extra = `<span class="nbadge">${node.count} 篇</span>`;
    }
    label = (node.type === 'category' ? '<span class="sw"></span>' : '') + `<span class="nt">${esc(node.name)}</span>` + extra;
  } else {
    label = `<span class="nt">${esc(node.name)}</span>`;
  }
  const hasKids = children.length > 0;
  const toggle = hasKids ? `<span class="toggle">▾</span>` : `<span class="toggle" style="visibility:hidden">•</span>`;
  const dataAttr = node.type === 'entry'
    ? ` data-entry-id="${node.id}"`
    : (node.type === 'category' && node.id ? ` data-cat-id="${node.id}"` : '');
  let html = `<li><div class="${cls}"${dataAttr}>${toggle}${label}</div>`;
  if (hasKids) html += `<ul>${children.map(c => treeHtml(c, kind)).join('')}</ul>`;
  html += `</li>`;
  return html;
}
function renderTree(root, kind) {
  return `<div class="tree"><ul>${treeHtml(root, kind)}</ul></div>`;
}
function bindTree(container, kind) {
  container.querySelectorAll('.toggle').forEach(t => {
    t.onclick = (e) => {
      e.stopPropagation();
      const li = t.closest('li'); li.classList.toggle('collapsed');
      t.textContent = li.classList.contains('collapsed') ? '▸' : '▾';
    };
  });
  if (kind === 'org') {
    container.querySelectorAll('.node.entry').forEach(n => {
      n.onclick = () => { openReader(+n.dataset.entryId, 'structure'); };
    });
  }
}

/* ---------------- 路由 ---------------- */
function syncNavActive() {
  $$('#nav .nav-item').forEach(a => {
    let on = a.dataset.view === state.view;
    if (on && a.dataset.kind) {
      const cur = state.view === 'transcribe' ? (state.transcribeKind || 'audio') : '';
      on = a.dataset.kind === cur;
    }
    a.classList.toggle('active', on);
  });
}
function setView(v) {
  state.view = v;
  const meta = VIEW_META[v] || ['', ''];
  $('#viewTitle').textContent = meta[0];
  $('#viewSub').textContent = meta[1];
  syncNavActive();
  if (v !== 'transcribe' && v !== 'convert') stopJobPoll();
  location.hash = '#/' + v;
  render();
}
function render() {
  const c = $('#content');
  if (state.view === 'dashboard') return renderDashboardV13(c);
  if (state.view === 'library') return renderLibraryTabs(c);
  if (state.view === 'organize') return renderOrganize(c);
  if (state.view === 'agent') return renderAgent(c);
  if (state.view === 'files') return renderFilesWork(c);
  if (state.view === 'studio') return renderStudio(c);
  if (state.view === 'domains') return renderDomains(c);
  if (state.view === 'reader') return renderReader(c);
  if (state.view === 'speakers') return renderSpeakers(c);
  if (state.view === 'pipeline') return renderPipelineHub(c);
  if (state.view === 'convert') return renderConvert(c);
  if (state.view === 'transcribe') return renderTranscribe(c);
  if (state.view === 'ocr') return renderOcr(c);
  if (state.view === 'combine') return renderCombine(c);
  if (state.view === 'storm') return renderStorm(c);
  if (state.view === 'refine') return renderRefine(c);
  if (state.view === 'structure') return renderStructure(c);
  if (state.view === 'knowledge') return renderKnowledge(c);
  if (state.view === 'knowtree') return renderKnowTree(c);
  if (state.view === 'orbit') return renderOrbit(c);
  if (state.view === 'dedup') return renderDedupView(c);
  if (state.view === 'ingest') return renderIngest(c);
  if (state.view === 'caps') return renderCapCenter(c);
  if (state.view === 'graph') return renderGraph(c);
  if (state.view === 'outputs') return renderOutputs(c);
  if (state.view === 'settings') return renderSettings(c);
}

/* ---------------- 能力中心 ---------------- */
function capState() {
  if (!state.caps) state.caps = { list: [], groups: [], readiness: {}, sel: '', q: '', result: null };
  return state.caps;
}
function capFind(name) {
  const s = capState();
  for (let i = 0; i < s.list.length; i++) if (s.list[i].name === name) return s.list[i];
  return null;
}
function capPill(ok, text) {
  return '<span class="cp-pill ' + (ok ? 'ok' : 'bad') + '">' + esc(text) + '</span>';
}
async function renderCapCenter(c) {
  c.innerHTML = '<div class="empty"><span class="spin"></span> 加载能力清单…</div>';
  let d;
  try { d = await api('/cap/list'); }
  catch (e) { c.innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; return; }
  const s = capState();
  s.list = d.caps || []; s.groups = d.groups || []; s.readiness = d.readiness || {};
  if (!s.sel && s.list.length) s.sel = s.list[0].name;
  c.innerHTML = '<div class="cp-wrap">'
    + '<aside class="cp-side">'
    + '<input id="cpQ" class="cp-q" placeholder="搜能力：检索 / 画布 / 笔记 / 模板…">'
    + '<div class="cp-ready" id="cpReady"></div>'
    + '<div id="cpList" class="cp-list"></div>'
    + '</aside>'
    + '<section class="cp-main" id="cpMain"></section>'
    + '</div>';
  const q = $('#cpQ', c);
  if (q) q.oninput = () => { s.q = (q.value || '').trim().toLowerCase(); capPaintList(); };
  capPaintReady(); capPaintList(); capPaintMain();
}
function capPaintReady() {
  const box = $('#cpReady'); if (!box) return;
  const r = capState().readiness || {};
  const items = [['markitdown', 'MarkItDown'], ['qmd', 'QMD'], ['defuddle', 'Defuddle'],
                 ['knap', 'Knap'], ['obsidian_cli', 'Obsidian CLI']];
  box.innerHTML = items.map(x => capPill(!!(r[x[0]] || {}).ready, x[1])).join('')
    + '<button class="btn btn-sm btn-ghost" id="cpSelf">自检</button>';
  const b = $('#cpSelf');
  if (b) b.onclick = async () => {
    b.disabled = true; b.textContent = '自检中…';
    try {
      const z = await api('/cap/selftest');
      const line = (z.checks || []).map(x => x.cap + ':' + (x.ok ? '通过' : '失败')).join(' ');
      toast((z.ok ? '全部就绪 · ' : '有问题 · ') + line);
    } catch (e) { toast(e.message, 'warn'); }
    b.disabled = false; b.textContent = '自检';
  };
}
function capPaintList() {
  const box = $('#cpList'); if (!box) return;
  const s = capState();
  const q = s.q || '';
  const byGroup = {};
  (s.list || []).forEach(cp => {
    if (q && (cp.name + ' ' + cp.label + ' ' + cp.description).toLowerCase().indexOf(q) < 0) return;
    (byGroup[cp.group] = byGroup[cp.group] || []).push(cp);
  });
  const labels = {};
  (s.groups || []).forEach(g => { labels[g.key] = g.label; });
  let html = '';
  (s.groups || []).forEach(g => {
    const arr = byGroup[g.key]; if (!arr || !arr.length) return;
    html += '<div class="cp-group">' + esc(labels[g.key] || g.key) + '</div>';
    arr.forEach(cp => {
      html += '<div class="cp-item' + (cp.name === s.sel ? ' sel' : '') + '" data-cap="' + esc(cp.name) + '">'
        + '<span class="cp-item-n">' + esc(cp.label) + '</span>'
        + '<span class="cp-item-k">' + esc(cp.name) + '</span></div>';
    });
  });
  box.innerHTML = html || '<div class="cp-empty">没有匹配的能力</div>';
  $$('#cpList .cp-item').forEach(el => {
    el.onclick = () => {
      s.sel = el.dataset.cap; s.result = null;
      capPaintList(); capPaintMain();
      const m = $('#cpMain'); if (m) m.scrollTop = 0;
    };
  });
}
function capField(p) {
  const id = 'cpf_' + p.key;
  const req = p.required ? '<b class="cp-req">必填</b>' : '';
  const help = p.help ? '<div class="cp-help">' + esc(p.help) + '</div>' : '';
  const dv = (p.default === undefined || p.default === null) ? '' : p.default;
  let ctl = '';
  if (p.options && p.options.length) {
    ctl = '<select id="' + id + '">' + p.options.map(o => {
      const sv = String(o);
      return '<option value="' + esc(sv) + '"' + (sv === String(dv) ? ' selected' : '') + '>'
        + esc(sv === '' ? '（空）' : sv) + '</option>';
    }).join('') + '</select>';
  } else if (p.type === 'bool') {
    const on = (dv === true || dv === 'true');
    ctl = '<label class="cp-check"><input type="checkbox" id="' + id + '"' + (on ? ' checked' : '') + '> 开启</label>';
  } else if (p.type === 'text') {
    ctl = '<textarea id="' + id + '" rows="5" placeholder="' + esc(p.help || '') + '">'
      + esc(dv === '' ? '' : String(dv)) + '</textarea>';
  } else if (p.type === 'array') {
    const v = Array.isArray(dv) ? dv.join('\n') : (dv || '');
    ctl = '<textarea id="' + id + '" rows="3" placeholder="一行一条，也可以直接贴 JSON 数组">' + esc(v) + '</textarea>';
  } else if (p.type === 'object') {
    ctl = '<textarea id="' + id + '" rows="6" placeholder="{ }">{}</textarea>';
  } else if (p.type === 'int' || p.type === 'number') {
    ctl = '<input type="number" id="' + id + '" value="' + esc(String(dv)) + '">';
  } else {
    ctl = '<input type="text" id="' + id + '" value="' + esc(dv === '' ? '' : String(dv)) + '">';
  }
  return '<label class="cp-field"><span class="cp-lb">' + esc(p.label) + req + '</span>'
    + ctl + help + '</label>';
}
function capPaintMain() {
  const box = $('#cpMain'); if (!box) return;
  const s = capState();
  const cp = capFind(s.sel);
  if (!cp) { box.innerHTML = '<div class="empty">左面选一个能力。</div>'; return; }
  const fields = (cp.params || []).map(p => capField(p)).join('');
  box.innerHTML = '<div class="cp-head"><h2>' + esc(cp.label) + '</h2>'
    + '<code class="cp-name">' + esc(cp.name) + '</code></div>'
    + '<div class="cp-desc">' + esc(cp.description) + '</div>'
    + (cp.returns ? '<div class="cp-ret">返回 ' + esc(cp.returns) + '</div>' : '')
    + '<div class="cp-form" id="cpForm">' + (fields || '<div class="hint">这个能力不需要参数，直接执行。</div>') + '</div>'
    + '<div class="cp-actions"><button class="btn btn-primary" id="cpRun">执行</button>'
    + '<span class="hint" id="cpStat"></span></div>'
    + '<div class="cp-res" id="cpRes">' + capResultHtml(s.result, cp) + '</div>';
  const rb = $('#cpRun');
  if (rb) rb.onclick = () => capRun(cp);
  bindCpHits();
}
function capArgs(cp) {
  const args = {};
  (cp.params || []).forEach(p => {
    const el = document.getElementById('cpf_' + p.key);
    if (!el) return;
    if (p.type === 'bool') { args[p.key] = !!el.checked; return; }
    const raw = el.value;
    if (p.type === 'array') {
      const t = (raw || '').trim();
      if (!t) return;
      if (t.charAt(0) === '[') { try { args[p.key] = JSON.parse(t); return; } catch (e) { } }
      args[p.key] = t.split('\n').map(x => x.trim()).filter(Boolean);
      return;
    }
    if (p.type === 'object') {
      const t = (raw || '').trim();
      if (!t || t === '{}') return;
      try { args[p.key] = JSON.parse(t); } catch (e) { toast(p.label + ' 不是合法 JSON', 'warn'); }
      return;
    }
    if (raw === '' || raw === null) return;
    args[p.key] = raw;
  });
  return args;
}
async function capRun(cp) {
  const s = capState();
  const args = capArgs(cp);
  const st = $('#cpStat'); const rb = $('#cpRun');
  if (rb) { rb.disabled = true; rb.textContent = '执行中…'; }
  if (st) st.innerHTML = '<span class="spin"></span> 正在调用 ' + esc(cp.name) + '…';
  const t0 = Date.now();
  try {
    const data = await api('/cap/run', { method: 'POST', body: { cap: cp.name, args } });
    s.result = { cap: cp.name, data, ms: Date.now() - t0 };
    if (st) st.textContent = '完成 · ' + ((Date.now() - t0) / 1000).toFixed(1) + ' 秒';
  } catch (e) {
    s.result = { cap: cp.name, error: e.message, ms: Date.now() - t0 };
    if (st) st.textContent = '失败';
  }
  if (rb) { rb.disabled = false; rb.textContent = '执行'; }
  const res = $('#cpRes'); if (res) res.innerHTML = capResultHtml(s.result, cp);
  bindCpHits();
}
function capHitsHtml(rows) {
  if (!rows.length) return '<div class="hint">没有命中。</div>';
  return '<div class="cp-hits">' + rows.map(h => {
    const ref = h.ref || {};
    const attr = (ref.kind === 'entry' && ref.id) ? ' data-eid="' + ref.id + '"' : '';
    const score = (h.score === null || h.score === undefined) ? '' : Number(h.score).toFixed(2);
    return '<div class="cp-hit"' + attr + '>'
      + '<div class="cp-hit-h"><b>' + esc(h.title || ref.title || '') + '</b><span>' + esc(score) + '</span></div>'
      + '<div class="cp-hit-s">' + esc(h.snippet || '') + '</div></div>';
  }).join('') + '</div>';
}
function capResultHtml(r, cp) {
  if (!r) return '<div class="empty">执行结果会显示在这里。</div>';
  if (r.error) return '<div class="cp-err">' + esc(r.error) + '</div>';
  const d = r.data || {};
  let out = '<div class="cp-res-h">' + esc(r.cap) + ' · ' + ((r.ms || 0) / 1000).toFixed(1) + ' 秒'
    + (d.ok === false ? ' · <b class="cp-fail">失败</b>' : '') + '</div>';
  if (d.ok === false && d.error) out += '<div class="cp-err">' + esc(d.error) + '</div>';
  if (typeof d.markdown === 'string' && d.markdown) out += '<div class="cp-md">' + md(d.markdown) + '</div>';
  else if (typeof d.text === 'string' && d.text) out += '<pre class="cp-pre">' + esc(d.text.slice(0, 8000)) + '</pre>';
  else if (typeof d.content === 'string' && d.content) out += '<pre class="cp-pre">' + esc(d.content.slice(0, 8000)) + '</pre>';
  if (Array.isArray(d.results)) out += capHitsHtml(d.results);
  if (Array.isArray(d.entries) && d.entries.length) {
    out += '<div class="cp-files">' + d.entries.map(x => '<span class="cp-file">'
      + esc(x.name) + (x.dir ? ' /' : '') + '</span>').join('') + '</div>';
  }
  out += '<details class="cp-json"><summary>原始返回 JSON</summary><pre class="cp-pre">'
    + esc(JSON.stringify(d, null, 1).slice(0, 20000)) + '</pre></details>';
  return out;
}
function bindCpHits() {
  $$('#cpRes .cp-hit[data-eid]').forEach(el => {
    el.onclick = () => openReader(+el.dataset.eid, 'caps');
  });
}

/* ---------------- 网址采集 ---------------- */
async function renderIngest(c) {
  c.innerHTML = `
    <div class="card">
      <div class="panel-title"><svg><use href="#i-link"/></svg>网址采集 · 帖子 / 网页 / 视频</div>
      <div class="hint">X 帖子：自动取作者、正文、引用贴与互动数据，图片和视频封面下载到本地；普通网页：MarkItDown 转 Markdown，保留标题层级 / 列表 / 表格；视频页：登记标题、简介、封面。一次可粘多条，每行一条。</div>
      <textarea id="ingText" rows="7" placeholder="https://x.com/xxx/status/123&#10;https://example.com/article"></textarea>
      <div class="ing-opts">
        <label><input type="checkbox" id="ingImg" checked> 下载图片</label>
        <label><input type="checkbox" id="ingVid"> 下载视频（慢）</label>
        <label><input type="checkbox" id="ingKt" checked> 入库后自动穿透整理并挂上知识树</label>
        <label><input type="checkbox" id="ingPer"> 每条单独成文</label>
      </div>
      <div class="ing-actions">
        <button class="btn btn-primary" id="ingGo">开始采集</button>
        <span class="hint" id="ingStat"></span>
      </div>
      <div class="hint" style="margin-top:6px">网页正文抓取受登录态限制，需要登录才看得到的页面请先把内容复制成文本，用「文本库 → 新建 / 粘贴」入库。</div>
    </div>
    <div class="card" id="ingResult"><div class="empty">粘贴网址后点「开始采集」。</div></div>`;
  const stat = $('#ingStat', c), box = $('#ingResult', c), go = $('#ingGo', c);
  go.onclick = async () => {
    const text = ($('#ingText', c).value || '').trim();
    if (!text) return toast('先粘贴至少一条网址', 'warn');
    go.disabled = true;
    stat.innerHTML = '<span class="spin"></span> 采集中，网页多时慢一些…';
    box.innerHTML = '<div class="empty"><span class="spin"></span> 正在抓取并入库…</div>';
    try {
      const r = await api('/ingest/url', { method: 'POST', body: {
        text,
        images: $('#ingImg', c).checked,
        video: $('#ingVid', c).checked,
        auto_kt: $('#ingKt', c).checked,
        per_url: $('#ingPer', c).checked,
      } });
      stat.textContent = `完成 ${r.count || 0} / ${r.urls || 0} 条`;
      const rows = r.results || [];
      if (!rows.length) { box.innerHTML = '<div class="empty">没有拿到内容。可能被站点拦截或需要登录。</div>'; return; }
      box.innerHTML = `<div class="panel-title">采集结果 · ${rows.length}</div>` + rows.map(x => `
        <div class="ing-row${x.error ? ' bad' : ''}">
          <div class="ing-row-h"><span class="ing-title">${esc(x.title || '(无标题)')}</span>
            <span class="ing-meta">${esc(x.kind || '')} · ${x.chars || 0} 字 · ${esc(x.engine || '')}${x.images ? ' · ' + x.images + ' 图' : ''}${x.duplicate ? ' · 已存在' : ''}</span></div>
          ${x.error ? `<div class="ing-err">${esc(x.error)}</div>` : ''}
          <div class="ing-row-b">
            ${x.entry_id ? `<button class="btn btn-sm" data-read="${x.entry_id}">阅读</button>` : ''}
            <span class="ing-url">${esc(x.url || '')}</span>
          </div>
        </div>`).join('');
      box.querySelectorAll('[data-read]').forEach(b => b.onclick = () => openReader(+b.dataset.read, 'ingest'));
      if (r.publish && (r.publish.running || r.publish.started)) {
        const ph = document.createElement('div');
        ph.className = 'hint';
        ph.style.marginTop = '8px';
        ph.textContent = '✓ 已在后台把新内容同步进 Obsidian 镜像并刷新 QMD 索引，稍后 agent 的混合检索即可搜到。';
        box.appendChild(ph);
      }
    } catch (e) {
      stat.textContent = '';
      box.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
    } finally { go.disabled = false; }
  };
}

/* ---------------- 总览 ---------------- */
async function renderDashboard(c) {
  c.innerHTML = `<div class="empty"><span class="spin"></span> 加载中…</div>`;
  const [st, recent] = await Promise.all([api('/stats'), api('/entries?limit=8')]);
  c.innerHTML = `
    <div class="grid-stats">
      <div class="stat"><div class="k">收录条目</div><div class="v">${st.entries}<span class="u">篇</span></div></div>
      <div class="stat"><div class="k">累计字数</div><div class="v">${words(st.words)}<span class="u">字</span></div></div>
      <div class="stat"><div class="k">分类</div><div class="v">${st.categories}<span class="u">个</span></div></div>
      <div class="stat"><div class="k">组合/派生</div><div class="v">${st.combos}<span class="u">次</span></div></div>
    </div>
    <div class="quick">
      <div class="qa" data-go="library"><div class="ico"><svg><use href="#i-book"/></svg></div><div><div class="t">粘贴入库</div><div class="d">收录大牛思想、我的灵感</div></div></div>
      <div class="qa" data-go="transcribe"><div class="ico"><svg><use href="#i-video"/></svg></div><div><div class="t">视频转文本</div><div class="d">MP3 / 360p 转写</div></div></div>
      <div class="qa" data-go="combine"><div class="ico"><svg><use href="#i-merge"/></svg></div><div><div class="t">多篇组合</div><div class="d">2~4 篇整合润色</div></div></div>
      <div class="qa" data-go="storm"><div class="ico"><svg><use href="#i-bolt"/></svg></div><div><div class="t">思维风暴</div><div class="d">拓展更多角度</div></div></div>
    </div>
    <div class="card">
      <div class="section-title">最近收录 <span class="count">最新 ${recent.entries.length} 篇</span></div>
      <div id="recentList"></div>
    </div>`;
  $$('.qa[data-go]').forEach(q => q.onclick = () => setView(q.dataset.go === 'transcribe' ? 'convert' : q.dataset.go));
  const rl = $('#recentList');
  if (!recent.entries.length) { rl.innerHTML = `<div class="empty">还没有内容，点右上角「新建文本」或粘贴一大段文字开始。</div>`; return; }
  rl.innerHTML = recent.entries.map(e => `
    <div class="entry-item" data-id="${e.id}" style="border-radius:9px">
      <div class="et">${esc(e.title)}</div>
      <div class="em"><span class="badge-src ${e.source_type}">${srcLabel(e.source_type)}</span>
        <span>${fmtDate(e.created_at)}</span><span>${words(e.word_count)} 字</span>
        ${(e.tags || []).slice(0, 3).map(t => `<span class="tag">${esc(t)}</span>`).join('')}</div>
      <div class="es">${esc(e.summary || e.content.slice(0, 120))}</div>
    </div>`).join('');
  rl.querySelectorAll('.entry-item').forEach(it => it.onclick = () => { state.currentEntryId = +it.dataset.id; state.libCat = 'all'; setView('library'); });
}
function srcLabel(t) {
  return ({ paste: '粘贴', video: '转写', combine: '组合', brainstorm: '风暴', platform: '脚本', url: '链接' })[t] || t || '粘贴';
}

/* ---------------- 文本库 ---------------- */
async function renderLibrary(c) {
  if (!state.categories.flat.length) await loadCategories();
  if (!state.libWatch) state.libWatch = [];
  if (!state.libFolderSel) state.libFolderSel = new Set();
  c.innerHTML = `<div class="lib lib4">
    <aside class="lib-col lib-watch" id="libWatch"></aside>
    <aside class="lib-col lib-cats" id="libCats"></aside>
    <div class="lib-col lib-list">
      <div class="list-toolbar">
        <div class="lib-search-wrap">
          <svg class="lib-search-ico"><use href="#i-search"/></svg>
          <input id="libSearch" class="lib-search" placeholder="搜索标题、正文或标签（输入即过滤）" value="${esc(state.search)}">
          <button class="lib-search-clear" id="libSearchClear" title="清空搜索" ${state.search ? '' : 'style="display:none"'}>✕</button>
        </div>
        <button class="btn btn-sm ${state.libMulti ? 'btn-primary' : ''}" id="libPageSet" title="页面设置：多选模式等"><svg><use href="#i-gear"/></svg>页面设置</button>
        <button class="btn btn-sm btn-primary lib-scan-btn" id="libScanAI" title="AI 全量扫描：逐个读取所有文件内容并自动归类"><svg><use href="#i-sparkle"/></svg>AI 全量扫描</button>
        <button class="btn btn-sm" id="libManageCat" title="分类管理：新建 / 改名 / 调整层级 / 删除"><svg><use href="#i-folder"/></svg>分类管理</button>
      </div>
      <div class="lib-search-tip" id="libSearchTip">在 <b>标题、正文、标签</b> 中搜索 · 点击文档在右侧<strong>预览正文</strong>，再点预览进入全文阅读${state.libMulti ? ' · <b>多选模式已开启</b>' : ''}</div>
      ${state.libCat === 'none' ? `<div class="lib-tidy"><span><b>待整理 · 未分类</b>：文件夹导入的内容都在这里</span><button class="btn btn-sm btn-primary" id="libTidy"><svg><use href="#i-sparkle"/></svg>整理未分类（AI 归类）</button></div>` : ''}
      <div class="lib-selbar" id="libSelbar" ${state.libMulti ? '' : 'style="display:none"'}></div>
      <div class="lib-col" id="libEntries" style="flex:1"></div>
    </div>
    <div class="lib-col detail" id="libDetail"></div>
  </div>`;
  renderCats();
  await loadWatchFolders();
  renderWatchPanel();
  const _si = $('#libSearch'); if (_si) _si.addEventListener('input', debounce(e => {
    state.search = e.target.value;
    const sc = $('#libSearchClear'); if (sc) sc.style.display = state.search ? '' : 'none';
    loadEntries();
  }, 300));
  const _sc = $('#libSearchClear'); if (_sc) _sc.onclick = () => {
    state.search = ''; const si = $('#libSearch'); if (si) { si.value = ''; si.focus(); } _sc.style.display = 'none'; loadEntries();
  };
  const _ps = $('#libPageSet'); if (_ps) _ps.onclick = () => openLibPageSettings();
  const _ls = $('#libScanAI'); if (_ls) _ls.onclick = () => openScanAIDialog();
  const _lm = $('#libManageCat'); if (_lm) _lm.onclick = () => openCategoryManager();
  const _lt = $('#libTidy'); if (_lt) _lt.onclick = () => openScanAIDialog();
  await loadEntries();
  renderDetail();
}

/* ---------- 左侧文件夹观察列 ---------- */
async function loadWatchFolders() {
  try {
    const d = await api('/folders');
    state.libWatch = d.folders || [];
  } catch (e) { state.libWatch = []; }
  if (!state.libWatch.some(f => f.id === state.libFolder)) {
    state.libFolder = state.libWatch.length ? state.libWatch[0].id : null;
  }
}

function watchTreeFiles(node) {
  let out = ((node && node.files) || []).map(f => f.path);
  ((node && node.dirs) || []).forEach(d => { out = out.concat(watchTreeFiles(d)); });
  return out;
}
function wtFileHtml(f) {
  const ext = (f.ext || '').replace('.', '').slice(0, 4).toUpperCase() || '·';
  const sel = state.libFolderSel.has(f.path);
  return `<div class="wt-file${f.imported ? ' imported' : ''}${f.changed ? ' changed' : ''}">
    <input type="checkbox" class="wt-cb" data-p="${esc(f.path)}" ${sel ? 'checked' : ''}>
    <span class="wt-ico">${esc(ext)}</span>
    <span class="wt-name${f.imported ? ' link' : ''}" data-p="${esc(f.path)}" ${f.entry_id ? `data-entry="${f.entry_id}"` : ''} title="${esc(f.path)}">${esc(f.name)}</span>
    ${f.imported ? `<span class="chip mini">已入库${f.entry_id ? ' #' + f.entry_id : ''}</span>` : (f.changed ? '<span class="chip mini">已更新</span>' : '')}
  </div>`;
}
function wtNodeHtml(node, top) {
  const files = (node.files || []).map(wtFileHtml).join('');
  const dirs = (node.dirs || []).map(d => `<details class="wt-dir" open>
      <summary><svg><use href="#i-folder"/></svg><b>${esc(d.name)}</b><span class="badge">${d.count || 0}</span>
      <span class="wt-all" title="全选此文件夹下的全部文件"><input type="checkbox" class="wt-dir-cb"> 全选</span></summary>
      ${wtNodeHtml(d, false)}
    </details>`).join('');
  if (top) {
    return `<div class="wt-tree">${files}${dirs || (files ? '' : '<div class="hint">没有符合文本识别条件的文件</div>')}</div>`;
  }
  return `<div class="wt-inner">${files}${dirs}</div>`;
}
function watchTreeHtml(f) {
  const t = f.tree || {};
  return `<div class="wt-toolbar"><span class="hint" title="${esc(f.path)}">${esc(f.path)}</span></div>
    <div class="wt-meta"><span class="chip">共 <b>${f.count || 0}</b> 个文件</span><span class="chip">待导入 <b>${f.new || 0}</b></span>
      <button class="btn btn-xs" id="wtScan" title="重新扫描这个文件夹（递归子文件夹）">重新扫描</button></div>
    ${wtNodeHtml(t, true)}
    <div class="wt-actions">
      <button class="btn btn-sm btn-primary" id="wtImport" ${state.libFolderSel.size ? '' : 'disabled'}>导入所选（${state.libFolderSel.size}）到未分类</button>
      <button class="btn btn-sm" id="wtImportAll">全部导入未分类</button>
    </div>
    <div class="hint" style="padding:4px 2px">导入后进入分类「未分类」并标记「待整理」，再点「整理未分类（AI 归类）」交给 AI 归类。</div>`;
}
function updateWatchActions() {
  const b = $('#wtImport'); if (b) b.textContent = `导入所选（${state.libFolderSel.size}）到未分类`;
  const dis = !state.libFolderSel.size; if (b) b.disabled = dis;
}
function renderWatchPanel() {
  const box = $('#libWatch'); if (!box) return;
  const wf = state.libWatch || [];
  const cur = wf.find(f => f.id === state.libFolder) || null;
  box.innerHTML = `<div class="cat-head"><span>文件夹</span><div class="cat-head-acts">
      <button class="icon-mini" id="wfAdd" title="添加文件夹并扫描">+</button>
      <button class="icon-mini" id="wfScanAll" title="重新扫描全部文件夹">扫描</button></div></div>
    <div class="watch-list">${wf.length ? wf.map(f => `<div class="watch-item ${state.libFolder === f.id ? 'active' : ''}" data-wf="${f.id}">
      <svg><use href="#i-folder"/></svg><span class="cn" title="${esc(f.path)}">${esc(f.name || f.path)}</span>
      <span class="badge">${f.count || 0}</span>
      <button class="icon-mini wf-del" data-del="${f.id}" title="移除文件夹（不删除文件与已入库内容）">×</button></div>`).join('')
      : `<div class="hint" style="padding:8px 6px;line-height:1.7">还没有添加文件夹。<br>点「+」添加一个文件夹，自动扫描它的全部子文件夹与可识别文件（TXT / Word / PDF / 图片 / 字幕 / 表格 / 代码等）。</div>`}</div>
    <div class="watch-tree" id="watchTree">${cur ? watchTreeHtml(cur) : ''}</div>`;
  const add = $('#wfAdd', box); if (add) add.onclick = () => openAddWatchDialog();
  const sc = $('#wfScanAll', box); if (sc) sc.onclick = () => scanAllWatch();
  box.querySelectorAll('.watch-item').forEach(it => {
    it.onclick = (ev) => {
      if (ev.target.closest('.wf-del')) return;
      state.libFolder = +it.dataset.wf; state.libFolderSel = new Set(); renderWatchPanel();
    };
  });
  box.querySelectorAll('.wf-del').forEach(b => b.onclick = async (ev) => {
    ev.stopPropagation();
    try { await api('/folders/' + b.dataset.del, { method: 'DELETE' }); await loadWatchFolders(); state.libFolderSel = new Set(); renderWatchPanel(); toast('已移除文件夹'); }
    catch (e) { toast(e.message, 'err'); }
  });
  if (!cur) return;
  const rs = $('#wtScan', box); if (rs) rs.onclick = () => scanOneWatch(cur.id);
  const bi = $('#wtImport', box); if (bi) bi.onclick = () => importWatchFiles(cur.id, [...state.libFolderSel]);
  const ba = $('#wtImportAll', box); if (ba) ba.onclick = () => importWatchFiles(cur.id, watchTreeFiles(cur.tree), true);
  box.onchange = null;
  box.onclick = null;
  const treeEl = $('#watchTree', box);
  if (treeEl) {
    treeEl.onchange = (ev) => {
      const cb = ev.target;
      if (cb.classList && cb.classList.contains('wt-cb')) {
        if (cb.checked) state.libFolderSel.add(cb.dataset.p); else state.libFolderSel.delete(cb.dataset.p);
        updateWatchActions();
      } else if (cb.classList && cb.classList.contains('wt-dir-cb')) {
        const scope = cb.closest('details'); if (!scope) return;
        scope.querySelectorAll('.wt-cb').forEach(x => {
          x.checked = cb.checked;
          if (cb.checked) state.libFolderSel.add(x.dataset.p); else state.libFolderSel.delete(x.dataset.p);
        });
        updateWatchActions();
      }
    };
    treeEl.addEventListener('click', (ev) => {
      const nm = ev.target.closest('.wt-name'); if (!nm) return;
      if (nm.dataset.entry) { state.currentEntryId = +nm.dataset.entry; renderDetail(); }
      else { const cb = nm.parentElement.querySelector('.wt-cb'); if (cb) { cb.checked = !cb.checked; cb.dispatchEvent(new Event('change', { bubbles: true })); } }
    });
  }
}
function openAddWatchDialog() {
  openDialog('添加文件夹', `<div class="hint" style="margin-bottom:10px">添加后会递归扫描全部子文件夹，列出可被文本识别引擎读取的文件：TXT / Markdown / Word / PDF / 图片（OCR）/ 字幕 / 表格 / PPT / 代码等。只扫描，不改动原文件。</div>
    <label class="field"><span>文件夹路径</span><div style="display:flex;gap:8px"><input id="wfPath" class="mono" placeholder="例如 D:\\\\资料\\\\教材" style="flex:1"><button class="btn" id="wfPick">浏览…</button></div></label>
    <div class="hint" id="wfHint">扫描完成后，在左侧树里勾选文件 →「导入所选」→ 进入「未分类 / 待整理」→ 点「整理未分类（AI 归类）」交给 AI 分到各分类。</div>`, [
    { text: '取消' },
    { text: '添加并扫描', cls: 'btn-primary', onClick: async (m, close) => {
        const p = $('#wfPath', m).value.trim();
        if (!p) return toast('请填写文件夹路径', 'warn');
        close();
        try {
          const r = await api('/folders', { method: 'POST', body: { path: p } });
          await loadWatchFolders();
          if (r.folder) { state.libFolder = r.folder.id; state.libFolderSel = new Set(); }
          renderWatchPanel();
          toast(`已添加并扫描：${(r.folder && r.folder.count) || 0} 个文件`);
        } catch (e) { toast(e.message, 'err'); }
    } }
  ]);
  setTimeout(() => {
    const pk = $('#wfPick'); if (!pk) return;
    pk.onclick = () => {
      state.pickFolderCallback = (p) => { const i = $('#wfPath'); if (i) i.value = p; };
      pickFolder('');
    };
  }, 60);
}
async function scanAllWatch() {
  try {
    const d = await api('/folders/scan', { method: 'POST', body: {} });
    state.libWatch = d.folders || [];
    if (!state.libWatch.some(f => f.id === state.libFolder)) state.libFolder = state.libWatch.length ? state.libWatch[0].id : null;
    state.libFolderSel = new Set();
    renderWatchPanel();
    toast('已重新扫描全部文件夹');
  } catch (e) { toast(e.message, 'err'); }
}
async function scanOneWatch(id) {
  try {
    const d = await api('/folders/scan', { method: 'POST', body: { id } });
    if (d.folder) {
      const i = state.libWatch.findIndex(f => f.id === d.folder.id);
      if (i >= 0) state.libWatch[i] = d.folder;
      toast(`已扫描：${d.folder.count || 0} 个文件，待导入 ${d.folder.new || 0} 个`);
    }
    renderWatchPanel();
  } catch (e) { toast(e.message, 'err'); }
}
async function importWatchFiles(fid, paths, isAll) {
  if (!paths || !paths.length) return toast('请先勾选文件', 'warn');
  try {
    toast(isAll ? `正在强制查重：读取全部 ${paths.length} 个文件…` : `正在强制查重：读取 ${paths.length} 个文件…`);
    const r = await apiImportWithReview('/folders/import', { id: fid, paths }, {
      subtitle: (isAll ? '观察文件夹 · 全部待导入文件' : '观察文件夹 · 已勾选文件') + `（${paths.length} 个）`
    });
    if (!r) { toast('已取消导入，没有写入任何内容'); return; }
    const f = state.libWatch.find(x => x.id === fid);
    if (f && r.folder) Object.assign(f, r.folder);
    state.libFolderSel = new Set();
    renderWatchPanel();
    await loadCategories();
    renderCats();
    state.libCat = 'none';
    await loadEntries();
    const res = r.result || {};
    toast(importResultToast(res) + ' → 未分类（待整理）');
  } catch (e) { toast('导入失败：' + e.message, 'err'); }
}
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
function renderCats() {
  const box = $('#libCats');
  if (!box) return;
  let html = `<div class="cat-head"><span>分类</span><div class="cat-head-acts">
    <button class="icon-mini" id="catAdd" title="新建分类">+</button>
    <button class="icon-mini" id="catManage" title="管理分类：新建 / 改名 / 调整层级 / 删除">管理</button></div></div>`;
  const total = state.categories.flat.reduce((s, x) => s + (x.count || 0), 0);
  html += `<div class="cat-item ${state.libCat === 'all' ? 'active' : ''}" data-cat="all"><span class="dotc"></span><span class="cn">全部内容</span><span class="badge">${total}</span></div>`;
  const flat = state.categories.flat;
  const roots = flat.filter(x => !x.parent_id);
  const walk = (nodes, depth) => nodes.map(n => {
    const kids = flat.filter(x => x.parent_id === n.id);
    return `<div class="cat-item ${state.libCat == n.id ? 'active' : ''}" data-cat="${n.id}" style="padding-left:${10 + depth * 14}px">
      <span class="dotc" style="background:${n.color || 'var(--accent)'}"></span><span class="cn">${esc(n.name)}</span><span class="badge">${n.count || 0}</span></div>` + walk(kids, depth + 1);
  }).join('');
  html += walk(roots, 0);
  box.innerHTML = html;
  const addBtn = box.querySelector('#catAdd'); if (addBtn) addBtn.onclick = (ev) => { ev.stopPropagation(); openCategoryManager(); };
  const manBtn = box.querySelector('#catManage'); if (manBtn) manBtn.onclick = (ev) => { ev.stopPropagation(); openCategoryManager(); };
  box.querySelectorAll('.cat-item').forEach(it => {
    it.onclick = () => {
      const raw = it.dataset.cat;
      state.libCat = raw === 'all' ? 'all' : (isNaN(+raw) ? raw : +raw);
      renderCats(); loadEntries();
    };
    if (it.dataset.cat !== 'all') {
      it.ondragover = (ev) => { ev.preventDefault(); if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move'; it.classList.add('dropover'); };
      it.ondragleave = () => it.classList.remove('dropover');
      it.ondrop = (ev) => {
        ev.preventDefault(); it.classList.remove('dropover');
        const raw = it.dataset.cat;
        const eid = +(ev.dataTransfer.getData('text/plain') || 0);
        if (!eid) return;
        const cid = (raw === 'none' || isNaN(+raw)) ? null : +raw;
        moveEntryToCategory(eid, cid);
      };
    }
  });
}

async function loadEntries() {
  const q = state.search ? '&q=' + encodeURIComponent(state.search) : '';
  const cat = state.libCat !== 'all' ? '&category_id=' + state.libCat : '';
  const data = await api('/entries?limit=500&brief=1' + q + cat);
  state.entries = data.entries;
  const tip = $('#libSearchTip');
  if (tip) tip.innerHTML = state.search
    ? `搜索“<b>${esc(state.search)}</b>”：在标题、正文、标签中找到 <b>${data.entries.length}</b> 篇 · 点击文档在右侧预览正文`
    : `在 <b>标题、正文、标签</b> 中搜索 · 点击文档在右侧<strong>预览正文</strong>，再点预览进入全文阅读${state.libMulti ? ' · <b>多选模式已开启</b>' : ''}`;
  const box = $('#libEntries');
  if (!box) return;
  if (!data.entries.length) { box.innerHTML = `<div class="empty">${state.search ? '没有找到匹配「' + esc(state.search) + '」的内容' : '还没有内容'}</div>`; return; }
  box.innerHTML = data.entries.map(e => `
    <div class="entry-item ${state.currentEntryId === e.id ? 'active' : ''}" data-id="${e.id}" draggable="true" title="单击在右侧预览；双击进入全文阅读；拖动到左侧分类可移动文件">
      ${state.libMulti ? `<input type="checkbox" class="esel" data-sid="${e.id}" ${state.selection.has(e.id) ? 'checked' : ''} title="勾选用于导出/合并">` : ''}
      <div class="et" title="单击在右侧预览；双击进入全文阅读">${esc(e.title)}</div>
      <div class="em"><span class="badge-src ${e.source_type}">${srcLabel(e.source_type)}</span>
        <span>${esc((e.created_at || '').slice(0, 10))}</span><span>${words(e.word_count)}字</span>
        ${(e.tags || []).slice(0, 2).map(t => `<span class="tag">${esc(t)}</span>`).join('')}</div>
      ${spkLine(e)}
    </div>`).join('');
  box.querySelectorAll('.entry-item').forEach(it => {
    it.ondragstart = (ev) => {
      ev.dataTransfer.setData('text/plain', it.dataset.id);
      ev.dataTransfer.effectAllowed = 'move';
      it.classList.add('dragging');
    };
    it.ondragend = () => it.classList.remove('dragging');
    it.onclick = (ev) => {
      if (ev.target.closest('.esel')) return;
      state.currentEntryId = +it.dataset.id;
      renderEntriesActive();
      renderDetail();
    };
    it.ondblclick = () => {
      state.currentEntryId = +it.dataset.id;
      renderEntriesActive();
      openReader(+it.dataset.id, 'library');
    };
  });
  box.querySelectorAll('.entry-item').forEach(it => it.oncontextmenu = (ev) => {
    entryActionMenu(ev, { entryId: +it.dataset.id, ids: (state.selection && state.selection.size) ? [...state.selection] : [+it.dataset.id] });
  });
  box.querySelectorAll('.esel').forEach(cb => cb.onclick = (ev) => {
    ev.stopPropagation();
    const id = +cb.dataset.sid;
    if (cb.checked) state.selection.add(id); else state.selection.delete(id);
    paintLibSelbar();
  });
  paintLibSelbar();
  if (!state.currentEntryId && data.entries[0]) { state.currentEntryId = data.entries[0].id; renderEntriesActive(); }
}

/* 列表里的一行“谁说的” */
function spkLine(e) {
  const sp = (e.speakers || []).filter(s => s.name && s.name !== '作者').slice(0, 4);
  if (!sp.length) return '';
  return `<div class="em spk-line">${sp.map(s => `<span class="spk-mini">${esc(s.name)}${s.role ? `<i>${esc(s.role)}</i>` : ''}</span>`).join('')}</div>`;
}
function openLibPageSettings() {
  openDialog('页面设置 · 文本库', `
    <label class="check" style="align-items:flex-start;gap:10px;padding:12px 14px;border:1px solid var(--border);border-radius:12px;background:var(--bg2)">
      <input type="checkbox" id="psMulti" ${state.libMulti ? 'checked' : ''} style="margin-top:3px">
      <span><b>多选模式</b><br><span class="hint">开启后：文件前显示勾选框，出现「全选当前 / 批量导出 / 合并 / 改分类 / 删除」操作条。<br>默认关闭：点击文件只在右侧预览，再点正文进入全文阅读。</span></span>
    </label>`, [
    { text: '取消' },
    { text: '应用', cls: 'btn-primary', onClick: async (m, close) => {
        state.libMulti = !!$('#psMulti', m).checked;
        try { localStorage.setItem('zp_lib_multi', state.libMulti ? '1' : '0'); } catch (e) { }
        if (!state.libMulti) state.selection.clear();
        close();
        renderLibraryTabs($('#content'));
        toast(state.libMulti ? '已开启多选模式' : '已关闭多选模式');
    } }
  ]);
}
function paintLibSelbar() {
  const bar = $('#libSelbar'); if (!bar) return;
  bar.style.display = state.libMulti ? '' : 'none';
  if (!state.libMulti) return;
  const n = state.selection.size;
  bar.innerHTML = `
    <label class="check mini"><input type="checkbox" id="selTop"> 全选当前</label>
    <span class="hint">已勾选 <b>${n}</b> 篇</span>
    <div class="spacer"></div>
    <button class="btn btn-sm" id="bExport" ${n ? '' : 'disabled'}><svg><use href="#i-download"/></svg>导出</button>
    <button class="btn btn-sm" id="bCombine" ${n >= 2 ? '' : 'disabled'}><svg><use href="#i-merge"/></svg>合并</button>
    <button class="btn btn-sm" id="bCat" ${n ? '' : 'disabled'}>改分类</button>
    <button class="btn btn-sm btn-danger" id="bDel" ${n ? '' : 'disabled'}><svg><use href="#i-trash"/></svg>删除</button>`;
  $('#selTop').onchange = (e) => {
    state.entries.forEach(x => e.target.checked ? state.selection.add(x.id) : state.selection.delete(x.id));
    $$('#libEntries .esel').forEach(cb => cb.checked = e.target.checked); paintLibSelbar();
  };
  $('#bExport').onclick = () => exportEntries([...state.selection], 'docx', '');
  $('#bCombine').onclick = () => { state.combinePreselect = [...state.selection]; setView('combine'); };
  $('#bCat').onclick = () => {
    const d = openDialog('批量修改分类', `<div class="hint" style="margin-bottom:10px">将 ${n} 篇移动到：</div>
      <label class="field"><select id="bulkCat">${catOptions('')}</select></label>`, [
      { text: '取消' }, {
        text: '确定', cls: 'btn-primary', onClick: async (m, close) => {
          const v = $('#bulkCat', m).value;
          await api('/bulk/update', { method: 'POST', body: { entry_ids: [...state.selection], category_id: v ? +v : null } });
          close(); toast('已更新分类'); await loadCategories(); loadEntries();
        }
      }]);
  };
  $('#bDel').onclick = () => {
    openDialog('批量删除', `<p>确定删除勾选的 <b>${n}</b> 篇？不可恢复。</p>`, [
      { text: '取消' }, {
        text: '删除', cls: 'btn-danger', onClick: async (m, close) => {
          await api('/bulk/delete', { method: 'POST', body: { entry_ids: [...state.selection] } });
          state.selection.clear(); close(); toast('已删除'); await loadCategories(); loadEntries();
        }
      }]);
  };
}
function renderEntriesActive() {
  $$('#libEntries .entry-item').forEach(it => it.classList.toggle('active', +it.dataset.id === state.currentEntryId));
}
async function renderDetail() {
  const box = $('#libDetail'); if (!box) return;
  if (!state.currentEntryId) { box.innerHTML = `<div class="detail-empty"><svg><use href="#i-book"/></svg><div>从左侧选择一篇文章，在右侧预览内容</div></div>`; return; }
  const e = await api('/entries/' + state.currentEntryId);
  state.currentEntry = e;
  box.innerHTML = `
    <div style="display:flex;justify-content:space-between;gap:16px;align-items:flex-start">
      <h2>${esc(e.title)}</h2>
      <div class="icon-btn" title="编辑" id="btnEdit"><svg><use href="#i-edit"/></svg></div>
    </div>
    <div class="meta">
      <span>📅 <b>${fmtDate(e.created_at)}</b></span>
      <span>来源：<b>${esc(e.platform || srcLabel(e.source_type))}</b></span>
      ${e.author ? `<span>作者：<b>${esc(e.author)}</b></span>` : ''}
      <span>字数：<b>${words(e.word_count)}</b></span>
      <span>版本：<b>v${e.current_version}</b></span>
      <span class="detail-cat-wrap">分类：<select id="detailCat" class="detail-cat" title="修改这篇文件所属的分类"></select></span>
      ${e.origin ? `<span title="${esc(e.origin)}">血缘：<b>${esc(e.origin.slice(0, 22))}</b></span>` : ''}
    </div>
    <div class="toolbar">
      <button class="btn btn-sm btn-primary" id="tRead"><svg><use href="#i-reader"/></svg>沉浸阅读</button>
      <button class="btn btn-sm btn-primary" id="tAI"><svg><use href="#i-sparkle"/></svg>AI 穿透</button>
      <button class="btn btn-sm" id="tAsk"><svg><use href="#i-chat"/></svg>提问 · 解答</button>
      <button class="btn btn-sm" id="tDiagram"><svg><use href="#i-image"/></svg>导出结构图</button>
      <button class="btn btn-sm" id="tExtend"><svg><use href="#i-network"/></svg>延伸拆解</button>
      <button class="btn btn-sm" id="tClean"><svg><use href="#i-clean"/></svg>去口水话</button>
      <button class="btn btn-sm" id="tMind"><svg><use href="#i-tree"/></svg>生成导图</button>
      <button class="btn btn-sm" id="tStorm"><svg><use href="#i-bolt"/></svg>思维风暴</button>
      <button class="btn btn-sm" id="tCombine"><svg><use href="#i-merge"/></svg>加入组合</button>
      <button class="btn btn-sm" id="tPlatform"><svg><use href="#i-sparkle"/></svg>平台脚本</button>
      <button class="btn btn-sm" id="tVersion"><svg><use href="#i-clock"/></svg>版本(${e.versions.length})</button>
      <button class="btn btn-sm btn-danger" id="tDelete"><svg><use href="#i-trash"/></svg>删除</button>
    </div>
    <div class="preview-bar" id="previewBar"><span class="pb-tag">📄 正文预览</span><span class="pb-hint">点击下方正文进入全文阅读页</span><button class="btn btn-sm btn-primary" id="tPreviewOpen"><svg><use href="#i-reader"/></svg>进入全文阅读 →</button></div>
    <div class="doc doc-preview" id="docPreview" title="点击进入全文阅读">${md(e.content)}</div>`;
  if (!document.body.contains(box)) return;
  $('#btnEdit').onclick = () => openEntryModal(e);
  const _dc = $('#detailCat');
  if (_dc) {
    populateCatSelect(_dc, e.category_id);
    _dc.onchange = async () => {
      const v = _dc.value ? +_dc.value : null;
      const nm = v ? ((state.categories.flat.find(x => x.id === v) || {}).name || '') : '未分类';
      try {
        await api('/entries/' + e.id, { method: 'PUT', body: { category_id: v, note: '修改分类' } });
        toast('已移动到「' + nm + '」');
        await loadCategories(); renderCats(); await loadEntries(); renderDetail();
      } catch (err) { toast('移动失败：' + err.message, 'err'); }
    };
  }
  const _rd = $('#tRead'); if (_rd) _rd.onclick = () => openReader(e.id, 'library');
  const _po = $('#tPreviewOpen'); if (_po) _po.onclick = () => openReader(e.id, 'library');
  const _dp = $('#docPreview'); if (_dp) _dp.onclick = () => openReader(e.id, 'library');
  $('#tAI').onclick = () => runPenetrate(e.id, false);
  $('#tAsk').onclick = () => runAsk(e.id);
  $('#tDiagram').onclick = () => openDiagramDialog(e.id, e.title);
  $('#tExtend').onclick = () => runPenetrate(e.id, true);
  $('#tClean').onclick = () => doClean(e);
  $('#tMind').onclick = () => doMind(e);
  $('#tStorm').onclick = () => { state.stormEntry = e.id; setView('storm'); };
  $('#tCombine').onclick = () => { state.combinePreselect = e.id; setView('combine'); };
  $('#tPlatform').onclick = () => doPlatform(e);
  $('#tVersion').onclick = () => showVersions(e);
  $('#tDelete').onclick = () => {
    openDialog('确认删除', `<p>确定删除《${esc(e.title)}》？该操作不可恢复。</p>`, [
      { text: '取消' }, { text: '删除', cls: 'btn-danger', onClick: async (m, close) => { await api('/entries/' + e.id, { method: 'DELETE' }); close(); state.currentEntryId = null; toast('已删除'); loadEntries(); renderDetail(); } }
    ]);
  };
}
async function doClean(e) {
  toast('正在去除口水话、时间轴与噪声，保留文档结构…');
  const r = await api('/clean', { method: 'POST', body: { text: e.content, mode: 'detalk' } });
  const rm = r.removed || {};
  const names = [['timestamps', '时间轴 / 字幕序号'], ['interjections', '口头语 嗯/啊/那个'], ['fillers', '叠字口水'], ['duplicates', '重复行 / 重复句'], ['noise_lines', '字幕噪声行'], ['blank_lines', '多余空行']];
  const rmHtml = names.filter(x => rm[x[0]]).map(x => `<span class="chip">${x[1]} <b>${rm[x[0]]}</b></span>`).join(' ') || '<span class="chip">没有发现可移除的口水话</span>';
  const structLabel = r.structure === 'structured' ? '已完整保留标题 / 列表 / 段落 / 说话人结构' : '已按语义重新分段，保留内容骨架';
  openDialog('去口水话 · 是否修改这个文件？', `
    <div class="clean-sum">
      <div class="kv"><div class="k">清洗前</div><div>${r.before} 字</div><div class="k">清洗后</div><div>${r.after} 字</div><div class="k">结构</div><div>${structLabel}</div></div>
      <div class="clean-rm">移除统计：${rmHtml}</div>
      <div class="hint" style="margin-top:8px">确认后将<strong>直接用去口水化版本替换这篇文件的正文</strong>（内容结构保持完整），旧版本会自动保留在「版本」中，可随时回滚。</div>
    </div>
    <div class="doc" style="max-height:40vh;overflow:auto;background:var(--bg2);border:1px solid var(--border);border-radius:10px;padding:14px;margin-top:10px">${md(r.cleaned)}</div>`,
    [{ text: '取消' }, { text: '确定 · 替换为去口水化版本', cls: 'btn-primary', onClick: async (m, close) => {
        if (!r.changed) { close(); return toast('当前正文已经是干净版本'); }
        const btns = m.querySelectorAll('.modal-foot .btn');
        const okBtn = btns[btns.length - 1]; if (okBtn) okBtn.disabled = true;
        try {
          await api('/entries/' + e.id, { method: 'PUT', body: { content: r.cleaned, note: '去口水话（保留结构）' } });
          close(); toast('已替换为去口水化版本，旧版本已保留');
          state.currentEntry = null;
          if (state.view === 'reader' && state.activeTab === e.id) renderReader($('#content'));
          else { renderDetail(); loadEntries(); }
          loadCategories().then(renderCats).catch(() => { });
        } catch (err) { toast('保存失败：' + err.message, 'err'); if (okBtn) okBtn.disabled = false; }
    } }]);
}
async function doMind(e) {
  const r = await api('/mindmap', { method: 'POST', body: { entry_id: e.id, save: true } });
  const d = openDialog('思维导图 · ' + e.title, `
    <div style="display:flex;gap:8px;margin-bottom:12px"><span class="mode-pill ${r.mode === 'ai' ? '' : 'offline'}">${r.mode === 'ai' ? 'AI 生成' : '离线引擎'}</span>
      <span class="chip">节点 <b>${r.stats.nodes}</b></span><span class="chip">层级 <b>${r.stats.depth}</b></span></div>
    <div id="mmTree" style="max-height:46vh;overflow:auto;background:var(--bg2);border:1px solid var(--border);border-radius:10px;padding:14px">${renderTree(r.tree, 'mind')}</div>
    <div style="margin-top:12px"><div class="hint">导图重构文本</div><pre class="mono" style="white-space:pre-wrap;max-height:22vh;overflow:auto;background:var(--bg2);border:1px solid var(--border);border-radius:9px;padding:12px;color:var(--muted)">${esc(r.markdown)}</pre></div>`,
    [{ text: '复制重构文本', onClick: () => copyText(r.markdown) }, { text: '关闭', cls: 'btn-primary', onClick: (m, close) => close() }]);
  bindTree($('#mmTree', d.mask), 'mind');
}
async function doPlatform(e) {
  const plats = ['小红书', '抖音', '哔哩哔哩', 'YouTube', '推特'];
  const bodyHtml = `<div class="hint" style="margin-bottom:10px">选择要生成的平台（可多选），AI 未配置时用离线模板。</div>
    <div style="display:flex;flex-wrap:wrap;gap:10px">${plats.map(p => `<label class="check" style="border:1px solid var(--border);padding:8px 12px;border-radius:9px"><input type="checkbox" value="${p}" ${p === '小红书' || p === '抖音' ? 'checked' : ''}>${p}</label>`).join('')}</div><div id="platOut" style="margin-top:14px"></div>`;
  const d = openDialog('生成平台脚本 · ' + e.title, bodyHtml, [
    { text: '生成', cls: 'btn-primary', onClick: async (m, close) => {
      const sel = $$('.check input:checked', d.mask).map(x => x.value);
      if (!sel.length) return toast('至少选一个平台', 'warn');
      $('#platOut', d.mask).innerHTML = `<div class="empty"><span class="spin"></span> 生成中…</div>`;
      const r = await api('/platform', { method: 'POST', body: { entry_id: e.id, platforms: sel } });
      $('#platOut', d.mask).innerHTML = `<div class="tabs">${sel.map((p, i) => `<div class="tab ${i === 0 ? 'active' : ''}" data-p="${p}">${p}</div>`).join('')}</div><div id="platBody"></div>`;
      const show = (p) => { $('#platBody', d.mask).innerHTML = `<div class="doc" style="max-height:44vh;overflow:auto;background:var(--bg2);border:1px solid var(--border);border-radius:10px;padding:16px">${md(r.scripts[p])}</div><div style="margin-top:8px"><span class="mode-pill ${r.mode === 'ai' ? '' : 'offline'}">${r.mode === 'ai' ? 'AI 生成' : '离线模板'}</span> <button class="btn btn-sm" id="cpScript">复制</button></div>`; $('#cpScript', d.mask).onclick = () => copyText(r.scripts[p]); };
      $$('.tab', d.mask).forEach(t => t.onclick = () => { $$('.tab', d.mask).forEach(x => x.classList.remove('active')); t.classList.add('active'); show(t.dataset.p); });
      show(sel[0]);
    } }
  ]);
}
async function showVersions(e) {
  const data = await api('/entries/' + e.id + '/versions');
  const html = `<div class="hint" style="margin-bottom:10px">每次编辑都会保留旧版本，后加内容不会污染历史。</div>` +
    data.versions.map(v => `<div class="job"><div class="jh"><div class="jt">v${v.version} · ${esc(v.note || '')}</div><div class="jm">${fmtDate(v.created_at)}</div></div>
      <div class="es muted" style="font-size:12px;max-height:48px;overflow:hidden">${esc((v.content || '').slice(0, 160))}</div>
      <div style="margin-top:8px"><button class="btn btn-sm" data-restore="${v.version}">回滚到此版本</button></div></div>`).join('');
  const d = openDialog('版本历史 · ' + e.title, html, [{ text: '关闭' }]);
  $$('[data-restore]', d.mask).forEach(b => b.onclick = async () => {
    await api('/entries/' + e.id + '/restore', { method: 'POST', body: { version: +b.dataset.restore } });
    d.close(); toast('已回滚（生成新版本）'); renderDetail(); loadEntries();
  });
}

/* ---------------- 新建/编辑 弹窗 ---------------- */
let editingId = null;
function populateCatSelect(sel, val) {
  const flat = state.categories.flat;
  sel.innerHTML = `<option value="">未分类</option>` + flat.map(c => `<option value="${c.id}" ${val == c.id ? 'selected' : ''}>${c.parent_id ? '　' : ''}${esc(c.name)}</option>`).join('');
}
function openEntryModal(entry) {
  editingId = entry ? entry.id : null;
  $('#modalTitle').textContent = entry ? '编辑文本' : '新建文本';
  $('#fTitle').value = entry ? entry.title : '';
  $('#fAuthor').value = entry ? entry.author : '';
  $('#fPlatform').value = entry ? entry.platform : '';
  populateCatSelect($('#fCategory'), entry ? entry.category_id : (state.libCat !== 'all' ? state.libCat : ''));
  $('#fTags').value = entry ? (entry.tags || []).join(', ') : '';
  $('#fContent').value = entry ? entry.content : '';
  $('#fAutoClean').checked = !entry;
  $('#modalHint').textContent = '';
  $('#modalMask').hidden = false;
  setTimeout(() => $('#fContent').focus(), 50);
}
function closeEntryModal() { $('#modalMask').hidden = true; editingId = null; }
async function saveEntry() {
  const content = $('#fContent').value.trim();
  if (!content) return toast('正文不能为空', 'warn');
  const body = {
    title: $('#fTitle').value.trim(), content,
    author: $('#fAuthor').value.trim(), platform: $('#fPlatform').value,
    tags: $('#fTags').value.split(/[,，]/).map(s => s.trim()).filter(Boolean),
    category_id: $('#fCategory').value ? +$('#fCategory').value : null,
    auto_clean: $('#fAutoClean').checked,
  };
  $('#modalSave').disabled = true; $('#modalSave').innerHTML = '<span class="spin"></span> 保存中';
  try {
    let saved;
    if (editingId) { saved = await api('/entries/' + editingId, { method: 'PUT', body }); }
    else { saved = await api('/entries', { method: 'POST', body }); }
    closeEntryModal(); toast(editingId ? '已保存新版本' : '已入库');
    state.currentEntryId = saved.id; state.libCat = 'all';
    if (state.view === 'library') { renderCats(); loadEntries().then(renderDetail); }
    else setView('library');
    if (!editingId && !body.category_id && $('#fAutoAI').checked) {
      setTimeout(() => runPenetrate(saved.id, false, true), 350);
    }
  } catch (err) { toast(err.message, 'err'); }
  finally { $('#modalSave').disabled = false; $('#modalSave').innerHTML = '保存入库'; }
}

/* ---------------- 转换文本库（音频 / 视频 / 图片 / 网页 一个入口） ---------------- */
async function renderConvert(c) {
  const tab = state.convertTab || 'audio';
  const tabs = [
    ['audio', 'i-mic', '音频转文本', 'MP3 / WAV / M4A 等 → 文本'],
    ['video', 'i-video', '视频转文本', 'MP4 / MKV / MOV 等 → 文本'],
    ['image', 'i-image', '图片转文本', '截图 / 照片 / 扫描件 → 文字'],
    ['web', 'i-link', '网页视频下载', '粘贴链接，自动下载并转写'],
  ];
  c.innerHTML = `<div class="cv-page">
    <div class="cv-head">
      <div class="cv-title">转换文本库</div>
      <div class="cv-sub">音频、视频、图片、网页视频，都在这里转成可整理的文字</div>
    </div>
    <div class="cv-tabs" role="tablist">
      ${tabs.map(t => `<button type="button" class="cv-tab ${tab === t[0] ? 'on' : ''}" data-tab="${t[0]}" role="tab" aria-selected="${tab === t[0]}"><svg><use href="#${t[1]}"/></svg><span><b>${t[2]}</b><small>${t[3]}</small></span></button>`).join('')}
    </div>
    <div class="cv-body" id="cvBody"></div>
  </div>`;
  $$('.cv-tab', c).forEach(b => b.onclick = () => {
    state.convertTab = b.dataset.tab;
    if (state.convertTab !== 'image') { state.transcribeKind = state.convertTab; state.transcribeFile = null; }
    renderConvert($('#content'));
  });
  const body = $('#cvBody', c);
  if (tab === 'image') { await renderOcr(body); }
  else {
    state.transcribeKind = tab === 'web' ? 'web' : tab === 'video' ? 'video' : 'audio';
    await renderTranscribe(body);
    const k = body.querySelector('.tr-kind'); if (k) k.remove();
  }
}
/* ---------------- 转写工坊 ---------------- */
let jobPolling = null;
async function renderTranscribe(c) {
  const kind = state.transcribeKind || 'audio';
  const isWeb = kind === 'web';
  const isVideo = kind === 'video';
  if (isWeb) state.transcribeFile = null;
  const accept = isVideo ? 'video/*,.mp4,.mkv,.mov,.avi,.webm,.flv,.ts,.m4v,.wmv' : 'audio/*,.mp3,.wav,.m4a,.flac,.ogg,.aac,.wma,.opus,.amr';
  const label = isWeb ? '网页视频下载 · 转文本' : (isVideo ? '视频转文本' : '音频转文本');
  const ico = isWeb ? 'i-link' : (isVideo ? 'i-video' : 'i-mic');
  c.innerHTML = `<div class="work">
    <div class="card">
      <div class="panel-title"><svg><use href="#${ico}"/></svg>${label}</div>
      <div class="tr-kind">
        <button class="btn btn-sm ${kind === 'audio' ? 'btn-primary' : ''}" data-kind="audio"><svg><use href="#i-mic"/></svg>音频转文本</button>
        <button class="btn btn-sm ${kind === 'video' ? 'btn-primary' : ''}" data-kind="video"><svg><use href="#i-video"/></svg>视频转文本</button>
        <button class="btn btn-sm ${isWeb ? 'btn-primary' : ''}" data-kind="web"><svg><use href="#i-link"/></svg>网页视频下载</button>
      </div>
      ${isWeb ? `<div class="hint" style="margin-bottom:4px">粘贴网页视频链接（YouTube / B站 / 抖音 / 播客 / 其他站点），自动下载并转写成完整文本。</div>` : `<div class="field"><span>上传本地${isVideo ? '视频' : '音频'}文件（全程本地识别）</span>
        <div class="tr-pick"><button class="btn" id="trPick"><svg><use href="#i-folder"/></svg>选择${isVideo ? '视频' : '音频'}文件</button>
        <span id="trFileName" class="hint">${state.transcribeFile ? esc(state.transcribeFile.name) : '支持 MP4 / MKV / MOV / MP3 / WAV / M4A 等（大文件读取稍慢）'}</span>
        <input type="file" id="trFile" accept="${accept}" style="display:none"></div></div>`}
      <label class="field"><span>${isWeb ? '视频网页链接' : '或填写链接（YouTube / B站 / 抖音 / 播客…）'}</span>
        <input id="trUrl" placeholder="https://..."></label>
      <div class="field"><span>获取方式（链接）</span>
        <div class="mode-toggle">
          <label><input type="radio" name="trmode" value="audio" checked> 只取音频 MP3（推荐）</label>
          <label><input type="radio" name="trmode" value="video360"> 无 MP3 时取 360p</label>
        </div>
      </div>
      <button class="btn btn-primary" id="trStart" style="width:100%"><svg><use href="#i-play"/></svg>${isWeb ? '下载并转写为文本' : '开始转写为文本'}</button>
      <div class="hint" style="margin-top:12px">引擎：${isWeb ? 'yt-dlp + ffmpeg + ' : ''}faster-whisper(small)，全部在程序内置环境中本地运行。转写完成后可预览并保存到文本库。</div>
    </div>
    <div class="card">
      <div class="panel-title"><svg><use href="#i-clock"/></svg>任务列表 <span class="count muted" id="jobCount"></span></div>
      <div id="jobList"><div class="empty"><span class="spin"></span> 加载中…</div></div>
    </div>
  </div>`;
  $$('.tr-kind button', c).forEach(b => b.onclick = () => {
    state.transcribeKind = b.dataset.kind; state.transcribeFile = null;
    syncNavActive();
    renderTranscribe($('#content'));
  });
  const pick = $('#trPick'); const fi = $('#trFile');
  if (pick && fi) {
    pick.onclick = () => fi.click();
    fi.onchange = () => {
      const f = fi.files && fi.files[0];
      state.transcribeFile = f || null;
      const nm = $('#trFileName'); if (nm) nm.textContent = f ? `${f.name} · ${(f.size / 1048576).toFixed(1)} MB` : '未选择文件';
    };
  }
  if (state.transcribeFile) { const nm = $('#trFileName'); if (nm) nm.textContent = `${state.transcribeFile.name}`; }
  $('#trStart').onclick = startTranscribe;
  await loadJobs();
  startJobPoll();
}
async function startTranscribe() {
  const btn = $('#trStart');
  const url = ($('#trUrl') ? $('#trUrl').value.trim() : '');
  const file = state.transcribeFile;
  const modeEl = $('input[name=trmode]:checked');
  const mode = modeEl ? modeEl.value : 'audio';
  if (!file && !url) return toast('请选择本地文件或填写链接', 'warn');
  if (btn) btn.disabled = true;
  try {
    let body;
    if (file) {
      if (file.size > 600 * 1024 * 1024) throw new Error('文件大于 600MB，请压缩或分段后再试');
      toast('正在读取本地文件并创建任务…');
      const data = await b64FromFile(file);
      body = { data, name: file.name, mode: state.transcribeKind === 'video' ? 'video' : 'audio', title: file.name.replace(/\.[^.]+$/, '') };
    } else {
      body = { url, mode };
    }
    await api('/transcribe', { method: 'POST', body });
    if (file) { state.transcribeFile = null; const nm = $('#trFileName'); if (nm) nm.textContent = '支持 MP4 / MKV / MOV / MP3 / WAV / M4A 等（大文件读取稍慢）'; }
    else if ($('#trUrl')) $('#trUrl').value = '';
    toast('任务已创建，开始转写…');
    await loadJobs(); startJobPoll();
  } catch (e) { toast(e.message, 'err'); }
  finally { if (btn) btn.disabled = false; }
}
async function loadJobs() {
  const data = await api('/jobs');
  state.jobs = data.jobs;
  const box = $('#jobList'); if (!box) return;
  $('#jobCount').textContent = `共 ${data.jobs.length} 个`;
  if (!data.jobs.length) { box.innerHTML = `<div class="empty">还没有转写任务。粘贴链接开始第一单。</div>`; return; }
  box.innerHTML = data.jobs.map(j => {
    const pill = j.status === 'done' ? 'done' : j.status === 'error' ? 'err' : (j.status === 'pending' ? 'wait' : 'run');
    const label = { pending: '排队', downloading: '下载中', transcribing: '转写中', done: '完成', error: '出错' }[j.status] || j.status;
    return `<div class="job" data-id="${j.id}">
      <div class="jh"><div class="jt">${esc(j.title || j.url)}</div><span class="pill ${pill}">${label}</span></div>
      <div class="jurl">${esc(j.url)}</div>
      <div class="progress"><i style="width:${Math.round((j.progress || 0) * 100)}%"></i></div>
      <div class="jh"><div class="jm">${esc(j.stage || '')} · ${esc(j.message || '')}</div><div class="jm">${Math.round((j.progress || 0) * 100)}%</div></div>
      ${j.status === 'done' ? `<div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap">
        <button class="btn btn-sm" data-preview="${j.id}">预览文本</button>
        ${j.entry_id ? `<span class="chip">已入库 #${j.entry_id}</span>` : `<button class="btn btn-sm btn-primary" data-save="${j.id}">保存到文本库</button>`}
        <button class="btn btn-sm btn-danger" data-del="${j.id}">删除</button></div>` : `<div style="margin-top:8px"><button class="btn btn-sm btn-ghost" data-del="${j.id}">删除</button></div>`}
    </div>`;
  }).join('');
  $$('[data-preview]', box).forEach(b => b.onclick = () => previewJob(+b.dataset.preview));
  $$('[data-save]', box).forEach(b => b.onclick = () => saveJob(+b.dataset.save));
  $$('[data-del]', box).forEach(b => b.onclick = async () => { await api('/jobs/' + b.dataset.del, { method: 'DELETE' }); toast('已删除任务'); loadJobs(); });
}
function startJobPoll() { stopJobPoll(); jobPolling = setInterval(() => { if (state.view !== 'transcribe' && state.view !== 'convert') return stopJobPoll(); const active = state.jobs.some(j => ['pending', 'downloading', 'transcribing'].includes(j.status)); loadJobs().then(() => { if (!state.jobs.some(j => ['pending', 'downloading', 'transcribing'].includes(j.status))) stopJobPoll(); }); }, 1800); }
function stopJobPoll() { if (jobPolling) clearInterval(jobPolling); jobPolling = null; }
async function previewJob(id) {
  const j = await api('/jobs/' + id);
  openDialog('转写文本预览', `<div style="margin-bottom:10px"><span class="chip">${(j.language || '').toUpperCase()}</span> <span class="chip">${words((j.transcript_text || '').length)} 字</span></div>
    <div class="doc" style="max-height:56vh;overflow:auto;background:var(--bg2);border:1px solid var(--border);border-radius:10px;padding:16px">${md(j.transcript_text)}</div>`,
    [{ text: '复制全文', onClick: () => copyText(j.transcript_text) }, { text: '关闭', cls: 'btn-primary' }]);
}
async function saveJob(id) {
  try { const e = await api('/jobs/' + id + '/save', { method: 'POST', body: {} }); toast('已保存到文本库'); state.currentEntryId = e.id; loadJobs(); }
  catch (err) { toast(err.message, 'err'); }
}

/* ---------------- 组合工坊 ---------------- */
async function renderCombine(c) {
  const data = await api('/entries?limit=2000&brief=1');
  const entries = data.entries || [];
  const sel = new Set(state.combineSel || []);
  if (state.combinePreselect) {
    (Array.isArray(state.combinePreselect) ? state.combinePreselect : [state.combinePreselect]).forEach(id => sel.add(+id));
    state.combinePreselect = null;
  }
  state.combineSel = [...sel];
  let filter = '';
  const PLATFORMS = ['通用', '小红书', '抖音', '哔哩哔哩', 'YouTube', '推特'];
  c.innerHTML = '<div class="work">'
    + '<div class="card">'
    + '<div class="panel-title"><svg><use href="#i-merge"/></svg>选择要合并的内容 <span class="count" id="cbCount"></span></div>'
    + '<div class="cb-tools"><input id="cbSearch" class="cb-search" placeholder="搜标题，891 篇里快速定位">'
    + '<button class="btn btn-sm" id="cbAll">全选当前列表</button><button class="btn btn-sm" id="cbClear">清空</button></div>'
    + '<div class="picklist" id="pickList"></div>'
    + '<div class="chips" id="selChips"></div>'
    + '<div class="cb-sticky">'
    + '<div class="field-row"><label class="field"><span>组合风格</span><select id="cStyle"><option>深度长文</option><option>口播文案</option><option>观点短文</option><option>教程干货</option></select></label>'
    + '<label class="field"><span>目标平台</span><select id="cPlatform">' + PLATFORMS.map(p => '<option>' + p + '</option>').join('') + '</select></label></div>'
    + '<label class="field"><span>标题（可留空自动生成）</span><input id="cTitle" placeholder="组合结果标题"></label>'
    + '<button class="btn btn-primary" id="cGo" style="width:100%"><svg><use href="#i-merge"/></svg>合并生成</button>'
    + '<div class="hint" style="margin-top:8px">篇数不设上限：超过 4 篇会先分成小组各自成稿，再统一收束成一篇。</div>'
    + '</div></div>'
    + '<div class="card" id="cResultCard"><div class="panel-title"><svg><use href="#i-book"/></svg>整合结果</div><div class="result"><div class="empty">在左侧勾选 2 篇以上，点「合并生成」。</div></div></div>'
    + '</div>';

  const listEl = $('#pickList');
  const matched = () => {
    const q = filter.trim().toLowerCase();
    return q ? entries.filter(e => String(e.title || '').toLowerCase().indexOf(q) >= 0) : entries;
  };
  const rowHtml = e => '<div class="pick" data-id="' + e.id + '"><input type="checkbox"' + (sel.has(e.id) ? ' checked' : '') + '>'
    + '<div><div class="pt">' + esc(e.title) + '</div><div class="pm">' + fmtDate(e.created_at) + ' · ' + words(e.word_count) + ' 字 · ' + srcLabel(e.source_type) + '</div></div></div>';
  const paintRows = () => {
    const rows = matched();
    listEl.innerHTML = rows.length ? rows.map(rowHtml).join('') : '<div class="empty">没有匹配的内容</div>';
  };
  const refresh = () => {
    const n = sel.size;
    $('#cbCount').textContent = '已选 ' + n + ' 篇';
    $('#selChips').innerHTML = n
      ? [...sel].map(id => { const e = entries.find(x => x.id === id); return '<span class="chip" data-del="' + id + '">' + esc((e ? e.title : '#' + id).slice(0, 16)) + ' <b>×</b></span>'; }).join('')
      : '<span class="hint">还没选。用上面的搜索框找内容，勾选即可（可无限累加）。</span>';
    const btn = $('#cGo');
    if (btn && !btn.dataset.busy) btn.innerHTML = '<svg><use href="#i-merge"/></svg>合并 ' + n + ' 篇为一片';
  };
  paintRows(); refresh();

  listEl.onchange = ev => {
    const box = ev.target.closest('input[type=checkbox]') ? ev.target : null;
    if (!box) return;
    const id = +box.closest('.pick').dataset.id;
    if (box.checked) sel.add(id); else sel.delete(id);
    state.combineSel = [...sel];
    refresh();
  };
  $('#cbSearch').oninput = ev => { filter = ev.target.value; paintRows(); };
  $('#cbAll').onclick = () => { matched().forEach(e => sel.add(e.id)); state.combineSel = [...sel]; paintRows(); refresh(); };
  $('#cbClear').onclick = () => { sel.clear(); state.combineSel = []; paintRows(); refresh(); };
  $('#selChips').onclick = ev => {
    const chip = ev.target.closest('.chip');
    if (!chip) return;
    sel.delete(+chip.dataset.del);
    state.combineSel = [...sel];
    paintRows(); refresh();
  };

  const run = async (save) => {
    const ids = [...sel];
    if (ids.length < 2) return toast('至少选 2 篇', 'warn');
    const btn = $('#cGo');
    btn.dataset.busy = '1'; btn.disabled = true;
    btn.innerHTML = '<span class="spin"></span> 正在整合 ' + ids.length + ' 篇…';
    try {
      const body = { entry_ids: ids, style: $('#cStyle').value, platform: $('#cPlatform').value, title: $('#cTitle').value.trim(), save: !!save };
      const r = await api('/combine', { method: 'POST', body });
      if (save) { toast('已保存组合稿'); state.currentEntryId = r.entry_id; setView('library'); return; }
      $('#cResultCard').innerHTML = '<div class="panel-title"><svg><use href="#i-book"/></svg>整合结果'
        + '<span class="mode-pill ' + (r.mode === 'ai' ? '' : 'offline') + '" style="margin-left:auto">' + (r.mode === 'ai' ? 'AI 润色' : '离线整合') + '</span></div>'
        + '<div class="result"><div class="rh"><div style="font-weight:700">' + esc(r.title) + '</div><span class="hint">' + r.sources.length + ' 篇来源</span></div>'
        + '<div class="doc" style="max-height:54vh;overflow:auto">' + md(r.content) + '</div>'
        + '<div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-sm" id="cCopy">复制</button>'
        + '<button class="btn btn-sm" id="cSave">保存到文本库</button>'
        + '<button class="btn btn-sm" id="cStorm">拿这篇去风暴</button></div></div>';
      $('#cCopy').onclick = () => copyText(r.content);
      $('#cSave').onclick = () => run(true);
      $('#cStorm').onclick = () => { state.stormText = r.content; setView('storm'); };
    } catch (e) { toast(e.message, 'err'); }
    finally {
      btn.disabled = false; delete btn.dataset.busy;
      btn.innerHTML = '<svg><use href="#i-merge"/></svg>合并 ' + [...sel].length + ' 篇为一片';
    }
  };
  $('#cGo').onclick = () => run(false);
}

/* ---------------- 思维风暴 ---------------- */
async function renderStorm(c) {
  const data = await api('/entries?limit=500&brief=1');
  const entries = data.entries || [];
  const cur = state.stormEntry || '';
  const pre = state.stormText || '';
  c.innerHTML = '<div class="work">'
    + '<div class="card">'
    + '<div class="panel-title"><svg><use href="#i-bolt"/></svg>选择要风暴的内容</div>'
    + '<label class="field"><span>从文本库选择</span><select id="stEntry"><option value="">— 直接粘贴文本 —</option>'
    + entries.map(e => '<option value="' + e.id + '"' + (e.id === cur ? ' selected' : '') + '>' + esc(e.title) + '</option>').join('')
    + '</select></label>'
    + '<label class="field"><span>或粘贴一段文本</span><textarea id="stText" rows="9" placeholder="粘贴想拓展的观点…">' + esc(pre) + '</textarea></label>'
    + '<button class="btn btn-primary" id="stGo" style="width:100%"><svg><use href="#i-bolt"/></svg>开始思维风暴</button>'
    + '<div class="hint" style="margin-top:10px">不是给你一堆空话：它会从原文里抽出核心命题、论据、边界和金句，再补上反方视角与可执行动作。</div>'
    + '</div>'
    + '<div class="card" id="stResult"><div class="panel-title"><svg><use href="#i-sparkle"/></svg>风暴结果</div><div class="empty">选择或粘贴内容后点击开始。</div></div>'
    + '</div>';
  if (pre) state.stormText = '';

  const card = (title, items, cls) => '<div class="st-block ' + (cls || '') + '"><div class="st-h">' + title + '</div>'
    + (items.length ? '<ul class="st-list">' + items.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>' : '<div class="hint">原文里没有明显线索，已用推导补足（见下）。</div>')
    + '</div>';

  $('#stGo').onclick = async () => {
    const eid = $('#stEntry').value; const text = $('#stText').value.trim();
    if (!eid && !text) return toast('请选择或粘贴内容', 'warn');
    $('#stGo').disabled = true; $('#stGo').innerHTML = '<span class="spin"></span> 正在读原文、拆结构…';
    try {
      const body = eid ? { entry_id: +eid } : { text };
      const r = await api('/brainstorm', { method: 'POST', body });
      const lead = r.core ? '<blockquote class="st-core">' + esc(r.core) + '</blockquote>' : '';
      const quotes = (r.quotes || []).length ? '<div class="chips" style="margin:2px 0 6px">' + r.quotes.map(q => '<span class="chip">' + esc(q) + '</span>').join('') + '</div>' : '';
      const angles = '<div class="st-block"><div class="st-h">还能往下挖的 8 个方向</div><div class="angle-grid">'
        + r.angles.map((a, i) => '<div class="angle"><div class="an"><span class="idx">' + (i + 1) + '</span>' + esc(a.name) + '</div>'
          + '<div class="aq">' + esc(a.take || a.question) + '</div></div>').join('') + '</div></div>';
      $('#stResult').innerHTML = '<div class="panel-title"><svg><use href="#i-sparkle"/></svg>风暴结果'
        + '<span class="mode-pill ' + (r.mode === 'ai' ? '' : 'offline') + '" style="margin-left:auto">' + (r.mode === 'ai' ? 'AI 风暴' : '本地风暴') + '</span></div>'
        + '<div class="st-meta">主题：' + esc(r.topic || '') + (r.thin ? ' · 原文偏短，推导成分较多' : '') + '</div>'
        + lead + quotes
        + '<div class="st-grid">'
        + card('核心论点', r.theses || [])
        + card('原文论据', r.evidences || [])
        + card('边界与反方', r.boundaries || [])
        + card('可执行动作', r.actions || [])
        + '</div>'
        + '<div class="st-block"><div class="st-h">扩展稿（可直接编辑）</div>'
        + '<div class="doc" style="max-height:46vh;overflow:auto;background:var(--bg2);border:1px solid var(--border);border-radius:10px;padding:16px">' + md(r.draft) + '</div></div>'
        + angles
        + '<div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-sm" id="stCopy">复制扩展稿</button>'
        + '<button class="btn btn-sm btn-primary" id="stSave">保存为派生条目</button>'
        + '<button class="btn btn-sm" id="stEdit">把扩展稿改进编辑器</button></div>';
      $('#stCopy').onclick = () => copyText(r.draft);
      $('#stSave').onclick = async () => {
        const b2 = eid ? { entry_id: +eid, save: true } : { text, save: true };
        const s = await api('/brainstorm', { method: 'POST', body: b2 });
        toast('已保存风暴稿'); state.currentEntryId = s.entry_id; setView('library');
      };
      $('#stEdit').onclick = () => { state.combinePreselect = null; state.pendingText = r.draft; setView('library'); setTimeout(() => { try { toast('可点「新建条目」把内容存下来'); } catch (e) { } }, 400); };
    } catch (e) { toast(e.message, 'err'); }
    finally { $('#stGo').disabled = false; $('#stGo').innerHTML = '<svg><use href="#i-bolt"/></svg>开始思维风暴'; }
  };
}

/* ---------------- 思想整理：口语 → 有逻辑、有方法、有支撑的表达 ---------------- */
async function renderRefine(c) {
  const data = await api('/entries?limit=500&brief=1');
  const entries = data.entries || [];
  const cur = state.refineEntry || '';
  const pre = state.refineText || '';
  c.innerHTML = '<div class="work">'
    + '<div class="card">'
    + '<div class="panel-title"><svg><use href="#i-sparkle"/></svg>把口语整理成能读的表达</div>'
    + '<label class="field"><span>从文本库选择</span><select id="rfEntry"><option value="">— 直接粘贴文本 —</option>'
    + entries.map(e => '<option value="' + e.id + '"' + (e.id === cur ? ' selected' : '') + '>' + esc(e.title) + '</option>').join('')
    + '</select></label>'
    + '<label class="field"><span>或粘贴一段讲述 / 转写稿</span><textarea id="rfText" rows="10" placeholder="把某人讲的话粘进来…"></textarea></label>'
    + '<label class="field"><span>整理方式</span><select id="rfMode"><option value="auto">自动（配了 AI 就用 AI）</option><option value="offline">只用本地规则</option></select></label>'
    + '<button class="btn btn-primary" id="rfGo" style="width:100%"><svg><use href="#i-sparkle"/></svg>开始整理</button>'
    + '<div class="hint" style="margin-top:10px">不照抄、不评论：先把他的话拆成「结论 / 原因 / 方法 / 证据 / 边界」，再用另一种视角重写一遍。</div>'
    + '</div>'
    + '<div class="card" id="rfResult"><div class="panel-title"><svg><use href="#i-tree"/></svg>整理结果</div><div class="empty">选择条目或粘贴文本后点击开始。</div></div>'
    + '</div>';
  if (pre) { $('#rfText').value = pre; state.refineText = ''; }

  const block = (title, items) => '<div class="st-block"><div class="st-h">' + title + '</div>'
    + (items && items.length ? '<ul class="st-list">' + items.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>'
      : '<div class="hint">原文里没有明显线索。</div>') + '</div>';

  $('#rfGo').onclick = async () => {
    const eid = $('#rfEntry').value; const text = $('#rfText').value.trim();
    if (!eid && text.length < 20) return toast('请选择条目或粘贴至少 20 字的文本', 'warn');
    const btn = $('#rfGo'); btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 正在拆结构、重写…';
    try {
      const base = eid ? { entry_id: +eid } : { text };
      base.mode = $('#rfMode').value;
      const r = await api('/restructure', { method: 'POST', body: base });
      const chain = (r.chain || []).map((x, i) => '<div class="rf-step"><span class="rf-tag">' + esc(x.tag) + '</span><span class="rf-tx">' + esc(x.text) + '</span></div>').join('');
      const secs = (r.sections || []).map(s => '<div class="rf-sec"><div class="rf-sec-h">' + esc(s.name) + '</div>'
        + (s.points || []).map(p => '<div class="rf-pt">· ' + esc(p) + '</div>').join('') + '</div>').join('');
      $('#rfResult').innerHTML = '<div class="panel-title"><svg><use href="#i-tree"/></svg>整理结果'
        + '<span class="mode-pill ' + (r.mode === 'ai' ? '' : 'offline') + '" style="margin-left:auto">' + (r.mode === 'ai' ? 'AI 整理' : '本地整理') + '</span></div>'
        + '<div class="st-meta">' + esc(r.title) + ' · ' + (r.stats ? r.stats.sentences : 0) + ' 句 / ' + (r.stats ? r.stats.chars : 0) + ' 字'
        + (r.thin ? ' · 原文偏短，推导成分较多' : '') + '</div>'
        + '<blockquote class="st-core">' + esc(r.claim || '（未提炼出明确主张）') + '</blockquote>'
        + '<div class="rf-grid">'
        + '<div class="rf-col"><div class="st-h">逻辑链</div>' + (chain || '<div class="hint">原文里没有明显因果句。</div>') + '</div>'
        + '<div class="rf-col"><div class="st-h">内容骨架</div>' + (secs || '<div class="hint">原文信息不够分节。</div>') + '</div>'
        + '</div>'
        + '<div class="st-grid">'
        + block('可执行的方法', r.methods)
        + block('支撑材料', r.evidences)
        + block('边界与代价', r.boundaries)
        + block('值得留下的原话', r.quotes)
        + '</div>'
        + '<div class="st-block"><div class="st-h">重写稿（另一个视角的再表达）</div>'
        + '<div class="doc" style="max-height:48vh;overflow:auto;background:var(--bg2);border:1px solid var(--border);border-radius:10px;padding:16px">' + md(r.draft) + '</div></div>'
        + '<div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap">'
        + '<button class="btn btn-sm" id="rfCopy">复制重写稿</button>'
        + '<button class="btn btn-sm btn-primary" id="rfSave">保存入库 + 导出 md</button>'
        + '<button class="btn btn-sm" id="rfStorm">拿这篇去风暴</button></div>';
      $('#rfCopy').onclick = () => copyText(r.draft);
      $('#rfSave').onclick = async () => {
        const b2 = Object.assign({}, base, { save: true });
        try {
          const s = await api('/restructure', { method: 'POST', body: b2 });
          toast('已保存为派生条目 #' + s.entry_id + '，并导出到文件库');
        } catch (e) { toast(e.message, 'err'); }
      };
      $('#rfStorm').onclick = () => {
        state.stormText = r.draft; state.stormEntry = '';
        setView('storm');
      };
    } catch (e) { toast(e.message, 'err'); }
    finally { btn.disabled = false; btn.innerHTML = '<svg><use href="#i-sparkle"/></svg>开始整理'; }
  };
}

function knDomainDialog() {
  const body = '<div class="hint">领域名太泛（“信息”“老师”“事情”这类）会让架构失真。改个名，或并进真正的主题：改名会同时更新该领域下所有节点的领域字段，并同步 Obsidian 库。</div>'
    + '<div id="kdList" class="kd-list"><span class="spin"></span> 正在统计…</div>';
  const dlg = openDialog('领域管理 · 改名 / 合并', body, [{ text: '关闭' }]);
  const box = dlg.body.querySelector('#kdList');
  const reload = async () => {
    const r = await api('/kn/domains');
    box.innerHTML = (r.suggestions && r.suggestions.length
      ? '<div class="kd-sug"><b>建议</b>' + r.suggestions.slice(0, 6).map(s =>
        '<div class="kd-sug-row"><span>' + esc(s.reason) + '</span><button class="btn btn-sm btn-primary kd-apply" data-from="' + esc(s.from) + '" data-to="' + esc(s.to) + '" data-mode="' + (s.mode === 'rename' ? 'rename' : 'merge') + '">' + (s.mode === 'rename' ? '改名' : '合并') + '</button></div>').join('') + '</div>'
      : '')
      + (r.domains || []).map(d => '<div class="kd-row" data-dom="' + esc(d.domain || '') + '">'
        + '<div class="kd-name"><b>' + esc(d.domain || '未分领域') + '</b><span class="kb">' + d.count + '</span>'
        + (d.generic ? ' <span class="kd-warn">过泛</span>' : '') + '</div>'
        + '<div class="kd-fields"><input class="kd-new" placeholder="新名字（留空不改）" value="' + esc(d.suggest || '') + '">'
        + '<label class="check"><input type="checkbox" class="kd-merge"> 合并进同名领域</label>'
        + '<button class="btn btn-sm kd-go">改名</button></div></div>').join('')
      + '<div class="hint" style="margin-top:8px">合并＝把旧领域的节点迁到目标领域的主干下；改名＝原地改，主干标题跟着变。</div>';
    box.querySelectorAll('.kd-go').forEach(b => b.onclick = async () => {
      const row = b.closest('.kd-row');
      const old = row.dataset.dom;
      const nv = row.querySelector('.kd-new').value.trim();
      if (!nv) return toast('先填新名字', 'warn');
      const merge = row.querySelector('.kd-merge').checked;
      try {
        const res = await api('/kn/domain/rename', { method: 'POST', body: { old, new: nv, merge } });
        toast('已把「' + old + '」' + (res.merged ? '并入' : '改为') + '「' + res.to + '」，影响 ' + res.renamed + ' 个节点');
        await knLoad(); knPaint(); await reload();
      } catch (e) { toast(e.message, 'err'); }
    });
    box.querySelectorAll('.kd-apply').forEach(b => b.onclick = async () => {
      try {
        const ren = b.dataset.mode === 'rename';
        const res = await api('/kn/domain/rename', { method: 'POST', body: { old: b.dataset.from, new: b.dataset.to, merge: !ren } });
        toast((ren ? '已改名：' : '已合并：') + '「' + b.dataset.from + '」→「' + res.to + '」');
        await knLoad(); knPaint(); await reload();
      } catch (e) { toast(e.message, 'err'); }
    });
  };
  reload().catch(e => { box.innerHTML = '<span style="color:var(--danger)">' + esc(e.message) + '</span>'; });
}

/* ---------------- 结构图 ---------------- */
async function renderStructure(c) {
  c.innerHTML = `<div class="tabs"><div class="tab active" data-t="org">知识库组织架构图</div><div class="tab" data-t="mind">单篇思维导图</div></div>
    <div id="structBody"><div class="empty"><span class="spin"></span> 生成中…</div></div>`;
  const showOrg = async () => {
    $('#structBody').innerHTML = `<div class="card"><div class="section-title">知识库组织架构图 <span class="count">按分类 → 条目，含日期戳</span></div><div class="tree-wrap" id="orgTree"><div class="empty"><span class="spin"></span> 加载…</div></div></div>`;
    const r = await api('/orgchart');
    $('#orgTree').innerHTML = renderTree(r, 'org');
    bindTree($('#orgTree'), 'org');
  };
  const showMind = async () => {
    const data = await api('/entries?limit=500&brief=1');
    $('#structBody').innerHTML = `<div class="card"><div class="section-title">单篇思维导图</div>
      <label class="field" style="max-width:420px"><span>选择条目</span><select id="mmSel">${data.entries.map(e => `<option value="${e.id}">${esc(e.title)}</option>`).join('')}</select></label>
      <div class="tree-wrap" id="mmTree" style="min-height:200px"><div class="empty">选择条目后生成</div></div></div>`;
    if (!data.entries.length) return;
    const gen = async () => {
      const eid = +$('#mmSel').value;
      $('#mmTree').innerHTML = `<div class="empty"><span class="spin"></span> 生成中…</div>`;
      const r = await api('/mindmap', { method: 'POST', body: { entry_id: eid } });
      $('#mmTree').innerHTML = `<div style="margin-bottom:10px"><span class="mode-pill ${r.mode === 'ai' ? '' : 'offline'}">${r.mode === 'ai' ? 'AI' : '离线'}</span></div>` + renderTree(r.tree, 'mind');
      bindTree($('#mmTree'), 'mind');
    };
    $('#mmSel').onchange = gen; gen();
  };
  $$('.tab', c).forEach(t => t.onclick = () => { $$('.tab', c).forEach(x => x.classList.remove('active')); t.classList.add('active'); t.dataset.t === 'org' ? showOrg() : showMind(); });
  showOrg();
}

/* ---------------- 文件库（产出 / 备份） ---------------- */
function fmtSize(n) {
  n = n || 0;
  if (n >= 1073741824) return (n / 1073741824).toFixed(2) + ' GB';
  if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB';
  if (n >= 1024) return Math.round(n / 1024) + ' KB';
  return n + ' B';
}
function fmtTime(ts) {
  const d = new Date(ts * 1000);
  const p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
async function renderOutputs(c) {
  c.innerHTML = '<div class="empty"><span class="spin"></span> 正在读取文件库…</div>';
  let d;
  try { d = await api('/lib'); } catch (e) { c.innerHTML = `<div class="empty">读取失败：${esc(e.message)}</div>`; return; }
  const cur = (d.folders.find(f => f.name === state.outDir) || d.folders[0] || { name: '', files: [], count: 0, size: 0 });
  state.outDir = cur.name;
  const newest = d.backups[0];
  c.innerHTML = `
    <div class="grid-stats">
      <div class="stat"><div class="k">产出文件</div><div class="v">${d.files}<span class="u">个</span></div></div>
      <div class="stat"><div class="k">文件库占用</div><div class="v">${fmtSize(d.size)}</div></div>
      <div class="stat"><div class="k">整库备份</div><div class="v">${d.backups.length}<span class="u">份</span></div></div>
      <div class="stat"><div class="k">最近备份</div><div class="v" style="font-size:15px">${newest ? fmtTime(newest.mtime) : '暂无'}</div></div>
    </div>
    <div class="card">
      <div class="section-title">产出与备份 <span class="count">文件库：<span class="mono">${esc(d.root)}</span></span></div>
      <div class="out-acts">
        <button class="btn btn-primary btn-sm" id="outBackup"><svg><use href="#i-save"/></svg> 一键备份整库</button>
        <button class="btn btn-sm" id="outOpen"><svg><use href="#i-folder"/></svg> 打开文件库</button>
        <button class="btn btn-sm" id="outExportAll"><svg><use href="#i-download"/></svg> 导出全部为 Markdown</button>
        <span style="flex:1"></span>
        <select class="rd-sel" id="outRestoreSel">
          <option value="">选择要恢复的备份…</option>
          ${d.backups.map(b => `<option value="${esc(b.path)}">${esc(b.name)} · ${fmtSize(b.size)}</option>`).join('')}
        </select>
        <button class="btn btn-sm" id="outRestore" disabled>恢复</button>
      </div>
      <div class="hint" style="margin-top:10px">备份包含：数据库快照 + Obsidian 库 + 配置。恢复前会自动在 07_备份 里留一份「自动备份_恢复前」。恢复后请刷新页面。</div>
    </div>
    <div class="section-title" style="margin-top:16px">产出目录 <span class="count">${d.folders.length} 个</span></div>
    <div class="out-dirs">
      ${d.folders.map(f => `<div class="out-dir ${f.name === cur.name ? 'active' : ''}" data-dir="${esc(f.name)}">
        <div class="od-n">${esc(f.name)}</div><div class="od-d">${esc(f.desc)}</div>
        <div class="od-m"><span>${f.count} 个文件</span><span>${fmtSize(f.size)}</span></div></div>`).join('')}
    </div>
    <div class="card" style="margin-top:14px">
      <div class="section-title">${esc(cur.name)} <span class="count">${cur.count} 个文件 · ${fmtSize(cur.size)}</span>
        <span style="flex:1"></span>
        <button class="btn btn-sm" data-open-dir="${esc(cur.name)}"><svg><use href="#i-folder"/></svg> 打开此目录</button>
      </div>
      <div class="out-files">
        ${cur.files && cur.files.length ? cur.files.map(f => `<div class="out-row">
          <div class="or-ico">${esc((f.ext || '').replace('.', '').toUpperCase() || 'FILE')}</div>
          <div class="or-main"><div class="or-n">${esc(f.name)}</div><div class="or-m">${fmtTime(f.mtime)} · ${fmtSize(f.size)}</div></div>
          ${f.previewable ? `<button class="btn btn-ghost btn-sm" data-preview="${esc(f.rel)}">预览</button>` : ''}
          <a class="btn btn-ghost btn-sm" href="/api/lib/file?rel=${encodeURIComponent(f.rel)}">下载</a>
        </div>`).join('') : '<div class="empty">这个目录还是空的。导出一次内容，或把素材放进 08_导入 再回「文件工作台」扫描。</div>'}
      </div>
    </div>`;

  $$('.out-dir').forEach(el => el.onclick = () => { state.outDir = el.dataset.dir; renderOutputs(c); });
  $$('[data-open-dir]').forEach(el => el.onclick = async () => {
    try { await api('/lib/open', { method: 'POST', body: { rel: el.dataset.openDir } }); toast('已在资源管理器打开'); }
    catch (e) { toast(e.message, 'err'); }
  });
  $('#outOpen').onclick = async () => {
    try { await api('/lib/open', { method: 'POST', body: {} }); toast('已打开文件库'); }
    catch (e) { toast(e.message, 'err'); }
  };
  $('#outBackup').onclick = async () => {
    const b = $('#outBackup'); b.disabled = true;
    const old = b.innerHTML; b.innerHTML = '<span class="spin"></span> 备份中…';
    try {
      const r = await api('/backup/export', { method: 'POST', body: {} });
      toast(`备份完成：${r.name}（${fmtSize(r.size)}）`);
      state.outDir = '07_备份';
      renderOutputs(c);
    } catch (e) { toast('备份失败：' + e.message, 'err'); b.disabled = false; b.innerHTML = old; }
  };
  $('#outExportAll').onclick = async () => {
    try {
      const r = await api('/export', { method: 'POST', body: {} });
      toast(`已导出 ${r.count} 篇 → ${r.path.split(/[\\/]/).pop()}`);
      state.outDir = '01_文本导出';
      renderOutputs(c);
    } catch (e) { toast('导出失败：' + e.message, 'err'); }
  };
  const sel = $('#outRestoreSel'), btn = $('#outRestore');
  sel.onchange = () => { btn.disabled = !sel.value; };
  btn.onclick = async () => {
    const p = sel.value; if (!p) return;
    if (!confirm('恢复会用备份里的数据库覆盖当前数据库。\n恢复前会自动留一份当前库的安全备份。继续吗？')) return;
    btn.disabled = true; btn.textContent = '恢复中…';
    try {
      const r = await api('/backup/import', { method: 'POST', body: { path: p } });
      toast(`恢复完成：${r.stats.entries} 篇 / ${r.stats.kn_nodes} 个知识节点`);
      setTimeout(() => location.reload(), 1200);
    } catch (e) { toast('恢复失败：' + e.message, 'err'); btn.disabled = false; btn.textContent = '恢复'; }
  };
  $$('[data-preview]').forEach(el => el.onclick = async () => {
    try {
      const r = await api('/file/preview', { method: 'POST', body: { path: d.root + '\\' + el.dataset.preview.replace(/\//g, '\\') } });
      openDialog(r.name, `<div class="hint">${fmtSize(r.size)} · ${r.kind}</div><div class="rd-body" style="max-height:56vh;overflow:auto">${md(r.text)}</div>`, [{ text: '关闭' }]);
    } catch (e) { toast(e.message, 'err'); }
  });
}

/* ---------------- 设置 ---------------- */
async function renderSettings(c) {
  const s = await api('/settings');
  let eng = { engines: {}, bundled: '' };
  try { eng = await api('/engines'); } catch (e) { }
  const f = s.features || {}, x = s.exports || {}, llm = s.llm || {}, e = eng.engines || {};
  const engRow = (label, k) => {
    const it = e[k] || {};
    const ok = it.ok ? '<span style="color:var(--ok)">● 就绪</span>' : '<span style="color:var(--danger)">● 缺失</span>';
    const tag = it.bundled ? ' <span class="chip mini">内置</span>' : ' <span class="chip mini">外部</span>';
    return '<div class="kv-row"><div class="k">' + label + '</div><div class="v mono">' + esc(it.path || '—') + '</div><div class="s">' + ok + tag + '</div></div>';
  };
  c.innerHTML = '<div class="work work-narrow" style="max-width:900px">'
    + '<div class="card"><div class="panel-title"><svg><use href="#i-sparkle"/></svg>生成默认值</div>'
    + '<div class="field-row"><label class="field small"><span>组合默认上限（篇）</span><input id="fCombine" type="number" min="2" max="200" value="' + (f.combine_max || 24) + '"></label>'
    + '<label class="field small"><span>自动识别读取条数</span><input id="fAuto" type="number" min="6" max="300" value="' + (f.autobuild_limit || 80) + '"></label>'
    + '<label class="field small"><span>知识图谱默认节点上限</span><input id="fGraph" type="number" min="50" max="1200" value="' + (f.graph_limit || 320) + '"></label></div>'
    + '<label class="check"><input type="checkbox" id="fStorm"' + (f.storm_deep !== false ? ' checked' : '') + '> 风暴时从原文抽取论据与金句（关掉只给方向）</label>'
    + '<label class="check"><input type="checkbox" id="fBrowser"' + (f.open_browser !== false ? ' checked' : '') + '> 启动后自动打开界面</label>'
    + '<div style="margin-top:12px"><button class="btn btn-primary btn-sm" id="saveFeatures"><svg><use href="#i-save"/></svg>保存</button>'
    + '<span id="featOut" class="hint" style="margin-left:10px"></span></div></div>'
    + '<div class="card" style="margin-top:16px"><div class="panel-title"><svg><use href="#i-reader"/></svg>阅读外观</div>'
    + '<div class="hint" style="margin-bottom:8px">沉浸阅读的默认外观；也可以直接在阅读页右上角切换，或在新会话里对 AI 说“把阅读背景改成米黄”。</div>'
    + '<div class="field-row"><label class="field small"><span>默认主题</span><select id="rdSetTheme">' + [['day', '白天'], ['night', '夜读'], ['paper', '纸感'], ['mist', '雾青']].map(t => '<option value="' + t[0] + '"' + ((s.reader || {}).theme === t[0] ? ' selected' : '') + '>' + t[1] + '</option>').join('') + '</select></label>'
    + '<label class="field small"><span>字号</span><input id="rdSetSize" type="number" min="12" max="32" value="' + ((s.reader || {}).size || 17) + '"></label>'
    + '<label class="field small"><span>字体</span><select id="rdSetFont">' + [['system', '系统默认'], ['song', '宋体'], ['kai', '楷体'], ['hei', '黑体'], ['mono', '等宽']].map(t => '<option value="' + t[0] + '"' + ((s.reader || {}).font === t[0] ? ' selected' : '') + '>' + t[1] + '</option>').join('') + '</select></label></div>'
    + '<div style="margin-top:10px"><button class="btn btn-sm" id="rdSetSave"><svg><use href="#i-save"/></svg>保存阅读外观</button><span id="rdSetOut" class="hint" style="margin-left:8px"></span></div></div>'
    + '<div class="card" style="margin-top:16px"><div class="panel-title"><svg><use href="#i-download"/></svg>导出</div>'
    + '<div class="field-row"><label class="field"><span>默认导出目录（文件库内）</span><input id="xDir" value="' + esc(x.dir || '01_文本导出') + '"></label>'
    + '<label class="field small"><span>默认格式</span><select id="xFormat">'
    + ['md', 'txt', 'json'].map(t => '<option' + (x.format === t ? ' selected' : '') + '>' + t + '</option>').join('')
    + '</select></label></div>'
    + '<label class="check"><input type="checkbox" id="xMeta"' + (x.include_meta !== false ? ' checked' : '') + '> 导出时写入元信息（来源、日期、说话人）</label>'
    + '<label class="check"><input type="checkbox" id="xSplit"' + (x.split_by_category ? ' checked' : '') + '> 按分类分子目录</label>'
    + '<label class="check"><input type="checkbox" id="xGraph"' + (x.graph_on_export !== false ? ' checked' : '') + '> 导出时同时刷新知识图谱 HTML / Canvas</label>'
    + '<div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-primary btn-sm" id="saveExports"><svg><use href="#i-save"/></svg>保存</button>'
    + '<button class="btn btn-sm" id="sExport">导出全部为 Markdown</button>'
    + '<button class="btn btn-sm" id="sGraph">导出知识图谱</button>'
    + '<button class="btn btn-sm" id="sOut">打开文件库</button><span id="sExportOut" class="hint"></span></div></div>'
    + '<div class="card" style="margin-top:16px"><div class="panel-title"><svg><use href="#i-video"/></svg>转写引擎</div>'
    + '<div class="kv-list">' + engRow('Python（含 faster-whisper）', 'python') + engRow('ffmpeg', 'ffmpeg') + engRow('ffprobe', 'ffprobe')
    + engRow('yt-dlp', 'ytdlp') + engRow('Whisper 模型', 'models_dir') + '</div>'
    + '<div class="hint" style="margin:8px 0">引擎已随程序内置在 <span class="mono">engines\\</span>，换机器整目录拷走即可，不再依赖外部安装。</div>'
    + '<details class="eng-adv"><summary>手动指定路径（留空＝用内置）</summary>'
    + '<div class="field-row"><label class="field"><span>python.exe</span><input id="epPython" value="' + esc((s.engines || {}).python || '') + '" placeholder="留空用内置"></label>'
    + '<label class="field"><span>ffmpeg.exe</span><input id="epFfmpeg" value="' + esc((s.engines || {}).ffmpeg || '') + '"></label></div>'
    + '<div class="field-row"><label class="field"><span>yt-dlp.exe</span><input id="epYtdlp" value="' + esc((s.engines || {}).ytdlp || '') + '"></label>'
    + '<label class="field"><span>模型目录</span><input id="epModels" value="' + esc((s.engines || {}).models_dir || '') + '"></label></div>'
    + '<div class="field-row"><label class="field small"><span>模型</span><select id="epModel">' + ['tiny', 'base', 'small', 'medium', 'large-v3'].map(m => '<option' + ((s.engines || {}).whisper_model === m ? ' selected' : '') + '>' + m + '</option>').join('') + '</select></label>'
    + '<label class="field small"><span>设备</span><select id="epDevice">' + ['auto', 'cpu', 'cuda'].map(m => '<option' + ((s.engines || {}).whisper_device === m ? ' selected' : '') + '>' + m + '</option>').join('') + '</select></label></div>'
    + '<button class="btn btn-sm" id="saveEngines">保存引擎设置</button></details></div>'
    + '<div class="card" style="margin-top:16px"><div class="panel-title"><svg><use href="#i-sparkle"/></svg>AI 模型（可选）</div>'
    + '<div class="hint" style="margin-bottom:12px">任意 OpenAI 兼容接口。没配置也能用，全部功能都有离线实现。</div>'
    + '<div class="field-row"><label class="field"><span>Base URL</span><input id="sBase" placeholder="https://api.deepseek.com/v1" value="' + esc(llm.base_url || '') + '"></label>'
    + '<label class="field"><span>模型名</span><input id="sModel" placeholder="deepseek-chat" value="' + esc(llm.model || '') + '"></label></div>'
    + '<div class="field-row"><label class="field"><span>API Key' + (llm.api_key_masked ? '（已存 ' + esc(llm.api_key_masked) + '，留空不改）' : '') + '</span><input id="sKey" type="password" placeholder="sk-..."></label>'
    + '<label class="field small"><span>温度</span><input id="sTemp" type="number" step="0.1" min="0" max="2" value="' + (llm.temperature == null ? 0.7 : llm.temperature) + '"></label></div>'
    + '<div style="display:flex;gap:8px"><button class="btn btn-primary btn-sm" id="sSave"><svg><use href="#i-save"/></svg>保存 AI 配置</button>'
    + '<button class="btn btn-sm" id="sTest">测试连接</button><span id="sTestOut" class="hint"></span></div></div>'
    + '<div class="card" style="margin-top:16px"><div class="panel-title"><svg><use href="#i-folder"/></svg>存储位置</div>'
    + '<div class="hint" style="margin-bottom:8px">产出（整理库 / 知识图 / 会话记录 / 导出）默认落在软件目录下的 <span class="mono">助跑AI_产出</span>，想换盘或换目录直接改这里，保存后立刻生效，旧文件不搬家。</div>'
    + '<label class="field"><span>产出目录</span><div style="display:flex;gap:8px;flex-wrap:wrap"><input id="wOut" class="mono" placeholder="留空＝软件目录下的 助跑AI_产出" value="' + esc(((s.workspace || {}).output_dir) || '') + '" style="flex:1;min-width:260px"><button class="btn" id="wOutPick">浏览…</button><button class="btn" id="wOutReset">恢复默认</button></div></label>'
    + '<div class="hint mono" id="wOutEff">当前生效：' + esc(((s.workspace || {}).output_dir_effective) || '') + '</div>'
    + '<div style="margin-top:12px"><button class="btn btn-primary btn-sm" id="wOutSave"><svg><use href="#i-save"/></svg>保存存储位置</button><span id="wOutMsg" class="hint" style="margin-left:10px"></span></div></div>'
    + '<div class="card" style="margin-top:16px"><div class="panel-title"><svg><use href="#i-folder"/></svg>数据与备份</div>'
    + '<div class="hint">数据库 <span class="mono">data/knowledge.sqlite</span> · 产出文件在 <span class="mono">文件库\\</span></div>'
    + '<div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-sm" id="sBackup">一键备份整库</button>'
    + '<button class="btn btn-sm" id="sLib">去文件库页恢复/下载</button></div></div>'
    + '</div>';

  const post = (body, out) => api('/settings', { method: 'POST', body }).then(r => { if (out) $(out).textContent = '已保存'; return r; });
  const rds = $('#rdSetSave'); if (rds) rds.onclick = async () => {
    state.reader = Object.assign({}, state.reader, { theme: $('#rdSetTheme').value, size: Math.max(12, Math.min(32, +$('#rdSetSize').value || 17)), font: $('#rdSetFont').value });
    saveReaderCfg();
    $('#rdSetOut').textContent = '已保存';
    toast('阅读外观已保存');
  };
  $('#saveFeatures').onclick = async () => {
    await post({ features: { combine_max: +$('#fCombine').value || 24, autobuild_limit: +$('#fAuto').value || 80, graph_limit: +$('#fGraph').value || 320, storm_deep: $('#fStorm').checked, open_browser: $('#fBrowser').checked } }, '#featOut');
    toast('已保存生成默认值');
  };
  $('#saveExports').onclick = async () => {
    await post({ exports: { dir: $('#xDir').value.trim() || '01_文本导出', format: $('#xFormat').value, include_meta: $('#xMeta').checked, split_by_category: $('#xSplit').checked, graph_on_export: $('#xGraph').checked } });
    toast('已保存导出设置');
  };
  $('#saveEngines').onclick = async () => {
    await post({ engines: { python: $('#epPython').value.trim(), ffmpeg: $('#epFfmpeg').value.trim(), ytdlp: $('#epYtdlp').value.trim(), models_dir: $('#epModels').value.trim(), whisper_model: $('#epModel').value, whisper_device: $('#epDevice').value } });
    toast('已保存引擎设置'); renderSettings(c);
  };
  $('#sSave').onclick = async () => {
    const body = { llm: { base_url: $('#sBase').value.trim(), model: $('#sModel').value.trim(), temperature: +$('#sTemp').value } };
    if ($('#sKey').value.trim()) body.llm.api_key = $('#sKey').value.trim();
    await api('/settings', { method: 'POST', body });
    toast('AI 配置已保存'); checkHealth();
  };
  $('#sTest').onclick = async () => {
    $('#sTestOut').innerHTML = '<span class="spin"></span> 测试中…';
    const r = await api('/settings/test', { method: 'POST', body: {} });
    $('#sTestOut').innerHTML = r.ok ? '<span style="color:var(--ok)">✓ ' + esc(r.message) + '</span>' : '<span style="color:var(--danger)">✕ ' + esc(r.message) + '</span>';
  };
  $('#sExport').onclick = async () => {
    $('#sExportOut').innerHTML = '<span class="spin"></span> 导出中…';
    const r = await api('/export', { method: 'POST', body: {} });
    $('#sExportOut').textContent = '已导出 ' + r.count + ' 篇 → ' + r.path; toast('导出完成');
  };
  $('#sGraph').onclick = async () => {
    try { const r = await api('/graph/export', { method: 'POST', body: {} }); toast('已导出：' + r.html); }
    catch (err) { toast(err.message, 'err'); }
  };
  const woPick = $('#wOutPick');
  if (woPick) woPick.onclick = () => {
    state.pickFolderCallback = (p) => { const i = $('#wOut'); if (i) i.value = p; };
    pickFolder('');
  };
  const woReset = $('#wOutReset');
  if (woReset) woReset.onclick = () => { const i = $('#wOut'); if (i) i.value = ''; };
  const woSave = $('#wOutSave');
  if (woSave) woSave.onclick = async () => {
    const r = await post({ workspace: { output_dir: $('#wOut').value.trim() } }, '#wOutMsg');
    const eff = $('#wOutEff'); if (eff && r && r.output_dir) eff.textContent = '当前生效：' + r.output_dir;
    toast('产出目录已更新');
  };
  $('#sOut').onclick = () => setView('outputs');
  $('#sBackup').onclick = async () => {
    try { const r = await api('/backup/export', { method: 'POST', body: {} }); toast('备份完成：' + r.path); }
    catch (err) { toast(err.message, 'err'); }
  };
  $('#sLib').onclick = () => setView('outputs');
  // 文件夹穿透扫描（原「文件库」的功能，移入设置）
  const scanHost = document.createElement('div');
  scanHost.id = 'setScan'; scanHost.style.marginTop = '16px';
  c.appendChild(scanHost);
  try { renderFiles(scanHost); } catch (err) { }
}

/* ================= 文件工作台 ================= */
const KIND_LABEL = { text: '文本', docx: 'Word', subtitle: '字幕', markdown: 'Markdown' };

function fmtSize(n) {
  if (!n) return '0 B';
  if (n < 1024) return n + ' B';
  if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
  return (n / 1048576).toFixed(2) + ' MB';
}
function fmtStamp(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  const p = x => String(x).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

async function pickFolder(startPath = '') {
  const d = openDialog('选择文件夹', `<div class="dirpick">
      <div class="dp-bar"><button class="btn btn-sm" id="dpUp">↑ 上级</button>
      <span class="mono dp-path" id="dpPath">—</span></div>
      <div class="dp-list" id="dpList"><div class="empty"><span class="spin"></span> 读取中…</div></div>
      <div class="hint" style="margin-top:10px">只能看到文件夹；扫描时会递归穿透全部子文件夹。</div>
    </div>`, [
    { text: '取消' },
    {
      text: '使用当前文件夹', cls: 'btn-primary', onClick: (m, close) => {
        const p = $('#dpPath', m).textContent;
        if (!p || p === '—') return toast('请先进入一个文件夹', 'warn');
        close(); state.pickFolderCallback && state.pickFolderCallback(p);
      }
    }]);
  let cur = startPath;
  const load = async (path) => {
    $('#dpList', d.mask).innerHTML = `<div class="empty"><span class="spin"></span> 读取中…</div>`;
    try {
      const r = await api('/dirs', { method: 'POST', body: { path } });
      cur = r.path || '';
      $('#dpPath', d.mask).textContent = cur || '（选择磁盘或常用位置）';
      $('#dpUp', d.mask).disabled = !r.parent;
      $('#dpUp', d.mask).onclick = r.parent ? () => load(r.parent) : null;
      const list = $('#dpList', d.mask);
      if (!r.dirs.length) { list.innerHTML = `<div class="empty">该文件夹下没有子文件夹</div>`; return; }
      list.innerHTML = r.dirs.map(x => `<div class="dp-item" data-p="${esc(x.path)}"><svg><use href="#i-folder"/></svg><span>${esc(x.name)}</span>
        <span class="dp-sub">${esc(x.path)}</span></div>`).join('');
      list.querySelectorAll('.dp-item').forEach(it => it.ondblclick = () => load(it.dataset.p));
      list.querySelectorAll('.dp-item').forEach(it => it.onclick = () => {
        list.querySelectorAll('.dp-item').forEach(x => x.classList.remove('sel'));
        it.classList.add('sel');
      });
      list.querySelectorAll('.dp-item').forEach(it => it.onclick = (e) => {
        if (it.classList.contains('sel')) { load(it.dataset.p); return; }
        list.querySelectorAll('.dp-item').forEach(x => x.classList.remove('sel'));
        it.classList.add('sel');
      });
    } catch (err) { $('#dpList', d.mask).innerHTML = `<div class="empty">${esc(err.message)}</div>`; }
  };
  load(startPath);
}

async function renderFiles(c) {
  const f = state.files;
  c.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <div class="panel-title"><svg><use href="#i-folder"/></svg>文件夹穿透扫描</div>
      <div class="scanbar">
        <input id="fRoot" class="mono" placeholder="选择或粘贴文件夹路径，例如 D:\\01\\转移\\下载exe\\workspace\\下载" value="${esc(f.root)}">
        <button class="btn" id="fPick"><svg><use href="#i-folder"/></svg>选择</button>
        <button class="btn btn-primary" id="fScan"><svg><use href="#i-search"/></svg>扫描</button>
      </div>
      <div class="hint" style="margin-top:10px">支持 txt / md / srt / vtt / ass / lrc / log / csv / json / yaml / html / docx（Word 正文与图片）。自动跳过系统目录与 node_modules。</div>
    </div>
    <div id="fResult"></div>`;
  state.pickFolderCallback = (p) => { $('#fRoot').value = p; state.files.root = p; doScan(); };
  $('#fPick').onclick = () => pickFolder(state.files.root);
  $('#fScan').onclick = () => { state.files.root = $('#fRoot').value.trim(); doScan(); };
  $('#fRoot').addEventListener('keydown', e => { if (e.key === 'Enter') { state.files.root = e.target.value.trim(); doScan(); } });
  renderFileResult();
}

async function doScan() {
  const root = state.files.root;
  if (!root) return toast('请先选择文件夹', 'warn');
  const box = $('#fResult');
  box.innerHTML = `<div class="card"><div class="empty"><span class="spin"></span> 正在穿透扫描…</div></div>`;
  try {
    const r = await api('/scan', { method: 'POST', body: { root } });
    state.files.list = r.files;
    state.files.root = r.root;
    state.files.groupBy = state.files.groupBy || 'folder';
    state.selection = new Set(r.files.filter(x => !x.imported).map(x => x.path));
    renderFileResult(r);
    toast(`扫描到 ${r.count} 个文件（新增 ${r.new}）`);
  } catch (e) {
    box.innerHTML = `<div class="card"><div class="empty">${esc(e.message)}</div></div>`;
  }
}

function renderFileResult(r) {
  const box = $('#fResult'); if (!box) return;
  const list = state.files.list;
  if (!list.length) {
    box.innerHTML = `<div class="card"><div class="empty">${r ? '这个文件夹里没有可导入的文本类文件' : '选择文件夹后点「扫描」'}</div></div>`;
    return;
  }
  const by = state.files.groupBy || 'folder';
  const totalSize = list.reduce((s, x) => s + x.size, 0);
  box.innerHTML = `
    <div class="card">
      <div class="file-head">
        <div class="fh-left">
          <div class="section-title" style="margin:0">扫描结果 <span class="count">${list.length} 个 · ${fmtSize(totalSize)}</span></div>
        </div>
        <div class="fh-right">
          <div class="seg" id="grpSeg">
            <button class="${by === 'folder' ? 'on' : ''}" data-g="folder">按文件夹</button>
            <button class="${by === 'date' ? 'on' : ''}" data-g="date">按日期</button>
            <button class="${by === 'name' ? 'on' : ''}" data-g="name">按名称</button>
          </div>
          <button class="btn btn-sm" id="selAll">全选</button>
          <button class="btn btn-sm" id="selNew">只选新增</button>
          <button class="btn btn-sm" id="selNone">清空</button>
        </div>
      </div>
      <div class="file-list" id="fileList"></div>
      <div class="bulkbar" id="bulkbar"></div>
    </div>`;
  $$('#grpSeg button').forEach(b => b.onclick = () => { state.files.groupBy = b.dataset.g; renderFileResult(); });
  $('#selAll').onclick = () => { state.selection = new Set(list.map(x => x.path)); paintFiles(); };
  $('#selNew').onclick = () => { state.selection = new Set(list.filter(x => !x.imported).map(x => x.path)); paintFiles(); };
  $('#selNone').onclick = () => { state.selection = new Set(); paintFiles(); };
  paintFiles();
}

function paintFiles() {
  const list = state.files.list;
  const by = state.files.groupBy || 'folder';
  const groups = {};
  for (const x of list) {
    let k;
    if (by === 'folder') k = x.folder || '（根目录）';
    else if (by === 'date') k = fmtStamp(x.mtime).slice(0, 10) || '未知日期';
    else k = (x.name[0] || '#').toUpperCase();
    (groups[k] = groups[k] || []).push(x);
  }
  const keys = Object.keys(groups).sort((a, b) => {
    if (by === 'date') return b.localeCompare(a);
    return a.localeCompare(b, 'zh');
  });
  const rows = keys.map(k => {
    const items = groups[k];
    const allSel = items.every(x => state.selection.has(x.path));
    return `<div class="fgroup">
      <div class="fg-head" data-g="${esc(k)}">
        <span class="fg-toggle">▾</span>
        <span class="fg-name">${esc(k)}</span>
        <span class="fg-n">${items.length} 个</span>
        <label class="fg-check"><input type="checkbox" data-group="${esc(k)}" ${allSel ? 'checked' : ''}> 整组</label>
      </div>
      <div class="fg-body">${items.map(x => fileRow(x)).join('')}</div>
    </div>`;
  }).join('');
  const box = $('#fileList');
  box.innerHTML = rows || `<div class="empty">没有文件</div>`;
  box.querySelectorAll('.frow').forEach(row => {
    const cb = row.querySelector('input[type=checkbox]');
    cb.onchange = () => {
      if (cb.checked) state.selection.add(row.dataset.path);
      else state.selection.delete(row.dataset.path);
      paintBulkbar();
    };
    row.onclick = (e) => {
      if (e.target.tagName === 'INPUT' || e.target.closest('.fopt')) return;
      if (cb.checked) state.selection.delete(row.dataset.path); else state.selection.add(row.dataset.path);
      cb.checked = !cb.checked;
      paintBulkbar();
    };
    row.querySelectorAll('[data-prev]').forEach(b => b.onclick = (e) => { e.stopPropagation(); previewDisk(row.dataset.path); });
  });
  box.querySelectorAll('.fg-head').forEach(h => {
    h.querySelector('.fg-toggle').onclick = (e) => {
      e.stopPropagation();
      const g = h.parentElement;
      g.classList.toggle('collapsed');
      h.querySelector('.fg-toggle').textContent = g.classList.contains('collapsed') ? '▸' : '▾';
    };
    h.querySelector('input').onchange = (e) => {
      const items = groups[h.dataset.g];
      items.forEach(x => e.target.checked ? state.selection.add(x.path) : state.selection.delete(x.path));
      paintFiles();
    };
  });
  paintBulkbar();
}

function fileRow(x) {
  const sel = state.selection.has(x.path);
  const tag = x.imported
    ? (x.changed ? `<span class="pill run">已导入·有更新</span>` : `<span class="pill done">已导入</span>`)
    : `<span class="pill wait">新文件</span>`;
  return `<div class="frow ${sel ? 'sel' : ''}" data-path="${esc(x.path)}">
    <input type="checkbox" ${sel ? 'checked' : ''}>
    <div class="fmeta">
      <div class="fname">${esc(x.name)} ${tag}</div>
      <div class="fsub">${esc(x.ext || '')} · ${fmtSize(x.size)} · ${fmtStamp(x.mtime)}${x.folder ? ' · ' + esc(x.folder) : ''}</div>
    </div>
    <div class="fopt"><button class="btn btn-sm btn-ghost" data-prev="1">预览</button></div>
  </div>`;
}

function paintBulkbar() {
  const bar = $('#bulkbar'); if (!bar) return;
  const n = state.selection.size;
  const selList = state.files.list.filter(x => state.selection.has(x.path));
  const imported = selList.filter(x => x.imported).length;
  $('#fileList').querySelectorAll('.frow').forEach(r => {
    r.classList.toggle('sel', state.selection.has(r.dataset.path));
    const cb = r.querySelector('input');
    if (cb) cb.checked = state.selection.has(r.dataset.path);
  });
  bar.innerHTML = `<span class="bulk-count">已选 <b>${n}</b> 个${imported ? `（其中 ${imported} 个已导入）` : ''}</span>
    <div class="spacer"></div>
    <label class="field-inline">导入到分类
      <select id="impCat">${catOptions('')}</select></label>
    <button class="btn btn-primary btn-sm" id="doImport" ${n ? '' : 'disabled'}><svg><use href="#i-download"/></svg>批量导入（${n}）</button>`;
  const catSel = $('#impCat');
  if (catSel && state.lastImportCat) catSel.value = state.lastImportCat;
  catSel.onchange = () => { state.lastImportCat = catSel.value; };
  $('#doImport').onclick = async () => {
    const paths = selList.map(x => x.path);
    const btn = $('#doImport');
    btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 强制查重中…';
    try {
      const r = await apiImportWithReview('/import', {
        paths, root: state.files.root,
        category_id: catSel.value ? +catSel.value : null,
      }, { subtitle: `文件工作台 · 已选 ${paths.length} 个文件` });
      if (!r) { toast('已取消导入，没有写入任何内容'); paintBulkbar(); return; }
      toast(importResultToast(r));
      await loadCategories();
      await doScan();
    } catch (e) { toast(e.message, 'err'); paintBulkbar(); }
  };
}

function catOptions(val) {
  const flat = (state.categories.flat || []).filter(c => c.id !== 'none');
  return `<option value="">未分类</option>` + flat.map(c =>
    `<option value="${c.id}" ${val == c.id ? 'selected' : ''}>${c.parent_id ? '　└ ' : ''}${esc(c.name)}</option>`).join('');
}

async function previewDisk(path) {
  const d = openDialog('文件预览', `<div class="empty"><span class="spin"></span> 读取中…</div>`, [
    { text: '关闭' },
    {
      text: '导入这一篇', cls: 'btn-primary', onClick: async (m, close) => {
        try {
          const r = await apiImportWithReview('/import', { paths: [path], root: state.files.root }, {
            subtitle: '文件工作台 · 单个文件预览'
          });
          if (!r) { toast('已取消导入，没有写入任何内容'); return; }
          toast(importResultToast(r)); close(); await loadCategories(); await doScan();
        } catch (e) { toast(e.message, 'err'); }
      }
    }]);
  try {
    const r = await api('/file/preview', { method: 'POST', body: { path } });
    d.body.innerHTML = `<div class="chip-row">
        <span class="chip">${KIND_LABEL[r.kind] || r.kind}</span>
        <span class="chip">${r.chars} 字</span>
        <span class="chip">${fmtSize(r.size)}</span>
        <span class="chip">${fmtStamp(r.mtime)}</span></div>
      <div class="mono hint" style="margin:6px 0 12px;word-break:break-all">${esc(r.path)}</div>
      ${r.images && r.images.length ? `<div class="imgstrip"><span class="hint">内嵌图片 ${r.images.length} 张</span>${r.images.slice(0, 6).map(iv => `<span class="imgtag" data-img="${esc(iv.name)}">${esc(iv.name)}</span>`).join('')}</div>` : ''}
      <div class="doc preview-doc">${md(r.text)}</div>
      ${r.truncated ? `<div class="hint" style="margin-top:10px">仅预览前 6000 字，导入后保留全文。</div>` : ''}`;
    d.body.querySelectorAll('[data-img]').forEach(t => t.onclick = async () => {
      const ir = await api('/file/image', { method: 'POST', body: { path, name: t.dataset.img } });
      openDialog('图片预览', `<img src="${ir.data_url}" style="max-width:100%;border-radius:10px">`, [{ text: '关闭', cls: 'btn-primary' }]);
    });
  } catch (e) { d.body.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}

/* ================= 沉浸阅读（多标签 + 彩色排版） ================= */
const READER_THEMES = {
  day: { name: '白天', bg: '#ffffff', fg: '#1d1f24', muted: '#6b7280', border: '#e6e8ec', surface: '#f6f7f9', accent: '#2f7cf6' },
  night: { name: '夜读', bg: '#15171c', fg: '#d5d9e2', muted: '#8b93a3', border: '#24262d', surface: '#1c1f26', accent: '#6aa8ff' },
  paper: { name: '纸感', bg: '#fbf6ea', fg: '#3b3427', muted: '#847a66', border: '#e8dfcb', surface: '#f5efdf', accent: '#a06a2c' },
  mist: { name: '雾青', bg: '#eef5f4', fg: '#2a3a38', muted: '#5d7471', border: '#d8e5e3', surface: '#e4efed', accent: '#2c7f74' },
};
const READER_FONTS = { system: '系统默认', song: '宋体 · 衬线', kai: '楷体', hei: '黑体 · 苹方', mono: '等宽' };
const READER_FONT_CSS = {
  system: "-apple-system,'SF Pro Text','PingFang SC','Microsoft YaHei',sans-serif",
  song: "'Songti SC',SimSun,serif", kai: "'Kaiti SC',KaiTi,serif",
  hei: "'PingFang SC','Microsoft YaHei',sans-serif", mono: "'SF Mono',Consolas,monospace"
};
function readerDefaults() { return { theme: 'day', size: 17, font: 'system', bg: '', fg: '', width: 760, lineHeight: 1.9 }; }
function readerResolved() {
  const r = Object.assign(readerDefaults(), state.reader || {});
  const th = READER_THEMES[r.theme] || READER_THEMES.day;
  const bg = r.theme === 'custom' ? (r.bg || '#fbf6ea') : th.bg;
  const fg = r.theme === 'custom' ? (r.fg || '#3b3427') : th.fg;
  return { r, th, bg, fg };
}
function saveReaderCfg() {
  const r = state.reader || {};
  const body = { theme: r.theme || 'day', size: +r.size || 17, font: r.font || 'system', bg: r.bg || '', fg: r.fg || '', width: +r.width || 760, lineHeight: +r.lineHeight || 1.9 };
  api('/settings', { method: 'POST', body: { reader: body } }).catch(() => { });
  try { localStorage.setItem('zp_reader', JSON.stringify(body)); } catch (e) { }
}

async function openTab(entryId) {
  const id = +entryId;
  if (!state.tabs.includes(id)) state.tabs.push(id);
  state.activeTab = id;
  if (state.view !== 'reader') { setView('reader'); return; }
  renderReader($('#content'));
}
function closeTab(id) {
  state.tabs = state.tabs.filter(x => x !== id);
  if (state.activeTab === id) state.activeTab = state.tabs[state.tabs.length - 1] || null;
  renderReader($('#content'));
}

async function renderReader(c) {
  if (!state.tabs.length) {
    const data = await api('/entries?limit=30&brief=1');
    if (data.entries.length) state.tabs = data.entries.slice(0, 3).map(e => e.id);
    state.activeTab = state.tabs[0] || null;
  }
  const [all, detail] = await Promise.all([
    api('/entries?limit=500&brief=1'),
    state.activeTab ? api('/entries/' + state.activeTab) : Promise.resolve(null),
  ]);
  const map = new Map(all.entries.map(e => [e.id, e]));
  const rr = readerResolved(); const r = rr.r;
  c.innerHTML = `
    <div class="reader" style="--rd-bg:${rr.bg};--rd-fg:${rr.fg};--rd-size:${r.size}px;--rd-lh:${r.lineHeight};--rd-max:${r.width}px;--rd-font:${READER_FONT_CSS[r.font] || READER_FONT_CSS.system};--rd-muted:${rr.th.muted};--rd-border:${rr.th.border};--rd-surface:${rr.th.surface};--rd-link:${rr.th.accent}">
      <div class="rd-tabs">
        <div class="rd-tablist">
          ${state.tabs.map(id => {
            const e = map.get(id) || { title: '（已删除）' };
            return `<div class="rd-tab ${state.activeTab === id ? 'active' : ''}" data-tab="${id}">
              <span class="rt-title">${esc(e.title.slice(0, 20))}</span>
              <span class="rt-x" data-close="${id}">×</span></div>`;
          }).join('') || '<span class="hint" style="padding:8px 12px">没有打开的文档</span>'}
        </div>
        <div class="rd-right">
          <select id="rdAdd" class="rd-sel"><option value="">＋ 打开文档…</option>
            ${all.entries.map(e => `<option value="${e.id}">${esc(e.title.slice(0, 40))}</option>`).join('')}
          </select>
          <div class="seg" id="rdTheme">${Object.entries(READER_THEMES).map(([k, v]) => `<button class="${r.theme === k ? 'on' : ''}" data-t="${k}" title="${v.name}主题">${v.name}</button>`).join('')}<button class="${r.theme === 'custom' ? 'on' : ''}" data-t="custom" title="自定义背景色 / 文字色">自定义</button></div>
          <select id="rdFont" class="rd-sel" title="字体">${Object.entries(READER_FONTS).map(([k, v]) => `<option value="${k}" ${r.font === k ? 'selected' : ''}>${v}</option>`).join('')}</select>
          <div class="seg" id="rdSize"><button data-s="-1" title="字号减小">A-</button><span class="rd-size-num">${r.size}</span><button data-s="1" title="字号增大">A+</button></div>
          <button class="btn btn-sm" id="rdCustom" title="自定义背景色 / 文字色 / 字号 / 行距 / 宽度"><svg><use href="#i-gear"/></svg>外观</button>
          <button class="btn btn-sm rd-back" id="rdBack"><svg><use href="#i-back"/></svg>退出阅读</button>
          <button class="btn btn-sm" id="rdExport"><svg><use href="#i-download"/></svg>导出</button>
        </div>
      </div>
      <div class="rd-paper" id="rdPaper" style="background:${rr.bg};color:${rr.fg};border-color:${rr.th.border};max-width:${r.width}px;font-family:${READER_FONT_CSS[r.font] || READER_FONT_CSS.system}">
        ${detail ? readerHtml(detail) : `<div class="detail-empty"><svg><use href="#i-book"/></svg><div>从右上角打开一篇文档开始阅读</div></div>`}
      </div>
    </div>`;
  // 绑定
  $$('.rd-tab', c).forEach(t => t.onclick = () => { state.activeTab = +t.dataset.tab; renderReader($('#content')); });
  $$('[data-close]', c).forEach(x => x.onclick = (e) => { e.stopPropagation(); closeTab(+x.dataset.close); });
  $('#rdAdd').onchange = e => { if (e.target.value) openTab(e.target.value); };
  $$('#rdTheme button', c).forEach(b => b.onclick = () => {
    if (b.dataset.t === 'custom') { openReaderCustomDialog(); return; }
    state.reader.theme = b.dataset.t; state.reader.bg = ''; state.reader.fg = '';
    saveReaderCfg(); renderReader($('#content'));
  });
  const rf = $('#rdFont'); if (rf) rf.onchange = () => { state.reader.font = rf.value; saveReaderCfg(); renderReader($('#content')); };
  $$('#rdSize button', c).forEach(b => b.onclick = () => {
    state.reader.size = Math.max(12, Math.min(32, (+state.reader.size || 17) + (+b.dataset.s)));
    saveReaderCfg(); renderReader($('#content'));
  });
  const rc = $('#rdCustom'); if (rc) rc.onclick = () => openReaderCustomDialog();
  $('#rdExport').onclick = () => { if (state.activeTab) exportEntries([state.activeTab], 'docx', ''); };
  const _rb = $('#rdBack'); if (_rb) _rb.onclick = () => exitReader();
  if (detail) bindReaderTools(detail);
}
function openReaderCustomDialog() {
  const rr = readerResolved(); const r = rr.r;
  const dlg = openDialog('阅读外观 · 自定义', `
    <div class="rdc-grid">
      <label class="field small"><span>背景色</span><div class="rdc-color"><input type="color" id="rdcBg" value="${rr.bg}"><input id="rdcBgHex" class="mono" value="${rr.bg}"></div></label>
      <label class="field small"><span>文字色</span><div class="rdc-color"><input type="color" id="rdcFg" value="${rr.fg}"><input id="rdcFgHex" class="mono" value="${rr.fg}"></div></label>
      <label class="field small"><span>字体</span><select id="rdcFont">${Object.entries(READER_FONTS).map(([k, v]) => `<option value="${k}" ${r.font === k ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <label class="field small"><span>字号（12–32）</span><input id="rdcSize" type="number" min="12" max="32" value="${r.size}"></label>
      <label class="field small"><span>行距（1.2–3）</span><input id="rdcLh" type="number" step="0.1" min="1.2" max="3" value="${r.lineHeight}"></label>
      <label class="field small"><span>正文宽度（640–1000）</span><input id="rdcWidth" type="number" min="640" max="1000" step="20" value="${r.width}"></label>
    </div>
    <div class="hint" style="margin-top:10px">也可以在左侧「新会话」里直接对它说，例如：“把阅读背景改成米黄，文字颜色黑色，字号调大一点”。</div>`, [
    { text: '取消' },
    { text: '保存外观', cls: 'btn-primary', onClick: (m, close) => {
        state.reader = Object.assign({}, state.reader, {
          theme: 'custom', bg: $('#rdcBg', m).value, fg: $('#rdcFg', m).value, font: $('#rdcFont', m).value,
          size: Math.max(12, Math.min(32, +$('#rdcSize', m).value || 17)),
          lineHeight: Math.max(1.2, Math.min(3, +$('#rdcLh', m).value || 1.9)),
          width: Math.max(640, Math.min(1000, +$('#rdcWidth', m).value || 760)),
        });
        saveReaderCfg(); close();
        if (state.view === 'reader') renderReader($('#content'));
        toast('阅读外观已保存');
    } }
  ]);
  const bind = (cId, hId) => {
    const cEl = $('#' + cId, dlg.mask), hEl = $('#' + hId, dlg.mask); if (!cEl) return;
    cEl.oninput = () => { hEl.value = cEl.value; };
    hEl.oninput = () => { if (/^#[0-9a-fA-F]{6}$/.test(hEl.value.trim())) cEl.value = hEl.value.trim(); };
  };
  bind('rdcBg', 'rdcBgHex'); bind('rdcFg', 'rdcFgHex');
}

function readerHtml(e) {
  return `<article class="rd-article">
    <header class="rd-head">
      <div class="rd-kicker">${esc(srcLabel(e.source_type))} · ${esc((e.created_at || '').slice(0, 10))}</div>
      <h1>${esc(e.title)}</h1>
      <div class="rd-meta">
        <span>${words(e.word_count)} 字</span>
        <span>v${e.current_version}</span>
        ${e.author ? `<span>${esc(e.author)}</span>` : ''}
        ${e.platform ? `<span>${esc(e.platform)}</span>` : ''}
        ${(e.tags || []).slice(0, 4).map(t => `<span class="tag">${esc(t)}</span>`).join('')}
      </div>
      ${speakerBlock(e)}
      <div class="rd-tools">
        <button class="btn btn-sm" data-rd="copy">复制全文</button>
        <button class="btn btn-sm" data-rd="edit">编辑</button>
        <button class="btn btn-sm" data-rd="clean">去口水话</button>
        <button class="btn btn-sm" data-rd="mind">生成导图</button>
        <button class="btn btn-sm" data-rd="platform">平台脚本</button>
        <button class="btn btn-sm" data-rd="spk">核对人物</button>
        <button class="btn btn-sm" data-rd="select">勾选</button>
      </div>
    </header>
    <div class="rd-body">${md(e.content)}</div>
    ${mediaBlock(e)}
    <footer class="rd-foot">— 读完 · ${words(e.word_count)} 字 —</footer>
  </article>`;
}

/* 原文附带的图片 / 视频（X 帖子等采集来的媒体） */
function mediaBlock(e) {
  const ms = (e.media || []).filter(m => m.exists && m.url_local);
  if (!ms.length) return '';
  const card = (m) => m.kind === 'image'
    ? `<a class="rd-media-item" href="${esc(m.url_local)}" target="_blank" rel="noreferrer">
         <img src="${esc(m.url_local)}" alt="${esc(m.alt || '')}" loading="lazy">
         ${m.alt ? `<span class="rd-media-cap">${esc(m.alt)}</span>` : ''}</a>`
    : `<div class="rd-media-item"><video src="${esc(m.url_local)}" controls preload="metadata"></video>
         <span class="rd-media-cap">${esc(m.alt || '视频')}</span></div>`;
  return `<div class="rd-media">
    <div class="rd-media-h">原文附带媒体 · ${ms.length}</div>
    <div class="rd-media-grid">${ms.map(card).join('')}</div>
  </div>`;
}

/* 文本里的说话人 / 观点来源 */
function speakerBlock(e) {
  const sp = e.speakers || [];
  const attr = (e.attribution || '').trim();
  if (!sp.length && !attr) {
    return `<div class="spkbox empty-spk"><span class="hint">未识别出说话人</span>
      <button class="btn btn-sm btn-ghost" data-spk="detect">识别说话人</button></div>`;
  }
  return `<div class="spkbox">
    <div class="spk-head"><svg><use href="#i-quote"/></svg>观点来源</div>
    ${attr ? `<div class="spk-attr">${esc(attr)}</div>` : ''}
    <div class="spk-chips">
      ${sp.map(s => `<span class="spkchip" data-spk-name="${esc(s.name)}" title="${esc(s.role || '未标注角色')} · 出现 ${s.count || 0} 次">
        <b>${esc(s.name)}</b>${s.role ? `<i>${esc(s.role)}</i>` : ''}${s.count ? `<em>${s.count}</em>` : ''}</span>`).join('')}
    </div>
    <div class="spk-foot">
      <button class="btn btn-sm btn-ghost" data-spk="detect">重新识别</button>
      <button class="btn btn-sm btn-ghost" data-spk="edit">人工核对</button>
    </div>
  </div>`;
}

function bindReaderTools(e) {
  const q = (k) => $(`[data-rd="${k}"]`, $('#rdPaper'));
  q('copy') && (q('copy').onclick = () => copyText(e.content));
  q('edit') && (q('edit').onclick = () => openEntryModal(e));
  q('clean') && (q('clean').onclick = () => doClean(e));
  q('mind') && (q('mind').onclick = () => doMind(e));
  q('platform') && (q('platform').onclick = () => doPlatform(e));
  q('spk') && (q('spk').onclick = () => editSpeakers(e));
  q('select') && (q('select').onclick = () => {
    if (state.selection.has(e.id)) state.selection.delete(e.id); else state.selection.add(e.id);
    toast(`已勾选 ${state.selection.size} 篇`);
  });
  bindSpeakerTools($('#rdPaper'), e);
}

function bindSpeakerTools(scope, e) {
  if (!scope) return;
  $$('[data-spk="detect"]', scope).forEach(b => b.onclick = () => redetectSpeakers(e));
  $$('[data-spk="edit"]', scope).forEach(b => b.onclick = () => editSpeakers(e));
  $$('[data-spk-name]', scope).forEach(c => c.onclick = () => showSpeaker(c.dataset.spkName));
}

async function redetectSpeakers(e) {
  try {
    const r = await api('/entries/' + e.id + '/speakers', {
      method: 'POST', body: { redetect: true, use_ai: true }
    });
    toast(`识别完成：${(r.speakers || []).length} 个人物 · ${r.mode === 'ai' ? 'AI' : '规则引擎'}`);
    state.currentEntryId = e.id;
    render();
    loadEntries();
  } catch (err) { toast(err.message, 'err'); }
}

function editSpeakers(e) {
  const cur = (e.speakers || []).map(s => `${s.name}${s.role ? '|' + s.role : ''}`).join('\n');
  const d = openDialog('核对人物与观点来源', `
    <div class="hint" style="margin-bottom:10px">每行一个人，格式 <span class="mono">姓名 | 角色</span>（角色可空）。角色如：主持人、嘉宾、作者、受访者。</div>
    <label class="field"><span>人物列表</span>
      <textarea id="spkList" rows="8" class="mono" placeholder="张三|嘉宾&#10;李四|主持人">${esc(cur)}</textarea></label>
    <label class="field"><span>观点来源说明（一句话，导出时会带上）</span>
      <input id="spkAttr" value="${esc(e.attribution || '')}" placeholder="如：本文主要为张三的观点，引用了李四的判断"></label>`,
    [{ text: '取消' }, {
      text: '保存', cls: 'btn-primary', onClick: async (m, close) => {
        const list = $('#spkList', m).value.split('\n').map(l => l.trim()).filter(Boolean).map(l => {
          const [name, role] = l.split(/[|｜]/);
          return { name: (name || '').trim(), role: (role || '').trim() };
        }).filter(x => x.name);
        try {
          await api('/entries/' + e.id + '/speakers', {
            method: 'POST', body: { speakers: list, attribution: $('#spkAttr', m).value.trim() }
          });
          close(); toast('已保存人物归属'); render(); loadEntries();
        } catch (err) { toast(err.message, 'err'); }
      }
    }]);
}

async function showSpeaker(name) {
  const d = openDialog('「' + name + '」说过的内容', `<div class="empty"><span class="spin"></span> 加载中…</div>`, [{ text: '关闭', cls: 'btn-primary' }]);
  try {
    const r = await api('/speakers/entries', { method: 'POST', body: { name } });
    if (!r.entries.length) { d.body.innerHTML = `<div class="empty">暂无收录</div>`; return; }
    d.body.innerHTML = `<div class="hint" style="margin-bottom:10px">共 ${r.entries.length} 篇提到「${esc(name)}」</div>
      <div class="spk-entries">${r.entries.map(e => `
        <div class="entry-item" data-eid="${e.id}">
          <div class="et">${esc(e.title)}</div>
          <div class="em"><span>${esc((e.created_at || '').slice(0, 10))}</span><span>${words(e.word_count)}字</span></div>
          <div class="es">${esc((e.attribution || e.summary || '').slice(0, 90))}</div>
        </div>`).join('')}</div>`;
    $$('[data-eid]', d.body).forEach(it => it.onclick = () => { d.close(); openTab(+it.dataset.eid); });
  } catch (err) { d.body.innerHTML = `<div class="empty">${esc(err.message)}</div>`; }
}

async function exportEntries(ids, fmt, name) {
  if (!ids || !ids.length) return toast('请先勾选要导出的文档', 'warn');
  const d = openDialog('导出文档', `
    <div class="field-row">
      <label class="field"><span>文件名</span><input id="exName" placeholder="留空自动生成" value="${esc(name || '')}"></label>
      <label class="field small"><span>格式</span><select id="exFmt">
        <option value="docx">Word (.docx)</option><option value="md">Markdown</option>
        <option value="txt">纯文本</option><option value="html">网页 (.html)</option></select></label>
    </div>
    <div class="hint">将导出 <b>${ids.length}</b> 篇到一个文件，保存到程序的 exports 文件夹。</div>`, [
    { text: '取消' },
    {
      text: '导出', cls: 'btn-primary', onClick: async (m, close) => {
        const btn = m.querySelector('.modal-foot .btn-primary');
        btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 导出中…';
        try {
          const r = await api('/export/entries', {
            method: 'POST', body: {
              entry_ids: ids, format: $('#exFmt', m).value, name: $('#exName', m).value.trim()
            }
          });
          close();
          openDialog('导出完成', `<div class="kv"><div class="k">文件</div><div class="mono" style="word-break:break-all">${esc(r.path)}</div>
            <div class="k">篇数</div><div>${r.count}</div><div class="k">格式</div><div>${r.format.toUpperCase()}</div></div>`,
            [{ text: '知道了' }, {
              text: '打开所在文件夹', cls: 'btn-primary', onClick: async () => {
                await api('/open', { method: 'POST', body: { path: r.path } });
              }
            }]);
        } catch (err) { toast(err.message, 'err'); btn.disabled = false; btn.textContent = '导出'; }
      }
    }]);
}

/* ================= 人物库（谁说的话） ================= */
async function renderSpeakers(c) {
  state.spkQuery = state.spkQuery || '';
  c.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <div class="panel-title"><svg><use href="#i-user"/></svg>人物库 · 按人名索引</div>
      <div class="scanbar">
        <input id="spkSearch" placeholder="搜索人名…" value="${esc(state.spkQuery)}">
        <button class="btn btn-primary" id="spkGo"><svg><use href="#i-search"/></svg>查找</button>
        <button class="btn" id="spkRebuild" title="重新扫描全库文本，只保留真实人名，清掉模型名/字段名/口头片段等噪声">重新识别人物</button>
      </div>
      <div class="hint" style="margin-top:10px">自动从全库文本识别人名（已过滤模型名、字段名、口语片段等噪声）。点一个人名，看 TA 出现在多少篇文章、出现多少次，并列出全部相关原文片段。</div>
    </div>
    <div class="spk-layout">
      <div class="spk-grid" id="spkGrid"><div class="empty"><span class="spin"></span> 加载中…</div></div>
      <div id="spkDetail" class="spk-detail"><div class="card"><div class="empty">左侧选一个人物，右侧列出 TA 的全部关联文本</div></div></div>
    </div>`;
  const run = async () => {
    const qs = state.spkQuery ? '?q=' + encodeURIComponent(state.spkQuery) : '';
    const r = await api('/speakers' + qs);
    const box = $('#spkGrid');
    if (!r.speakers.length) {
      box.innerHTML = `<div class="empty">${state.spkQuery ? '没有找到匹配的人名。' : '还没有人物数据。点击「重新识别人物」，或导入更多访谈/字幕/文章。'}</div>`;
      return;
    }
    box.innerHTML = r.speakers.map(s => `
      <div class="spk-card" data-name="${esc(s.name)}">
        <div class="sc-avatar">${esc((s.name || '?').slice(0, 1))}</div>
        <div class="sc-main">
          <div class="sc-name">${esc(s.name)} ${s.role ? `<span class="chip mini">${esc(s.role)}</span>` : ''}</div>
          <div class="sc-stat">${s.entries} 篇文章 · 出现 ${s.speaks} 次 · ${s.cat_count || 0} 个分类 · ${words(s.words)} 字</div>
        </div>
      </div>`).join('');
    $$('.spk-card', box).forEach(card => card.onclick = () => {
      $$('.spk-card', box).forEach(x => x.classList.toggle('on', x === card));
      loadSpeakerDetail(card.dataset.name);
    });
  };
  $('#spkGo').onclick = () => { state.spkQuery = $('#spkSearch').value.trim(); run(); };
  $('#spkSearch').addEventListener('keydown', e => { if (e.key === 'Enter') { state.spkQuery = e.target.value.trim(); run(); } });
  $('#spkRebuild').onclick = async () => {
    if (!confirm('重新识别全库文本中的人名？将清掉旧的自动识别人物，只保留人工添加的记录，然后重新扫描。')) return;
    const b = $('#spkRebuild'); b.disabled = true; b.textContent = '识别中…';
    try {
      const r = await api('/speakers/rebuild', { method: 'POST', body: {} });
      toast(`已重新识别：扫描 ${r.entries} 篇，得到 ${r.speakers} 个人名、${r.speaker_rows} 处关联`);
      await run();
    } catch (e) { toast(e.message, 'err'); }
    finally { b.disabled = false; b.textContent = '重新识别人物'; }
  };
  await run();
}

async function loadSpeakerDetail(name) {
  const box = $('#spkDetail');
  if (!box) return;
  box.innerHTML = `<div class="card"><div class="empty"><span class="spin"></span> 读取中…</div></div>`;
  const r = await api('/speakers/entries', { method: 'POST', body: { name } });
  const totalHits = r.entries.reduce((a, e) => a + (e.hits || 0), 0);
  const cats = [...new Set(r.entries.map(e => e.category_name || '未分类'))];
  const hi = (txt) => esc(txt || '').split(esc(name)).join(`<mark>${esc(name)}</mark>`);
  box.innerHTML = `<div class="card">
    <div class="section-title">「${esc(name)}」人物档案 <span class="count">${r.entries.length} 篇文章 · ${totalHits} 次出现 · ${cats.length} 个分类</span></div>
    <div class="spk-cats">${cats.map(c => `<span class="chip mini">${esc(c)}</span>`).join('')}</div>
    <div class="spk-entries">${r.entries.map(e => `
      <div class="entry-item spk-entry" data-eid="${e.id}">
        <div class="et">${esc(e.title)}</div>
        <div class="em"><span class="badge-src ${e.source_type}">${srcLabel(e.source_type)}</span>
          <span>${esc(e.category_name || '未分类')}</span><span>出现 ${e.hits || 0} 次</span><span>${words(e.word_count)}字</span></div>
        <div class="es">${hi(e.snippet)}</div>
        <div class="spk-open"><button class="btn btn-sm" data-open="${e.id}">打开全文</button></div>
      </div>`).join('')}</div>
    <div style="margin-top:12px"><button class="btn btn-sm" id="spkExport"><svg><use href="#i-download"/></svg>导出这些内容</button></div>
  </div>`;
  $$('#spkDetail [data-open]').forEach(btn => btn.onclick = (ev) => { ev.stopPropagation(); openTab(+btn.dataset.open); });
  $('#spkExport').onclick = () => exportEntries(r.entries.map(e => e.id), 'docx', name + ' · 人物关联合集');
}

/* ================= 内容流水线（多 Agent 协作标准 MAS-1.1） ================= */
async function renderPipeline(c) {
  const data = await api('/mas/projects');
  state.mas = state.mas || {};
  state.mas.data = data;
  c.innerHTML = `
    <div class="mas-wrap">
      <div class="mas-left">
        <div class="card">
          <div class="panel-title"><svg><use href="#i-flow"/></svg>内容流水线</div>
          <div class="hint" style="margin:8px 0 12px">MAS-1.1：素材 → 简报 → 母稿 → 平台卡 → 质检 → 发布清单。每个交接物先过机械闸门才允许往下走，不合格打回重做，最多 2 次。</div>
          <div class="mas-new">
            <input id="masTitle" placeholder="项目名，如：AI 提效实测 12 月">
            <select id="masDomain">${data.domains.map(d => `<option value="${d.id}">${esc(d.label)}</option>`).join('')}</select>
            <button class="btn btn-primary btn-sm" id="masCreate"><svg><use href="#i-plus"/></svg>新建</button>
          </div>
          <div class="hint" style="margin-top:8px">${data.projects.length} 个项目 · 闸门 G0–G6 · 口播按 ${data.charsPerSecond} 字/秒校字数</div>
        </div>
        <div id="masList" class="mas-list"></div>
      </div>
      <div class="mas-right" id="masDetail"><div class="card"><div class="empty">选择左侧项目，或新建一个</div></div></div>
    </div>`;
  $('#masCreate').onclick = async () => {
    const title = $('#masTitle').value.trim();
    if (!title) return toast('先写个项目名', 'warn');
    try {
      const r = await api('/mas/projects', { method: 'POST', body: { title, domain: $('#masDomain').value } });
      $('#masTitle').value = '';
      state.masSlug = r.slug;
      toast('项目已建：' + r.slug);
      render();
    } catch (e) { toast(e.message, 'err'); }
  };
  paintMasList();
  if (!state.masSlug && data.projects[0]) state.masSlug = data.projects[0].slug;
  if (state.masSlug) openMasProject(state.masSlug);
}

function paintMasList() {
  const box = $('#masList'); if (!box) return;
  const list = ((state.mas || {}).data || {}).projects || [];
  if (!list.length) {
    box.innerHTML = '<div class="card"><div class="empty">还没有项目。上面填个名字，选板块，点新建。</div></div>';
    return;
  }
  box.innerHTML = list.map(p => `
    <div class="mas-item ${state.masSlug === p.slug ? 'active' : ''}" data-slug="${esc(p.slug)}">
      <div class="mi-top"><b>${esc(p.title)}</b><span class="chip mini">${esc(p.domainLabel)}</span></div>
      <div class="mi-meta"><span>${p.stage} · ${esc(p.stageLabel)}</span><span>素材 ${p.materials}</span><span>母稿 ${words(p.masterChars)}字</span><span>卡 ${p.platformsOk}/${p.platformsTotal}</span></div>
    </div>`).join('');
  $$('.mas-item', box).forEach(it => it.onclick = () => {
    state.masSlug = it.dataset.slug;
    paintMasList();
    openMasProject(it.dataset.slug);
  });
}

async function openMasProject(slug) {
  const d = $('#masDetail'); if (!d) return;
  d.innerHTML = '<div class="card"><div class="empty"><span class="spin"></span> 读取项目…</div></div>';
  try {
    const st = await api('/mas/state?slug=' + encodeURIComponent(slug));
    state.masState = st;
    renderMasDetail(st);
  } catch (e) {
    d.innerHTML = '<div class="card"><div class="empty">' + esc(e.message) + '</div></div>';
  }
}

function renderMasDetail(st) {
  const d = $('#masDetail'); if (!d) return;
  const running = !!((state.mas || {}).running);
  const platChips = st.platforms.map(p => `<span class="pcard ${p.status.startsWith('ok') ? 'ok' : (p.exists ? 'warn' : '')}">${esc(p.label)}<i>${p.exists ? words(p.chars) + '字' : '未产出'}</i></span>`).join('');
  const gateChips = st.gates.map(g => `<span class="gate ${g.ok ? 'ok' : 'x'}" title="${esc((g.issues || []).join(' / ') || '通过')}">${g.id}</span>`).join('');
  const issueHtml = st.issues.length
    ? '<div class="mas-issues">' + st.issues.slice(0, 6).map(i => `<div class="mi-issue"><b>${i.gate}</b>${esc(i.text)}</div>`).join('') + '</div>'
    : '<div class="mas-ok">全部闸门通过，可以出发布清单。</div>';
  const mats = st.materials.length
    ? st.materials.map(m => `<div class="matrow"><span class="mid">${esc(m.id)}</span><span class="mt">${esc(m.title || m.claim)}</span><span class="chip mini">${esc(m.platform)}</span><span class="chip mini">${esc(m.trust)}</span></div>`).join('')
    : '<div class="hint">还没有素材卡。点「添加素材」，从文本库挑你自己的记录（一手素材，可信度 high）。</div>';
  d.innerHTML = `
    <div class="card">
      <div class="mas-head">
        <div>
          <div class="section-title" style="margin:0">${esc(st.title)} <span class="count">${esc(st.domainLabel)}</span></div>
          <div class="hint">当前阶段 ${st.stage} · ${esc(st.stageLabel)}</div>
        </div>
        <div class="spacer"></div>
        <button class="btn btn-sm" data-mas="materials">添加素材</button>
        <button class="btn btn-sm" data-mas="stage" data-stage="shaper">整形</button>
        <button class="btn btn-sm" data-mas="stage" data-stage="writer">成稿</button>
        <button class="btn btn-sm" data-mas="stage" data-stage="splitter">拆分</button>
        <button class="btn btn-sm" data-mas="stage" data-stage="critic">质检</button>
        <button class="btn btn-sm" data-mas="stage" data-stage="release">出清单</button>
        <button class="btn btn-primary btn-sm" data-mas="stage" data-stage="all" ${running ? 'disabled' : ''}>${running ? '运行中…' : '一键跑完'}</button>
      </div>
      <div class="mas-gates">${gateChips}<span class="mas-stage-pill">${st.stage} · ${esc(st.stageLabel)}</span></div>
      ${issueHtml}
      <div class="mas-plats">${platChips}</div>
      <div class="mas-log" id="masLog"></div>
    </div>
    <div class="card" style="margin-top:14px">
      <div class="section-title">素材卡 <span class="count">${st.materialCount} 张</span></div>
      <div class="mats">${mats}</div>
    </div>
    <div class="card" style="margin-top:14px">
      <div class="section-title">交接物 <span class="count">落盘文件，子角色之间只读文件通信</span></div>
      <div class="tabs" id="masTabs">
        <div class="tab active" data-art="01_简报/brief.json">简报</div>
        <div class="tab" data-art="02_母稿/master.md">母稿</div>
        <div class="tab" data-art="03_平台/douyin.md">抖音卡</div>
        <div class="tab" data-art="03_平台/xiaohongshu.md">小红书卡</div>
        <div class="tab" data-art="03_平台/x.md">推特卡</div>
        <div class="tab" data-art="03_平台/shipinhao.md">视频号卡</div>
        <div class="tab" data-art="03_平台/youtube.md">YouTube卡</div>
        <div class="tab" data-art="04_发布/质检.md">质检</div>
        <div class="tab" data-art="04_发布/发布清单.md">发布清单</div>
      </div>
      <div id="masArt" class="mas-art">选择上面的交接物查看</div>
    </div>`;
  $$('[data-mas="materials"]', d).forEach(b => b.onclick = () => masAddMaterials(st));
  $$('[data-mas="stage"]', d).forEach(b => b.onclick = () => masRun(st.slug, b.dataset.stage, b));
  $$('#masTabs .tab', d).forEach(t => t.onclick = () => {
    $$('#masTabs .tab', d).forEach(x => x.classList.remove('active'));
    t.classList.add('active');
    showMasArtifact(st.slug, t.dataset.art);
  });
  if (state.mas && state.mas.log && state.mas.log.length) paintMasLog(state.mas.log, running);
  const first = st.stage === 'S6' ? '04_发布/发布清单.md' : (st.masterReady ? '02_母稿/master.md' : '01_简报/brief.json');
  const tab = $$('#masTabs .tab', d).find(x => x.dataset.art === first);
  if (tab) { $$('#masTabs .tab', d).forEach(x => x.classList.remove('active')); tab.classList.add('active'); showMasArtifact(st.slug, first); }
}

async function showMasArtifact(slug, rel) {
  const box = $('#masArt'); if (!box) return;
  box.innerHTML = '<div class="empty"><span class="spin"></span> 读取中…</div>';
  try {
    const r = await api('/mas/artifact?slug=' + encodeURIComponent(slug) + '&path=' + encodeURIComponent(rel));
    box.innerHTML = rel.endsWith('.json')
      ? '<pre class="mas-pre">' + esc(r.text) + '</pre>'
      : '<div class="doc mas-doc">' + md(r.text) + '</div>';
  } catch (e) {
    box.innerHTML = '<div class="empty">' + esc(e.message) + '</div>';
  }
}

async function masAddMaterials(st) {
  const d = openDialog('添加素材 · ' + st.title, '<div class="empty"><span class="spin"></span> 读取文本库…</div>', [
    { text: '取消' },
    { text: '加入素材', cls: 'btn-primary', onClick: async (m, close) => {
        const ids = $$('.mm-pick:checked', m).map(x => +x.value);
        if (!ids.length) return toast('先勾选文本', 'warn');
        try {
          const r = await api('/mas/materials', { method: 'POST', body: { slug: st.slug, entry_ids: ids } });
          close();
          toast('已加入 ' + r.added + ' 张素材卡' + (r.skipped ? '，跳过 ' + r.skipped + ' 条太短的' : ''));
          openMasProject(st.slug);
        } catch (e) { toast(e.message, 'err'); }
      } }
  ]);
  const all = await api('/entries?limit=200&brief=1');
  const have = new Set((st.materials || []).map(x => x.id));
  d.body.innerHTML = '<div class="hint" style="margin-bottom:10px">只挑你自己写过/转录过的记录（一手素材）。太短的（正文 &lt; 8 字）会被自动跳过。</div>'
    + (all.entries.length ? all.entries.map(e => `
      <label class="mm-row"><input type="checkbox" class="mm-pick" value="${e.id}" ${have.has('m-' + e.id) ? 'disabled checked' : ''}>
        <span class="mm-t">${esc(e.title)}</span>
        <span class="mm-m">${words(e.word_count)}字 · ${esc(srcLabel(e.source_type))}${e.attribution ? ' · ' + esc(e.attribution.slice(0, 24)) : ''}</span></label>`).join('')
      : '<div class="empty">文本库还没有内容</div>');
}

async function masRun(slug, stage, btn) {
  const label = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spin"></span> ' + esc(label); }
  try {
    await api('/mas/run', { method: 'POST', body: { slug, stage } });
    state.mas = state.mas || {};
    state.mas.running = true;
    state.mas.log = [];
    toast(stage === 'all' ? '流水线开始跑，日志在下面' : '已开始：' + stage);
    masPoll(slug);
  } catch (e) {
    toast(e.message, 'err');
    if (btn) { btn.disabled = false; btn.textContent = label; }
  }
}

function paintMasLog(log, running) {
  const box = $('#masLog'); if (!box) return;
  if (!log || !log.length) { box.innerHTML = running ? '<div class="hint"><span class="spin"></span> 运行中…</div>' : ''; return; }
  box.innerHTML = log.map(l => {
    const ok = l.ok !== false;
    const detail = l.detail && l.detail.issues && l.detail.issues.length ? l.detail.issues.slice(0, 3).join('；') : '';
    const attempts = l.detail && l.detail.attempts ? '（第 ' + l.detail.attempts + ' 次过闸门）' : '';
    const err = l.error || '';
    return '<div class="mas-logrow ' + (ok ? 'ok' : 'x') + '"><b>' + esc(l.stage || '') + '</b>'
      + esc(ok ? '通过' + attempts : (err || detail || '未通过')) + '</div>';
  }).join('');
}

async function masPoll(slug) {
  clearTimeout(state.masTimer);
  const tick = async () => {
    let p;
    try { p = await api('/mas/progress?slug=' + encodeURIComponent(slug)); }
    catch (e) { state.masTimer = setTimeout(tick, 2500); return; }
    state.mas = state.mas || {};
    state.mas.running = p.running;
    state.mas.log = p.log || [];
    paintMasLog(state.mas.log, p.running);
    if (p.running) { state.masTimer = setTimeout(tick, 1600); return; }
    if (p.error) toast(p.error, 'err');
    else toast(p.ok ? '流水线跑完，可以看发布清单了' : '有环节没过闸门，看日志逐条修', p.ok ? '' : 'warn');
    paintMasList();
    openMasProject(slug);
  };
  tick();
}

/* ---------------- 健康检查 ---------------- */
async function checkHealth() {
  try {
    const h = await api('/health');
    const vEl = $('#appVersion');
    if (vEl && h.version) vEl.textContent = 'v' + h.version + ' · 本地运行';
    const aiDot = $('#aiDot'), aiText = $('#aiText');
    if (h.llm.configured) { aiDot.className = 'dot on'; aiText.textContent = 'AI 已连接'; }
    else { aiDot.className = 'dot off'; aiText.textContent = '离线引擎模式'; }
    const e = h.engines || {};
    const engOk = e.python?.ok && e.ffmpeg?.ok && e.ytdlp?.ok;
    const ed = $('#engDot'), et = $('#engText');
    ed.className = 'dot ' + (engOk ? 'on' : 'err');
    et.textContent = engOk ? '转写引擎就绪' : '转写引擎缺失';
  } catch (e) { $('#aiText').textContent = '无法连接后端'; $('#aiDot').className = 'dot err'; }
}
async function loadCategories() { state.categories = await api('/categories'); }

/* ================= 主题（浅色 / 深色） ================= */
const THEME_KEY = 'textdb_theme_v1';
function applyTheme(t) {
  document.documentElement.setAttribute('data-theme', t);
  try { localStorage.setItem(THEME_KEY, t); } catch (e) { }
  const u = $('#themeBtn use'); if (u) u.setAttribute('href', t === 'dark' ? '#i-moon' : '#i-sun');
  const b = $('#themeBtn'); if (b) b.title = t === 'dark' ? '外观：深色（点击切换浅色）' : '外观：浅色（点击切换深色）';
}
function initTheme() {
  let t = 'light';
  try { t = new URLSearchParams(location.search).get('theme') || localStorage.getItem(THEME_KEY) || 'light'; } catch (e) { }
  if (t !== 'dark') t = 'light';
  applyTheme(t);
  const btn = $('#themeBtn');
  if (btn) btn.onclick = () => applyTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
}

/* ================= 知识架构 ================= */
const KN_KIND_COLOR = { trunk: '#0071e3', branch: '#5e5ce6', twig: '#32ade6', leaf: '#2f9e44', flower: '#f59f00', fruit: '#e64980', mainroot: '#b08948', rootlet: '#9a7b45' };
const KN_ROOT_KINDS = ['mainroot', 'rootlet'];
const KN_REL_LABEL = { explicit: '显性', implicit: '隐性', cross: '跨域', merge: '融合' };
const KN_ACT_LABEL = { create: '新建', update: '修改', link: '关联', unlink: '解除', import: '导入', refine: '凝练', merge: '融合', merged_into: '并入', note: '批注' };
const KN_ACT_COLOR = { create: '#0071e3', update: '#86868b', link: '#5e5ce6', unlink: '#86868b', import: '#2f9e44', refine: '#2f9e44', merge: '#f59f00', merged_into: '#f59f00', note: '#e64980' };
const SVGNS = 'http://www.w3.org/2000/svg';

function knState() {
  if (!state.kn) state.kn = { data: null, mode: 'org', domain: 'all', selected: null, selectedData: null, zoom: 1, tx: 0, ty: 0, collapsed: new Set(), bounds: null };
  return state.kn;
}
function cut(s, n) { s = String(s == null ? '' : s); return s.length > n ? s.slice(0, n - 1) + '…' : s; }
function sv(tag, attrs, text) {
  const el = document.createElementNS(SVGNS, tag);
  if (attrs) for (const k in attrs) el.setAttribute(k, attrs[k]);
  if (text != null) el.textContent = text;
  return el;
}
function shortTime(s) { return String(s || '').replace('T', ' ').slice(5, 16); }

async function renderKnowledge(c) {
  knState();
  try {
    const qp = new URLSearchParams(location.search);
    if (qp.get('mode') === 'mind' || qp.get('mode') === 'org') state.kn.mode = qp.get('mode');
  } catch (e) { }
  c.innerHTML = `<div class="kn"><div class="empty" style="grid-column:1/-1"><span class="spin"></span> 正在加载知识架构…</div></div>`;
  try { await knLoad(); } catch (e) { c.innerHTML = `<div class="empty">加载失败：${esc(e.message)}</div>`; return; }
  knPaint();
}
async function knLoad() {
  const d = await api('/kn/tree');
  const k = knState();
  k.data = d;
  if (k.domain !== 'all' && !d.domains.some(x => x.domain === k.domain)) k.domain = 'all';
  if (k.selected && !d.nodes.some(n => n.id === k.selected)) { k.selected = null; k.selectedData = null; }
}

function knPaint() {
  const k = knState();
  const d = k.data;
  const total = d.nodes.length;
  const drafts = d.nodes.filter(n => n.status === 'draft');
  const domains = d.domains || [];
  const html = `
  <div class="kn kn-v12">
    <div class="kn-topv12">
      <div class="kn-domwrap">
        <div class="kn-domrow" id="knDomains">
          <button class="kn-dombtn ${k.domain === 'all' ? 'on' : ''}" data-dom="all">全部知识 <b>${total}</b></button>
          ${domains.map(dm => `<button class="kn-dombtn ${k.domain === dm.domain ? 'on' : ''}" data-dom="${esc(dm.domain)}" title="${esc(dm.domain)}">${esc(dm.domain || '未分类')} <b>${dm.count}</b></button>`).join('')}
        </div>
      </div>
      ${drafts.length ? `<details class="kn-drafts"><summary>待凝练 <b>${drafts.length}</b> 条</summary><div class="kn-draftrow" id="knStage">${drafts.map(n => `<span class="kn-draft" data-id="${n.id}">${esc(n.title)} <em>${esc(n.domain)}</em></span>`).join('')}</div></details>` : ''}
      <div class="kn-toolbar">
        <div class="seg" id="knMode">
          <button data-mode="org" class="${k.mode === 'org' ? 'active' : ''}">组织架构树</button>
          <button data-mode="mind" class="${k.mode === 'mind' ? 'active' : ''}">思维逻辑图</button>
        </div>
        <span class="sep"></span>
        <button class="btn btn-sm btn-primary" id="knAuto"><svg><use href="#i-sparkle"/></svg>自动识别文本</button><button class="btn btn-sm" id="knOutline"><svg><use href="#i-save"/></svg>导出大纲</button><button class="btn btn-sm" id="knDomain">领域管理</button><button class="btn btn-sm" id="knNew"><svg><use href="#i-plus"/></svg>新节点</button>
        <button class="btn btn-sm" id="knImport">从文本库导入</button>
        <button class="btn btn-sm" id="knMerge">融合所选</button>
        <span class="spacer"></span>
        <div class="kn-zoom">
          <button id="knZoomOut" title="缩小">−</button>
          <span class="zl" id="knZoomLabel">100%</span>
          <button id="knZoomIn" title="放大">+</button>
          <button id="knFit" title="适应窗口" style="width:auto;padding:0 7px;font-size:11px">适应</button>
        </div>
        <button class="btn btn-sm btn-ghost" id="knExport">导出 Obsidian 库</button>
      </div>
    </div>
    <div class="kn-canvas" id="knCanvas">
      <svg id="knSvg"></svg>
      <div class="kn-hintbar">滚轮缩放 · 拖拽平移 · 点节点查看批注</div>
      <div class="kn-legend">
        <span><i style="background:#0071e3"></i>显性层级</span>
        <span><i style="background:#b08948"></i>隐性根系</span>
        <span><i style="background:#e03131"></i>跨域交叠</span>
        <span class="ln"></span><span>连线＝关系</span>
      </div>
    </div>
  </div>`;
  $('#content').innerHTML = html;
  // 领域横排筛选
  $$('#knDomains .kn-dombtn').forEach(el => el.onclick = () => { k.domain = el.dataset.dom; k.selected = null; k.selectedData = null; knPaint(); });
  // 待凝练
  $$('#knStage .kn-draft').forEach(el => el.onclick = () => knSelect(+el.dataset.id));
  // 模式
  $$('#knMode button').forEach(b => b.onclick = () => { k.mode = b.dataset.mode; knPaint(); });
  $('#knAuto').onclick = () => knAutoDialog();
  $('#knOutline').onclick = async () => {
    try {
      const r = await api('/kn/outline', { method: 'POST', body: { domain: k.domain !== 'all' ? k.domain : '' } });
      toast('已导出大纲：' + r.path + '（' + r.nodes + ' 个节点）');
    } catch (e) { toast(e.message, 'err'); }
  };
  $('#knDomain').onclick = () => knDomainDialog();
  $('#knNew').onclick = () => knNewDialog();
  $('#knImport').onclick = () => knImportDialog();
  $('#knMerge').onclick = () => knMergeDialog();
  $('#knExport').onclick = async () => {
    try { const r = await api('/kn/export'); toast('已导出 Obsidian 库：' + r.vault); }
    catch (e) { toast(e.message, 'err'); }
  };
  $('#knZoomIn').onclick = () => { k.zoom = Math.min(3, k.zoom * 1.18); knApply(); };
  $('#knZoomOut').onclick = () => { k.zoom = Math.max(.15, k.zoom / 1.18); knApply(); };
  $('#knFit').onclick = () => knFit();
  knDraw();
}

function knApply() {
  const k = knState();
  const g = $('#knView'); if (!g) return;
  g.setAttribute('transform', `translate(${k.tx},${k.ty}) scale(${k.zoom})`);
  const zl = $('#knZoomLabel'); if (zl) zl.textContent = Math.round(k.zoom * 100) + '%';
}
function knFit() {
  const k = knState(); const c = $('#knCanvas'); const b = k.bounds;
  if (!c || !b) return;
  const W = Math.max(200, c.clientWidth - 48), H = Math.max(160, c.clientHeight - 48);
  const bw = Math.max(1, b.maxX - b.minX), bh = Math.max(1, b.maxY - b.minY);
  k.zoom = Math.max(.15, Math.min(W / bw, H / bh, 1.25));
  k.tx = 24 - b.minX * k.zoom + (W - bw * k.zoom) / 2;
  k.ty = 24 - b.minY * k.zoom + (H - bh * k.zoom) / 2;
  knApply();
}

function knDraw() {
  const k = knState(); const d = k.data || { nodes: [], links: [], domains: [] };
  const svg = $('#knSvg'); if (!svg) return;
  svg.innerHTML = '';
  const g = sv('g', { id: 'knView' });
  svg.appendChild(g);
  const mind = k.mode === 'mind';
  let pool = d.nodes.filter(n => n.status === 'refined');
  if (!mind && k.domain !== 'all') pool = pool.filter(n => n.domain === k.domain);
  const N = {}; pool.forEach(n => N[n.id] = n);
  const kids = {};
  pool.forEach(n => { if (n.parent_id && N[n.parent_id]) (kids[n.parent_id] = kids[n.parent_id] || []).push(n); });
  Object.values(kids).forEach(a => a.sort((x, y) => (x.sort - y.sort) || (x.id - y.id)));

  if (!pool.length) {
    const hb0 = $('.kn-hintbar'); if (hb0) hb0.style.display = 'none';
    g.appendChild(sv('text', { x: 24, y: 40, style: 'fill:var(--muted2);font-size:13px' }, '这里还没有知识节点 —— 点上方「新节点」或「从文本库导入」开始搭你的架构。'));
    k.bounds = { minX: 0, minY: 0, maxX: 600, maxY: 200 };
    knApply(); return;
  }
  const hb1 = $('.kn-hintbar'); if (hb1) hb1.style.display = '';
  const box = mind ? knLayoutMind(pool, N, kids) : knLayoutOrg(pool, N, kids);
  const pos = box.pos;
  // 背景（思维逻辑图才有地表/地下）
  if (mind) {
    const padX = 400, top = box.minY - 260, bot = box.maxY + 260;
    g.appendChild(sv('rect', { x: box.minX - padX, y: top, width: (box.maxX - box.minX) + padX * 2, height: -top, style: 'fill:var(--kn-sky)' }));
    g.appendChild(sv('rect', { x: box.minX - padX, y: 0, width: (box.maxX - box.minX) + padX * 2, height: bot, style: 'fill:var(--kn-soil)' }));
    g.appendChild(sv('line', { x1: box.minX - padX, y1: 0, x2: box.maxX + padX, y2: 0, style: 'stroke:var(--kn-ground);stroke-width:1.5;stroke-dasharray:8 6' }));
    g.appendChild(sv('text', { x: box.minX - padX + 16, y: -10, class: 'kn-groundlabel' }, '地面以上 · 显性逻辑：主干 / 枝 / 桠 / 叶 / 花 / 果'));
    g.appendChild(sv('text', { x: box.minX - padX + 16, y: 22, class: 'kn-groundlabel' }, '地面以下 · 隐性根系：主根 / 细根，跨领域相互交叠'));
  }

  // 连线
  const ec = (rel) => ({ parent: '#9aa0a6', parentRoot: '#b08948', explicit: '#0071e3', implicit: '#b08948', cross: '#e03131', merge: '#f59f00' })[rel];
  if (!mind) {
    pool.forEach(n => {
      if (!n.parent_id || !pos[n.parent_id]) return;
      const p = pos[n.parent_id], q = pos[n.id];
      const x1 = p.x + box.W, y1 = p.y + box.H / 2, x2 = q.x, y2 = q.y + box.H / 2;
      const mx = (x1 + x2) / 2;
      g.appendChild(sv('path', { d: `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`, class: 'kn-edge', style: `stroke:${ec('parent')};stroke-width:1.4` }));
    });
    // 非层级关联（虚线弧走上方/侧方）
    d.links.forEach(l => {
      if (!pos[l.src_id] || !pos[l.dst_id] || l.relation === 'merge') return;
      const p = pos[l.src_id], q = pos[l.dst_id];
      const x1 = p.x + box.W / 2, y1 = p.y, x2 = q.x + box.W / 2, y2 = q.y;
      const lift = Math.max(50, Math.abs(x2 - x1) * .18);
      g.appendChild(sv('path', { d: `M${x1},${y1} C${x1},${y1 - lift} ${x2},${y2 - lift} ${x2},${y2}`, class: 'kn-edge', style: `stroke:${ec(l.relation)};stroke-width:1.3;stroke-dasharray:5 4;opacity:.85` }));
    });
  } else {
    pool.forEach(n => {
      if (!n.parent_id || !pos[n.parent_id]) return;
      const p = pos[n.parent_id], q = pos[n.id];
      const down = q.side === 'down';
      const x1 = p.x, y1 = p.y + (down ? box.H / 2 : -box.H / 2), x2 = q.x, y2 = q.y + (down ? -box.H / 2 : box.H / 2);
      const my = down ? (y1 + y2) / 2 : (y1 + y2) / 2;
      g.appendChild(sv('path', { d: `M${x1},${y1} C${x1},${my} ${x2},${my} ${x2},${y2}`, class: 'kn-edge', style: `stroke:${ec(down ? 'parentRoot' : 'parent')};stroke-width:${down ? 1.7 : 1.4}` }));
    });
    d.links.forEach(l => {
      if (!pos[l.src_id] || !pos[l.dst_id]) return;
      const p = pos[l.src_id], q = pos[l.dst_id];
      if (l.relation === 'merge') return;
      const deep = l.relation !== 'explicit';
      const x1 = p.x, y1 = p.y + box.H / 2, x2 = q.x, y2 = q.y + box.H / 2;
      const sag = Math.max(90, Math.abs(x2 - x1) * (deep ? .45 : .2));
      g.appendChild(sv('path', { d: `M${x1},${y1} C${x1},${y1 + sag} ${x2},${y2 + sag} ${x2},${y2}`, class: 'kn-edge', style: `stroke:${ec(l.relation)};stroke-width:1.5;stroke-dasharray:${deep ? '7 5' : '4 4'};opacity:.9` }));
    });
  }

  // 节点
  pool.forEach(n => {
    const p = pos[n.id];
    const ghost = mind && k.domain !== 'all' && n.domain !== k.domain;
    const col = KN_KIND_COLOR[n.kind] || '#0071e3';
    const grp = sv('g', { class: 'kn-node', 'data-id': n.id, style: ghost ? 'opacity:.38' : '' });
    const isSel = k.selected === n.id;
    if (!mind) {
      grp.appendChild(sv('rect', { x: p.x, y: p.y, width: box.W, height: box.H, rx: 11, style: `fill:var(--panel);stroke:${isSel ? 'var(--accent)' : 'var(--border2)'};stroke-width:${isSel ? 2 : 1.1};filter:drop-shadow(0 2px 4px rgba(0,0,0,.06))` }));
      grp.appendChild(sv('circle', { cx: p.x + 15, cy: p.y + box.H / 2, r: 4.2, style: `fill:${col}` }));
      grp.appendChild(sv('text', { x: p.x + 27, y: p.y + box.H / 2, class: 'kn-title', 'dominant-baseline': 'middle' }, cut(n.title, 13)));
      grp.appendChild(sv('text', { x: p.x + 27, y: p.y + box.H / 2 + 14, class: 'kn-sub', 'dominant-baseline': 'middle' }, cut(n.kind_label + (n.source_kind !== 'manual' ? ' · ' + n.source_label : ''), 18)));
      if (n.log_count > 0) {
        grp.appendChild(sv('circle', { cx: p.x + box.W - 9, cy: p.y + 9, r: 7, style: 'fill:var(--accent)' }));
        grp.appendChild(sv('text', { x: p.x + box.W - 9, y: p.y + 9, style: 'fill:#fff;font-size:8.5px;font-weight:700', 'text-anchor': 'middle', 'dominant-baseline': 'middle' }, n.log_count > 9 ? '9+' : n.log_count));
      }
      const hasKids = (kids[n.id] || []).length > 0;
      if (hasKids) {
        const cx = p.x + box.W, cy = p.y + box.H / 2, collapsed = k.collapsed.has(n.id);
        const btn = sv('g', { class: 'kn-collapse', 'data-id': n.id });
        btn.appendChild(sv('circle', { cx, cy, r: 8, style: 'fill:var(--panel);stroke:var(--border2);stroke-width:1' }));
        btn.appendChild(sv('text', { x: cx, y: cy, style: 'fill:var(--muted);font-size:10px;font-weight:700', 'text-anchor': 'middle', 'dominant-baseline': 'middle' }, collapsed ? '+' : '−'));
        grp.appendChild(btn);
      }
    } else {
      const w = box.W, h = box.H;
      grp.appendChild(sv('rect', { x: p.x - w / 2, y: p.y - h / 2, width: w, height: h, rx: h / 2, style: `fill:var(--panel);stroke:${isSel ? 'var(--accent)' : col};stroke-width:${isSel ? 2.2 : 1.5};filter:drop-shadow(0 2px 5px rgba(0,0,0,.08))` }));
      grp.appendChild(sv('circle', { cx: p.x - w / 2 + 13, cy: p.y, r: 3.6, style: `fill:${col}` }));
      grp.appendChild(sv('text', { x: p.x + 4, y: p.y, class: 'kn-title', 'text-anchor': 'middle', 'dominant-baseline': 'middle' }, cut(n.title, 10)));
      if (n.log_count > 0) {
        grp.appendChild(sv('circle', { cx: p.x + w / 2 - 8, cy: p.y - h / 2 + 6, r: 6, style: 'fill:var(--accent)' }));
        grp.appendChild(sv('text', { x: p.x + w / 2 - 8, y: p.y - h / 2 + 6, style: 'fill:#fff;font-size:8px;font-weight:700', 'text-anchor': 'middle', 'dominant-baseline': 'middle' }, n.log_count > 9 ? '9+' : n.log_count));
      }
    }
    grp.addEventListener('pointerdown', e => e.stopPropagation());
    grp.addEventListener('click', e => {
      e.stopPropagation();
      if (e.ctrlKey || e.metaKey || e.shiftKey) {
        if (!k.picks) k.picks = new Set();
        if (k.picks.has(n.id)) k.picks.delete(n.id); else k.picks.add(n.id);
        grp.classList.toggle('pick', k.picks.has(n.id));
        toast('已选 ' + k.picks.size + ' 个节点 · 右键加入流水线/风暴');
        return;
      }
      knSelect(n.id);
    });
    grp.addEventListener('contextmenu', e => {
      e.preventDefault(); e.stopPropagation();
      const picks = (k.picks && k.picks.size) ? [...k.picks] : [n.id];
      entryActionMenu(e, { knIds: picks, entryId: (n.source_kind === 'entry' && n.source_ref) ? +n.source_ref : null });
    });
    g.appendChild(grp);
  });
  // 折叠按钮事件
  $$('#knSvg .kn-collapse').forEach(b => {
    b.addEventListener('pointerdown', e => e.stopPropagation());
    b.addEventListener('click', e => {
      e.stopPropagation();
      const id = +b.dataset.id;
      if (k.collapsed.has(id)) k.collapsed.delete(id); else k.collapsed.add(id);
      knDraw();
    });
  });
  k.bounds = box.bounds;
  knFit();
  knBindPanZoom();
}

function knLayoutOrg(pool, N, kids) {
  const W = 208, H = 46, COL = 258, ROW = 66;
  const pos = {}; let cursorY = 0;
  const roots = pool.filter(n => !n.parent_id || !N[n.parent_id]);
  function walk(n, depth) {
    const k = knState();
    const ch = k.collapsed.has(n.id) ? [] : (kids[n.id] || []);
    let y;
    if (!ch.length) { y = cursorY; cursorY += ROW; }
    else { const ys = ch.map(c => walk(c, depth + 1)); y = (Math.min.apply(null, ys) + Math.max.apply(null, ys)) / 2; }
    pos[n.id] = { x: 30 + depth * COL, y, depth };
    return y;
  }
  roots.forEach(r => walk(r, 0));
  let minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
  pool.forEach(n => { const p = pos[n.id]; if (!p) return; minX = Math.min(minX, p.x); minY = Math.min(minY, p.y); maxX = Math.max(maxX, p.x + W); maxY = Math.max(maxY, p.y + H); });
  return { pos, W, H, minX: minX - 30, minY: minY - 36, maxX: maxX + 40, maxY: maxY + 36, bounds: { minX: minX - 30, minY: minY - 36, maxX: maxX + 40, maxY: maxY + 36 } };
}

function knLayoutMind(pool, N, kids) {
  const W = 168, H = 38, SLOT = 156, UP = 88, DOWN = 96;
  const pos = {}; let cursorX = 0;
  const roots = pool.filter(n => !n.parent_id || !N[n.parent_id]);
  function walk(n, side, depth) {
    const k = knState();
    const ch = k.collapsed.has(n.id) ? [] : (kids[n.id] || []);
    let x;
    if (!ch.length) { x = cursorX; cursorX += SLOT; }
    else {
      const xs = ch.map(c => walk(c, KN_ROOT_KINDS.indexOf(c.kind) >= 0 ? 'down' : side, depth + 1));
      x = (Math.min.apply(null, xs) + Math.max.apply(null, xs)) / 2;
    }
    const y = side === 'down' ? 78 + depth * DOWN : -depth * UP;
    pos[n.id] = { x, y, side, depth };
    return x;
  }
  roots.forEach((r, i) => { walk(r, KN_ROOT_KINDS.indexOf(r.kind) >= 0 ? 'down' : 'up', 0); cursorX += 48; });
  let minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
  pool.forEach(n => { const p = pos[n.id]; if (!p) return; minX = Math.min(minX, p.x - W / 2); minY = Math.min(minY, p.y - H / 2); maxX = Math.max(maxX, p.x + W / 2); maxY = Math.max(maxY, p.y + H / 2); });
  minY = Math.min(minY, -40); maxY = Math.max(maxY, 60);
  const b = { minX: minX - 30, minY: minY - 30, maxX: maxX + 30, maxY: maxY + 30 };
  return { pos, W, H, minX: b.minX, minY: b.minY, maxX: b.maxX, maxY: b.maxY, bounds: b };
}

function knBindPanZoom() {
  const c = $('#knCanvas'), svg = $('#knSvg'); if (!c || !svg || svg._bound) return;
  svg._bound = true;
  const k = knState();
  let drag = null;
  svg.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    drag = { x: e.clientX, y: e.clientY, tx: k.tx, ty: k.ty };
    c.classList.add('grabbing');
    try { svg.setPointerCapture(e.pointerId); } catch (_) { }
  });
  svg.addEventListener('pointermove', e => {
    if (!drag) return;
    k.tx = drag.tx + (e.clientX - drag.x); k.ty = drag.ty + (e.clientY - drag.y);
    knApply();
  });
  const up = () => { drag = null; c.classList.remove('grabbing'); };
  svg.addEventListener('pointerup', up);
  svg.addEventListener('pointercancel', up);
  c.addEventListener('wheel', e => {
    e.preventDefault();
    const r = c.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    const k0 = k.zoom; const k1 = Math.max(.12, Math.min(3, k0 * (e.deltaY < 0 ? 1.12 : .9)));
    k.tx = mx - (mx - k.tx) * (k1 / k0);
    k.ty = my - (my - k.ty) * (k1 / k0);
    k.zoom = k1; knApply();
  }, { passive: false });
}

async function knSelect(id) {
  const k = knState();
  k.selected = id;
  try {
    const n = await api('/kn/nodes/' + id);
    const lg = await api('/kn/logs?node_id=' + id + '&limit=60');
    n.logs = lg.logs || [];
    k.selectedData = n;
  } catch (e) { toast(e.message, 'err'); return; }
  $$('#knSvg .kn-node').forEach(g => g.classList.toggle('sel', +g.dataset.id === id));
  knPaintDrawer();
  $$$refreshSel(id);
}
function $$$refreshSel(id) { /* 侧栏高亮 */ $$('#knStage .kn-draft').forEach(el => el.classList.toggle('active', +el.dataset.id === id)); }

function knPaintDrawer() {
  const k = knState(); const box = $('#knDrawer'); if (!box) return;
  const n = k.selectedData;
  if (!n) {
    box.innerHTML = `<div class="kn-empty"><div style="font-size:14px;font-weight:700;color:var(--text);margin-bottom:6px">选一个节点，看它的来龙去脉</div>
      批注时间线会记录：<b>来自哪</b>（平台/作者/片段）、<b>什么时候</b>加的、<b>怎么</b>加的（新建/导入/关联/融合）。
      <br><br>先在上方「新节点」或「从文本库导入」建立第一条知识。</div>`;
    return;
  }
  const out = n.links_out || [], inc = n.links_in || [], logs = n.logs || [];
  box.innerHTML = `
    <div class="dh">
      <div class="dt">${esc(n.title)}</div>
      <button class="icon-btn sm" id="knEdit" title="编辑"><svg><use href="#i-edit"/></svg></button>
    </div>
    <div class="row-btns" style="margin:2px 0 8px">
      <button class="btn btn-sm" id="knRead"><svg><use href="#i-reader"/></svg>沉浸阅读</button>
      <button class="btn btn-sm" id="knToPipe">加入流水线</button>
      <button class="btn btn-sm" id="knToStorm">加入风暴</button>
    </div>
    <div class="row-btns" style="margin:2px 0 8px">
      <button class="btn btn-sm btn-primary" id="knDeepen"><svg><use href="#i-sparkle"/></svg>AI 深入拆解</button>
      <button class="btn btn-sm" id="knMakeDiagram"><svg><use href="#i-image"/></svg>生成结构图</button>
      <button class="btn btn-sm" id="knAsk"><svg><use href="#i-chat"/></svg>提问 · 解答</button>
    </div>
    <div class="kn-meta">
      <span class="kn-mchip accent">${esc(n.domain)}</span>
      <span class="kn-mchip">${esc(n.kind_label)}</span>
      <span class="kn-mchip">${n.status === 'draft' ? '待凝练' : '已入树'}</span>
      <span class="kn-mchip">${esc(n.source_label)}</span>
    </div>
    ${n.source_note ? `<div class="kn-empty" style="color:var(--muted)">来源：${esc(n.source_note)}</div>` : ''}
    <div class="kn-sec-t">正文 / 凝练</div>
    <div class="kn-viewbody">${esc(n.body || n.summary || '（暂无内容，点右上角编辑填写）')}</div>
    <div class="kn-sec-t">记一笔批注</div>
    <textarea id="knNote" placeholder="例：来自 2024-05《XX》播客 12:30；或「团队复盘时我总结的」"></textarea>
    <div class="kn-pickrow"><button class="btn btn-sm btn-primary" id="knNoteAdd">记入时间线</button></div>
    <div class="kn-sec-t">批注时间线 <span class="count">${logs.length}</span></div>
    <div>${logs.length ? logs.map(l => `<div class="kn-logitem">
        <span class="lt">${shortTime(l.created_at)}</span>
        <span><b style="color:${KN_ACT_COLOR[l.action] || 'var(--muted2)'}">${KN_ACT_LABEL[l.action] || l.action}</b> ${esc(l.detail || '')}</span>
      </div>`).join('') : `<div class="kn-empty">还没有批注</div>`}</div>
    <div class="kn-sec-t">关联 <span class="count">${out.length + inc.length}</span></div>
    <div style="display:flex;flex-direction:column;gap:5px">
      ${out.map(l => `<div class="kn-linkrow"><span class="kn-rel ${l.relation}">${KN_REL_LABEL[l.relation] || l.relation}</span>
        <span class="lnk" data-go="${l.dst_id}">→ ${esc(l.other_title)}</span>
        <button class="icon-btn sm" data-unlink="${l.id}" title="解除">×</button></div>`).join('')}
      ${inc.map(l => `<div class="kn-linkrow"><span class="kn-rel ${l.relation}">${KN_REL_LABEL[l.relation] || l.relation}</span>
        <span class="lnk" data-go="${l.src_id}">← ${esc(l.other_title)}</span>
        <span class="small muted">被指向</span></div>`).join('')}
      ${(!out.length && !inc.length) ? `<div class="kn-empty">暂无关联</div>` : ''}
    </div>
    <div class="kn-pickrow"><button class="btn btn-sm" id="knAddLink">+ 关联到其他节点</button></div>
    <div class="kn-sec-t">操作</div>
    <div class="kn-pickrow">
      <button class="btn btn-sm" id="knAddChild">+ 子节点</button>
      <button class="btn btn-sm" id="knMergeOne">融合…</button>
      ${n.status === 'draft' ? `<button class="btn btn-sm btn-primary" id="knRefine">凝练入树</button>` : ''}
      <span class="spacer"></span>
      <button class="btn btn-sm btn-danger" id="knDel">删除</button>
    </div>`;
  $('#knEdit').onclick = () => knEditDialog(n);
  const _kr = $('#knRead');
  if (_kr) _kr.onclick = () => {
    const eid = (n.source_kind === 'entry' && n.source_ref) ? +n.source_ref : null;
    if (!eid) { toast('这个节点不是从某篇文章来的，没有可读原文'); return; }
    openReader(eid, 'knowledge');
  };
  const _kd = $('#knDeepen');
  if (_kd) _kd.onclick = () => {
    const eid = (n.source_kind === 'entry' && n.source_ref) ? +n.source_ref : null;
    if (!eid) { toast('这个节点没有关联原文，无法 AI 穿透'); return; }
    runPenetrate(eid, true, false, () => { knLoad().then(() => { knPaint(); knSelect(n.id); }); });
  };
  const _kg = $('#knMakeDiagram');
  if (_kg) _kg.onclick = () => {
    const eid = (n.source_kind === 'entry' && n.source_ref) ? +n.source_ref : null;
    if (eid) { openDiagramDialog(eid, n.title); return; }
    knDiagramFromNode(n);
  };
  const _ka = $('#knAsk');
  if (_ka) _ka.onclick = () => {
    const eid = (n.source_kind === 'entry' && n.source_ref) ? +n.source_ref : null;
    if (!eid) { toast('这个节点没有关联原文，无法提问'); return; }
    runAsk(eid);
  };
  const _kp = $('#knToPipe');
  if (_kp) _kp.onclick = () => {
    const ids = (k.picks && k.picks.size) ? [...k.picks] : [n.id];
    const eids = knNodesToEntries(ids);
    if (!eids.length) { toast('选中节点里没有对应的文章'); return; }
    state.pool = eids; setView('pipeline'); toast('已把 ' + eids.length + ' 篇加入流水线');
  };
  const _ks = $('#knToStorm');
  if (_ks) _ks.onclick = () => {
    const ids = (k.picks && k.picks.size) ? [...k.picks] : [n.id];
    const eids = knNodesToEntries(ids);
    if (!eids.length) { toast('选中节点里没有对应的文章'); return; }
    state.pool = eids; state.studioMode = 'storm'; setView('studio'); toast('已把 ' + eids.length + ' 篇加入风暴');
  };
  $('#knNoteAdd').onclick = async () => {
    const v = $('#knNote').value.trim();
    if (!v) { toast('先写点内容'); return; }
    try { await api('/kn/logs', { method: 'POST', body: { node_id: n.id, detail: v } }); toast('已记入批注时间线'); await knLoad(); await knSelect(n.id); }
    catch (e) { toast(e.message, 'err'); }
  };
  $$('#knDrawer .lnk').forEach(el => el.onclick = () => knSelect(+el.dataset.go));
  $$('#knDrawer [data-unlink]').forEach(b => b.onclick = async () => {
    try { await api('/kn/links/' + b.dataset.unlink, { method: 'DELETE' }); toast('已解除关联'); await knLoad(); knDraw(); await knSelect(n.id); }
    catch (e) { toast(e.message, 'err'); }
  });
  $('#knAddLink').onclick = () => knLinkDialog(n);
  $('#knAddChild').onclick = () => knNewDialog({ parent_id: n.id, domain: n.domain });
  $('#knMergeOne').onclick = () => knMergeDialog(n.id);
  const rf = $('#knRefine');
  if (rf) rf.onclick = async () => {
    try { const r = await api('/kn/refine/' + n.id, { method: 'POST', body: {} }); toast('已凝练入树'); await knLoad(); knPaint(); await knSelect(r.id); }
    catch (e) { toast(e.message, 'err'); }
  };
  $('#knDel').onclick = () => {
    openDialog('删除节点', `<div class="hint">删除《${esc(n.title)}》？子节点会上提到它的父级。<br>要连整棵子树一起删，勾选下面选项。</div>
      <label class="check" style="margin-top:10px"><input type="checkbox" id="knDelCascade"> 连子节点一起删除</label>`,
      [{ text: '取消' }, { text: '删除', cls: 'btn-danger', onClick: async (mask, close) => {
        try { await api('/kn/nodes/' + n.id, { method: 'DELETE', body: { cascade: !!$('#knDelCascade').checked } }); close(); toast('已删除'); knState().selected = null; knState().selectedData = null; await knLoad(); knPaint(); }
        catch (e) { toast(e.message, 'err'); }
      } }]);
  };
}

/* ---------------- 知识：对话框 ---------------- */
function knDomainField(val) {
  const d = knState().data || { domains: [] };
  return `<label class="field"><span>所属领域（架构板块）</span>
    <input id="kfDomain" list="knDomList" value="${esc(val || '')}" placeholder="如：心理学 / 商业 / 个人成长">
    <datalist id="knDomList">${(d.domains || []).map(x => `<option value="${esc(x.domain)}">`).join('')}</datalist></label>`;
}
function knKindOptions(cur) {
  const kinds = (knState().data && knState().data.kinds) || {};
  return Object.keys(kinds).map(k => `<option value="${k}" ${k === cur ? 'selected' : ''}>${esc(kinds[k])}${KN_ROOT_KINDS.indexOf(k) >= 0 ? '（地下）' : ''}</option>`).join('');
}
function knParentOptions(cur) {
  const d = knState().data || { nodes: [] };
  return `<option value="">（无 · 作为主干/主根）</option>` + d.nodes.filter(n => n.status === 'refined')
    .map(n => `<option value="${n.id}" ${+cur === n.id ? 'selected' : ''}>#${n.id} ${esc(n.title)}（${esc(n.domain)}）</option>`).join('');
}

function knNewDialog(preset) {
  preset = preset || {};
  const d = openDialog('新建知识节点', `
    <label class="field"><span>标题</span><input id="kfTitle" placeholder="一句话概括这条知识"></label>
    <div class="field-row">${knDomainField(preset.domain)}
      <label class="field"><span>节点类型</span><select id="kfKind">${knKindOptions(preset.kind || 'branch')}</select></label></div>
    <label class="field"><span>挂在哪个节点下（可选）</span><select id="kfParent">${knParentOptions(preset.parent_id)}</select></label>
    <label class="field"><span>正文</span><textarea id="kfBody" placeholder="具体内容、你的理解、例子…"></textarea></label>
    <label class="field"><span>来源说明（批注：来自哪 / 怎么来的）</span><input id="kfNote" placeholder="如：来自某书第三章；或我自己总结"></label>
    <label class="check"><input type="checkbox" id="kfDraft"> 先放「待凝练区」，暂不入树（原始素材建议勾选）</label>`,
    [{ text: '取消' }, { text: '创建', cls: 'btn-primary', onClick: async (mask, close) => {
      const body = {
        title: $('#kfTitle').value, domain: $('#kfDomain').value, kind: $('#kfKind').value,
        parent_id: $('#kfParent').value || null, body: $('#kfBody').value,
        source_note: $('#kfNote').value, status: $('#kfDraft').checked ? 'draft' : 'refined'
      };
      if (!body.title.trim()) { toast('标题不能为空'); return; }
      try {
        const r = await api('/kn/nodes', { method: 'POST', body });
        close(); toast('已创建'); await knLoad(); knPaint(); await knSelect(r.id);
      } catch (e) { toast(e.message, 'err'); }
    } }]);
  setTimeout(() => { const t = $('#kfTitle'); if (t) t.focus(); }, 30);
  return d;
}

function knEditDialog(n) {
  openDialog('编辑节点', `
    <label class="field"><span>标题</span><input id="kfTitle" value="${esc(n.title)}"></label>
    <div class="field-row">${knDomainField(n.domain)}
      <label class="field"><span>节点类型</span><select id="kfKind">${knKindOptions(n.kind)}</select></label></div>
    <label class="field"><span>挂在哪个节点下</span><select id="kfParent">${knParentOptions(n.parent_id)}</select></label>
    <label class="field"><span>正文</span><textarea id="kfBody">${esc(n.body || '')}</textarea></label>
    <label class="field"><span>来源说明</span><input id="kfNote" value="${esc(n.source_note || '')}"></label>
    <label class="check"><input type="checkbox" id="kfDraft" ${n.status === 'draft' ? 'checked' : ''}> 保持「待凝练」（未入树）</label>`,
    [{ text: '取消' }, { text: '保存', cls: 'btn-primary', onClick: async (mask, close) => {
      const body = {
        title: $('#kfTitle').value, domain: $('#kfDomain').value, kind: $('#kfKind').value,
        parent_id: $('#kfParent').value || null, body: $('#kfBody').value,
        source_note: $('#kfNote').value, status: $('#kfDraft').checked ? 'draft' : 'refined'
      };
      try {
        await api('/kn/nodes/' + n.id, { method: 'PUT', body });
        close(); toast('已保存'); await knLoad(); knPaint(); await knSelect(n.id);
      } catch (e) { toast(e.message, 'err'); }
    } }]);
}

function knLinkDialog(n) {
  const d = knState().data || { nodes: [] };
  const opts = d.nodes.filter(x => x.id !== n.id).map(x => `<option value="${x.id}">#${x.id} ${esc(x.title)}（${esc(x.domain)}）</option>`).join('');
  openDialog('建立关联', `
    <div class="hint">从《${esc(n.title)}》指向别的知识。显性＝直接相关；隐性＝底层根因相同；跨域＝另一个领域的人/事能解释它；融合＝准备合并成一个新知识。</div>
    <label class="field"><span>目标节点</span><select id="klDst">${opts}</select></label>
    <div class="field-row">
      <label class="field"><span>关系类型</span><select id="klRel">
        <option value="explicit">显性（直接相关）</option><option value="implicit">隐性（同根）</option>
        <option value="cross">跨域交叠</option><option value="merge">融合来源</option></select></label>
      <label class="field"><span>说明（批注）</span><input id="klLabel" placeholder="为什么关联"></label>
    </div>`,
    [{ text: '取消' }, { text: '建立关联', cls: 'btn-primary', onClick: async (mask, close) => {
      try {
        await api('/kn/links', { method: 'POST', body: { src_id: n.id, dst_id: +$('#klDst').value, relation: $('#klRel').value, label: $('#klLabel').value } });
        close(); toast('已关联'); await knLoad(); knDraw(); await knSelect(n.id);
      } catch (e) { toast(e.message, 'err'); }
    } }]);
}

async function knImportDialog() {
  let entries;
  try { entries = (await api('/entries?limit=400&brief=1')).entries; }
  catch (e) { toast('读取文本库失败：' + e.message, 'err'); return; }
  if (!entries.length) { toast('文本库还没有内容，先去「文本库」粘贴几条'); return; }
  const opts = entries.map(e => `<option value="${e.id}">#${e.id} ${esc(e.title)}（${esc(srcLabel(e.source_type))} · ${words(e.word_count)}字）</option>`).join('');
  openDialog('从文本库导入', `
    <div class="hint">原则：<b>原始粘贴的素材先进「待凝练区」</b>，你改写、想透之后再凝练入树，避免生料污染架构。</div>
    <label class="field"><span>选择文本库条目</span><select id="kiEntry">${opts}</select></label>
    <div class="field-row">${knDomainField('')}
      <label class="field"><span>节点类型</span><select id="kiKind">${knKindOptions('branch')}</select></label></div>
    <label class="field"><span>挂在哪个节点下（可选）</span><select id="kiParent">${knParentOptions('')}</select></label>
    <label class="check"><input type="checkbox" id="kiRefined"> 这条已经是我改写好的成品，直接入树</label>`,
    [{ text: '取消' }, { text: '导入', cls: 'btn-primary', onClick: async (mask, close) => {
      try {
        const r = await api('/kn/import', { method: 'POST', body: {
          entry_id: +$('#kiEntry').value, domain: $('#kiDomain').value, kind: $('#kiKind').value,
          parent_id: $('#kiParent').value || null, refined: $('#kiRefined').checked } });
        close(); toast('已导入：' + r.title); await knLoad(); knPaint(); await knSelect(r.id);
      } catch (e) { toast(e.message, 'err'); }
    } }]);
}

async function knAutoDialog() {
  const s = await api('/settings').catch(() => ({}));
  const limit = (s.features && s.features.autobuild_limit) || 80;
  const body = '<div class="hint">会读文本库里的内容，按关键词与主题自动聚类：每个领域长出<b>主干</b>，下面是<b>枝</b>，条目多再分<b>细枝</b>，条目本身是<b>叶</b>；抓到的金句变成<b>花</b>，派生成品变成<b>果</b>。</div>'
    + '<div class="field-row"><label class="field small"><span>读取多少条（按字数从大到小）</span><input id="kaLimit" type="number" min="6" max="300" value="' + limit + '"></label>'
    + '<label class="field small"><span>识别方式</span><select id="kaMode"><option value="auto">自动（配了 AI 就用 AI）</option><option value="offline">只用本地聚类</option></select></label></div>'
    + '<label class="check"><input type="checkbox" id="kaReplace"> 重建：先清空现有知识架构再生成（会丢掉手工调整）</label>'
    + '<div id="kaOut" class="hint" style="margin-top:10px"></div>';
  const out = () => document.getElementById('kaOut');
  openDialog('自动识别文本 → 组织架构', body, [
    { text: '取消' },
    { text: '先看方案', onClick: async () => {
        out().innerHTML = '<span class="spin"></span> 正在读文本…';
        try {
          const r = await api('/kn/autobuild', { method: 'POST', body: { limit: +document.getElementById('kaLimit').value, mode: document.getElementById('kaMode').value, preview: true } });
          const ds = (r.plan.domains || []).map(d => '<div class="ka-plan"><b>' + esc(d.name) + '</b> · ' + (d.count || 0) + ' 条 · 枝 ' + (d.branches || []).length + ' · 花 ' + (d.flowers || []).length + '</div>').join('');
          out().innerHTML = '<div class="hint">方式：' + (r.mode === 'ai' ? 'AI 识别' : '本地聚类') + ' · 读到 ' + r.entries + ' 条</div>' + ds;
        } catch (e) { out().innerHTML = '<span style="color:var(--danger)">' + esc(e.message) + '</span>'; }
      } },
    { text: '开始生成', cls: 'btn-primary', onClick: async (mask, close) => {
        out().innerHTML = '<span class="spin"></span> 正在生成节点…';
        try {
          const r = await api('/kn/autobuild', { method: 'POST', body: {
            limit: +document.getElementById('kaLimit').value,
            mode: document.getElementById('kaMode').value,
            replace: document.getElementById('kaReplace').checked } });
          close();
          const st = r.stats || {};
          toast('生成 ' + (st.trunks || 0) + ' 主干 / ' + (st.branches || 0) + ' 枝 / ' + (st.leaves || 0) + ' 叶 / ' + (st.flowers || 0) + ' 花');
          await knLoad(); knPaint();
        } catch (e) { out().innerHTML = '<span style="color:var(--danger)">' + esc(e.message) + '</span>'; }
      } },
  ]);
}


function knMergeDialog(preselect) {
  const d = knState().data || { nodes: [] };
  const nodes = d.nodes.filter(n => n.status === 'refined');
  if (nodes.length < 2) { toast('至少要有 2 个已入树的节点才能融合'); return; }
  openDialog('融合知识', `
    <div class="hint">把两三个知识交叠成一个新节点（原文保留，新节点会记住「融合自谁」）。</div>
    <div class="kn-srcpick">${nodes.map(n => `<label><input type="checkbox" class="km-src" value="${n.id}" ${+preselect === n.id ? 'checked' : ''}>
      <span>#${n.id} ${esc(n.title)}</span></label>`).join('')}</div>
    <label class="field"><span>新节点标题</span><input id="kmTitle" placeholder="留空则自动组合原标题"></label>
    <label class="field"><span>领域</span><input id="kmDomain" list="knDomList2" placeholder="融合后属于哪个板块">
      <datalist id="knDomList2">${(d.domains || []).map(x => `<option value="${esc(x.domain)}">`).join('')}</datalist></label>
    <label class="field"><span>融合后的正文（可选，留空自动拼接原文）</span><textarea id="kmBody"></textarea></label>`,
    [{ text: '取消' }, { text: '融合生成', cls: 'btn-primary', onClick: async (mask, close) => {
      const ids = $$('.km-src', mask).filter(c => c.checked).map(c => +c.value);
      if (ids.length < 2) { toast('至少选 2 个'); return; }
      try {
        const r = await api('/kn/merge', { method: 'POST', body: { ids, title: $('#kmTitle').value, domain: $('#kmDomain').value, body: $('#kmBody').value } });
        close(); toast('已融合生成《' + r.title + '》'); await knLoad(); knPaint(); await knSelect(r.id);
      } catch (e) { toast(e.message, 'err'); }
    } }]);
}


function bindGlobal() {
  initTheme();
  $$('#nav .nav-item').forEach(a => {
    if (a.id === 'navSkillAdd' || !a.dataset.view) return;
    a.onclick = () => {
      if (a.dataset.view === 'transcribe' && a.dataset.kind) { state.transcribeKind = a.dataset.kind; state.transcribeFile = null; }
      if (a.dataset.view === 'convert') state.convertTab = state.convertTab || 'audio';
      setView(a.dataset.view);
    };
  });
  const nsa = $('#navSkillAdd'); if (nsa) nsa.onclick = (e) => { e.preventDefault(); openSkillEditor(null); };
  const ska = $('#skAdd'); if (ska) ska.onclick = () => openSkillEditor(null);
  const bap = $('#btnAssetPack'); if (bap) bap.onclick = () => openAssetPackDialog();
  const nc = $('#btnNewChat'); if (nc) nc.onclick = () => setView('agent');
  if (typeof initAUI === 'function') initAUI();
  $('#btnNewEntry').onclick = () => openEntryModal(null);
  $('#modalClose').onclick = closeEntryModal;
  $('#modalCancel').onclick = closeEntryModal;
  $('#modalSave').onclick = saveEntry;
  $('#modalMask').addEventListener('click', e => { if (e.target.id === 'modalMask') closeEntryModal(); });
  const gs = $('#globalSearch');
  let t;
  gs.addEventListener('input', () => {
    clearTimeout(t);
    t = setTimeout(() => { state.search = gs.value; if (state.view !== 'library') setView('library'); else { if (state.view === 'library') { const i = $('#libSearch'); if (i) i.value = state.search; loadEntries(); } } }, 320);
  });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('#modalMask').hidden) closeEntryModal(); });
}
async function boot() {
  bindGlobal();
  checkHealth();
  loadSkills();
  try { await loadCategories(); } catch (e) { }
  try {
    const s0 = await api('/settings');
    let local = {};
    try { local = JSON.parse(localStorage.getItem('zp_reader') || '{}'); } catch (e) { }
    state.reader = Object.assign(readerDefaults(), local, s0.reader || {});
  } catch (e) { }
  const hash = location.hash.replace('#/', '') || 'dashboard';
  setView(VIEW_META[hash] ? hash : 'dashboard');
  setInterval(checkHealth, 60000);
}
window.addEventListener('hashchange', () => {
  const v = location.hash.replace('#/', '') || 'dashboard';
  if (v !== state.view && VIEW_META[v]) setView(v);
});
boot();


/* ================================================================
   v1.3 结构调整：工作台 / 内容流水线 / 思维整理风暴 / 领域管理
   ================================================================ */
function v13init() {
  if (!state.pipeTab) state.pipeTab = 'dispatch';
  if (!state.studioTab) state.studioTab = 'storm';
  if (!state.pipeSel) state.pipeSel = new Set();
  if (!state.studioSel) state.studioSel = new Set();
  if (!state.libTab) state.libTab = 'entries';
}

/* ---------- 沉浸阅读：任意位置进入 + 退出返回 ---------- */
function openReader(id, from) {
  const eid = +id;
  if (!eid) return;
  state.reader = state.reader || { size: 17, theme: 'night' };
  state.reader.from = from || state.view;
  if (!state.tabs.includes(eid)) state.tabs.push(eid);
  state.activeTab = eid;
  setView('reader');
}
function exitReader() { setView((state.reader && state.reader.from) || 'dashboard'); }

/* ---------- 右键菜单 ---------- */
function closeCtxMenu() { const m = $('#ctxMenu'); if (m) m.remove(); }
function showCtxMenu(x, y, items) {
  closeCtxMenu();
  const m = document.createElement('div');
  m.id = 'ctxMenu'; m.className = 'ctx-menu';
  m.innerHTML = items.filter(it => !it.hidden).map(it =>
    '<div class="ctx-item ' + (it.danger ? 'danger' : '') + '" data-act="' + it.act + '">' + esc(it.label) + '</div>').join('');
  document.body.appendChild(m);
  const w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = Math.min(x, innerWidth - w - 8) + 'px';
  m.style.top = Math.min(y, innerHeight - h - 8) + 'px';
  $$('.ctx-item', m).forEach(el => el.onclick = () => {
    const act = el.dataset.act; closeCtxMenu();
    const fn = items.find(i => i.act === act);
    if (fn && fn.run) fn.run();
  });
  setTimeout(() => document.addEventListener('pointerdown', closeCtxMenu, { once: true }), 0);
}

/* 统一的“文件操作”菜单：来源可以是文本库条目，也可以是知识架构里的节点 */
function entryActionMenu(ev, opt) {
  ev.preventDefault(); ev.stopPropagation();
  const ids = opt.entryIds && opt.entryIds.length ? opt.entryIds : (opt.entryId ? [opt.entryId] : []);
  const knIds = opt.knIds || [];
  const items = [
    { act: 'read', label: '沉浸阅读', hidden: !ids.length, run: () => openReader(ids[0]) },
    { act: 'ws', label: '打开文件工作台', hidden: !ids.length, run: () => { state.currentEntryId = ids[0]; setView('files'); } },
    { act: 'pipe', label: '加入内容流水线（' + (ids.length || knIds.length) + ' 项）', run: () => addToPool('pipe', ids, knIds) },
    { act: 'studio', label: '加入思维整理风暴（' + (ids.length || knIds.length) + ' 项）', run: () => addToPool('studio', ids, knIds) },
    { act: 'pipeGo', label: '直接去内容流水线 →', run: () => { addToPool('pipe', ids, knIds); state.pipeTab = 'multi'; setView('pipeline'); } },
    { act: 'studioGo', label: '直接去思维整理风暴 →', run: () => { addToPool('studio', ids, knIds); state.studioTab = 'storm'; setView('studio'); } },
  ];
  showCtxMenu(ev.clientX, ev.clientY, items);
}
function addToPool(kind, entryIds, knIds) {
  v13init();
  const set = kind === 'pipe' ? state.pipeSel : state.studioSel;
  (entryIds || []).forEach(i => i && set.add(+i));
  if (knIds && knIds.length) knNodesToEntries(knIds).forEach(i => set.add(+i));
  toast('已加入' + (kind === 'pipe' ? '内容流水线' : '思维整理风暴') + '，共 ' + set.size + ' 项');
}
async function knNodesToEntries(knIds) {
  const out = [];
  for (const id of knIds) {
    try {
      const n = await api('/kn/nodes/' + id);
      if (n && n.source_kind === 'entry' && n.source_ref) out.push(+n.source_ref);
      else if (n && n.domain) out.push(0);
    } catch (e) { }
  }
  return out.filter(Boolean);
}

/* ---------- 文本库（条目 + 产出，合并了原「文件库」） ---------- */
async function renderLibraryTabs(c) {
  v13init();
  c.innerHTML = '<div class="vtabs">'
    + '<button class="vtab ' + (state.libTab === 'entries' ? 'on' : '') + '" data-lt="entries"><svg><use href="#i-book"/></svg>条目</button>'
    + '<button class="vtab ' + (state.libTab === 'outputs' ? 'on' : '') + '" data-lt="outputs"><svg><use href="#i-save"/></svg>产出与文件库</button>'
    + '<div class="spacer"></div>'
    + '<button class="btn btn-sm" id="ltRead">沉浸阅读当前</button>'
    + '<button class="btn btn-sm btn-primary" id="ltNew"><svg><use href="#i-plus"/></svg>新建文本</button>'
    + '</div><div id="ltBody" class="lt-body"></div>';
  $$('.vtab', c).forEach(b => b.onclick = () => { state.libTab = b.dataset.lt; renderLibraryTabs(c); });
  $('#ltNew').onclick = () => openEntryModal(null);
  $('#ltRead').onclick = () => state.currentEntryId ? openReader(state.currentEntryId) : toast('先选一篇', 'warn');
  const body = $('#ltBody');
  if (state.libTab === 'outputs') { await renderOutputs(body); }
  else { await renderLibrary(body); }
}

/* ---------- 文件工作台（单文件工作台；文件夹扫描已移到设置） ---------- */
async function renderFilesWork(c) {
  v13init();
  if (!state.categories.flat.length) await loadCategories();
  c.innerHTML = '<div class="fw">'
    + '<div class="fw-side">'
    + '<div class="list-toolbar"><input id="fwSearch" placeholder="搜索文件 / 标题 / 内容…" style="flex:1"></div>'
    + '<div class="fw-list" id="fwList"><div class="empty"><span class="spin"></span></div></div>'
    + '</div>'
    + '<div class="fw-main"><div class="lib-col detail" id="libDetail"></div></div>'
    + '</div>';
  const load = async (q) => {
    const data = await api('/entries?limit=300&brief=1' + (q ? '&q=' + encodeURIComponent(q) : ''));
    const box = $('#fwList');
    if (!data.entries.length) { box.innerHTML = '<div class="empty">没有匹配的文件</div>'; return; }
    box.innerHTML = data.entries.map(e => '<div class="fw-item ' + (state.currentEntryId === e.id ? 'active' : '') + '" data-id="' + e.id + '">'
      + '<div class="fw-t">' + esc(e.title) + '</div>'
      + '<div class="fw-m"><span class="badge-src ' + e.source_type + '">' + srcLabel(e.source_type) + '</span>'
      + '<span>' + esc((e.created_at || '').slice(0, 10)) + '</span><span>' + words(e.word_count) + ' 字</span></div></div>').join('');
    $$('#fwList .fw-item').forEach(it => {
      it.onclick = () => { state.currentEntryId = +it.dataset.id; $$('#fwList .fw-item').forEach(x => x.classList.toggle('active', x === it)); renderDetail(); };
      it.oncontextmenu = (ev) => entryActionMenu(ev, { entryId: +it.dataset.id });
    });
  };
  $('#fwSearch').addEventListener('input', debounce(e => load(e.target.value.trim()), 260));
  await load('');
  if (!state.currentEntryId) { const first = $('#fwList .fw-item'); if (first) state.currentEntryId = +first.dataset.id; }
  renderDetail();
}

/* ---------- 内容流水线 ---------- */
async function renderPipelineHub(c) {
  v13init();
  const all = await api('/entries?limit=500&brief=1');
  const byId = new Map(all.entries.map(e => [e.id, e]));
  if (!state.pipeTab) state.pipeTab = 'dispatch';
  c.innerHTML = '<div class="vtabs">'
    + '<button class="vtab ' + (state.pipeTab === 'dispatch' ? 'on' : '') + '" data-pt="dispatch">执行官分发</button>'
    + '<button class="vtab ' + (state.pipeTab === 'single' ? 'on' : '') + '" data-pt="single">单文件整理</button>'
    + '<button class="vtab ' + (state.pipeTab === 'multi' ? 'on' : '') + '" data-pt="multi">多文件组合</button>'
    + '<button class="vtab ' + (state.pipeTab === 'domain' ? 'on' : '') + '" data-pt="domain">领域流水线</button>'
    + '<div class="spacer"></div><span class="hint">选中：' + state.pipeSel.size + ' 项</span></div>'
    + '<div id="pipeBody"></div>';
  $$('.vtab', c).forEach(b => b.onclick = () => { state.pipeTab = b.dataset.pt; renderPipelineHub(c); });
  const body = $('#pipeBody');
  if (state.pipeTab === 'dispatch') return pipeDispatch(body, all.entries, byId);
  if (state.pipeTab === 'single') return pipeSingle(body, all.entries);
  if (state.pipeTab === 'multi') return pipeMulti(body, all.entries, byId);
  return pipeDomain(body, all.entries, byId);
}

/* ---------- 执行官分发（v1.12）：AI执行官 / 美发执行官 × 视角 × 平台 ---------- */
async function pipeDispatch(body, entries, byId) {
  let meta;
  try { meta = await api('/executors'); } catch (e) { body.innerHTML = '<div class="card"><div class="empty">加载执行官失败：' + esc(e.message) + '</div></div>'; return; }
  const personas = meta.executors || [], persps = meta.perspectives || [], plats = meta.platforms || [];
  state.exe = state.exe || { persona: (personas[0] || {}).key || 'AI执行官', perspective: (persps[0] || {}).key || 'first', platform: 'X', useAI: false, save: false };
  if (!state.exe.sel) state.exe.sel = new Set([...state.pipeSel]);
  const ex = state.exe;
  if (!personas.some(x => x.key === ex.persona)) ex.persona = (personas[0] || {}).key || 'AI执行官';
  const platByKey = {}; plats.forEach(x => platByKey[x.key] = x);
  body.innerHTML = '<div class="card exe-card">'
    + '<div class="panel-title"><svg><use href="#i-sparkle"/></svg>执行官分发 · 按《全平台自媒体完整方案》做平台适配</div>'
    + '<div class="hint" style="margin:6px 0 2px">先自动去口水化，再按执行官（AI 教育 / 美发）与视角改写：钩子、结构、语气、载体全部按目标平台重排；同一套色系与判断口径跨平台统一。</div>'
    + '<div class="exe-step"><span class="step-n">1</span> 选执行官</div>'
    + '<div class="exe-personas" id="exePersonas">' + personas.map((x, i) => '<div class="exe-persona ' + (ex.persona === x.key ? 'on' : '') + '" data-p="' + esc(x.key) + '"><div class="ep-ico">' + (i ? '✂' : 'AI') + '</div><div><div class="ep-t">' + esc(x.label) + '</div><div class="ep-d">' + esc(x.desc) + '</div><div class="ep-d2">' + esc(x.tone) + '</div></div></div>').join('') + '</div>'
    + '<div class="exe-step"><span class="step-n">2</span> 换视角（同一素材换个说法）</div>'
    + '<div class="exe-persp" id="exePersp">' + persps.map(x => '<button class="exe-pbtn ' + (ex.perspective === x.key ? 'on' : '') + '" data-pv="' + esc(x.key) + '">' + esc(x.label) + '</button>').join('') + '</div>'
    + '<div class="exe-step"><span class="step-n">3</span> 选素材（可多篇，自动去口水化、提炼判断）</div>'
    + '<div class="pickbar" id="exeChips"></div>'
    + '<div class="field-row"><label class="field"><span>添加素材</span><select id="exeAdd"><option value="">＋ 选择文件…</option>' + entries.map(e => '<option value="' + e.id + '">' + esc(e.title.slice(0, 50)) + '</option>').join('') + '</select></label><label class="field"><span>或粘贴原文</span><textarea id="exeText" rows="3" placeholder="粘贴口播稿/访谈/字幕原样，会自动去口水话"></textarea></label></div>'
    + '<div class="exe-step"><span class="step-n">4</span> 目标平台</div>'
    + '<div class="exe-platforms" id="exePlatforms">' + ['全部'].concat(plats.map(x => x.key)).map(p => '<button class="exe-plat ' + (ex.platform === p ? 'on' : '') + '" data-pl="' + esc(p) + '"><span>' + esc(p) + '</span>' + (p !== '全部' && platByKey[p] ? '<em>' + esc(platByKey[p].role) + '</em>' : '') + '</button>').join('') + '</div>'
    + '<div class="row-btns" style="margin-top:14px"><button class="btn btn-primary" id="exeGo"><svg><use href="#i-sparkle"/></svg>生成分发稿</button><label class="exe-ai"><input type="checkbox" id="exeAI"' + (ex.useAI ? ' checked' : '') + '> 用 AI 润色（需已接 API）</label><label class="exe-ai"><input type="checkbox" id="exeSave"' + (ex.save ? ' checked' : '') + '> 同时存入整理库</label><span id="exeOut" class="hint"></span></div>'
    + '</div><div id="exeResult"></div>';
  const paint = () => {
    const list = [...ex.sel].map(id => byId.get(id)).filter(Boolean);
    $('#exeChips').innerHTML = list.length ? list.map(e => '<span class="chip" data-id="' + e.id + '">' + esc(e.title.slice(0, 22)) + '<b>×</b></span>').join('') : '<span class="hint">还没有选素材。从下拉里加，或去文本库/知识架构右键「加入内容流水线」。</span>';
    $$('#exeChips .chip').forEach(ch => ch.onclick = () => { ex.sel.delete(+ch.dataset.id); paint(); });
  };
  paint();
  $$('#exePersonas .exe-persona').forEach(el => el.onclick = () => { ex.persona = el.dataset.p; $$('#exePersonas .exe-persona').forEach(x => x.classList.toggle('on', x === el)); });
  $$('#exePersp .exe-pbtn').forEach(el => el.onclick = () => { ex.perspective = el.dataset.pv; $$('#exePersp .exe-pbtn').forEach(x => x.classList.toggle('on', x === el)); });
  $$('#exePlatforms .exe-plat').forEach(el => el.onclick = () => { ex.platform = el.dataset.pl; $$('#exePlatforms .exe-plat').forEach(x => x.classList.toggle('on', x === el)); });
  $('#exeAdd').onchange = e => { if (e.target.value) { ex.sel.add(+e.target.value); paint(); } };
  $('#exeAI').onchange = e => { ex.useAI = e.target.checked; };
  $('#exeSave').onchange = e => { ex.save = e.target.checked; };
  $('#exeGo').onclick = async () => {
    const ids = [...ex.sel]; const text = $('#exeText').value.trim();
    if (!ids.length && !text) return toast('先选素材或粘贴原文', 'warn');
    const btn = $('#exeGo'); btn.disabled = true; $('#exeOut').textContent = '生成中…';
    try {
      const r = await api('/dispatch', { method: 'POST', body: { persona: ex.persona, perspective: ex.perspective, platform: ex.platform, entry_ids: ids, text, use_ai: ex.useAI, save: ex.save } });
      $('#exeOut').textContent = '';
      renderDispatchResult($('#exeResult'), r);
    } catch (e) { toast(e.message, 'err'); $('#exeOut').textContent = ''; }
    finally { btn.disabled = false; }
  };
}

function renderDispatchResult(box, r) {
  const modeTxt = r.mode === 'ai' ? 'AI 润色' : '离线规则版（接入 API 后可选 AI 润色）';
  box.innerHTML = '<div class="card"><div class="result-head"><b>' + esc(r.persona) + ' · ' + esc(r.perspective) + '</b><span class="hint">' + r.items.length + ' 个平台 · 共 ' + words(r.chars) + ' 字 · ' + esc(modeTxt) + (r.saved ? ' · 已存入整理库' : '') + '</span></div>'
    + '<div class="exe-items">' + r.items.map((it, i) => '<div class="exe-item" data-i="' + i + '">'
      + '<div class="exe-item-h"><b>' + esc(it.platform) + '</b><span class="chip mini">' + esc(it.platform_role || '') + '</span><span class="hint">' + esc(it.platform_forms || '') + ' · ' + words(it.chars) + ' 字</span><button class="btn btn-sm" data-copy="' + i + '">复制</button></div>'
      + '<div class="exe-item-m">' + esc(it.title) + '</div>'
      + '<details class="fold" open><summary>查看完整分发稿</summary><pre class="doc-pre">' + esc(it.draft) + '</pre></details>'
      + '<div class="hint">发布要点：' + esc(it.platform_note || '') + '</div></div>').join('') + '</div></div>';
  $$('.exe-item [data-copy]', box).forEach(btn => btn.onclick = () => { const it = r.items[+btn.dataset.copy]; navigator.clipboard.writeText(it.draft); toast('已复制 ' + it.platform + ' 分发稿'); });
}

function pipeSingle(body, entries) {
  body.innerHTML = '<div class="card">'
    + '<div class="panel-title"><svg><use href="#i-flow"/></svg>单文件 → 整理 / 凝练 / 风暴解读 → 成稿</div>'
    + '<div class="field-row"><label class="field"><span>从文本库选</span><select id="psEntry"><option value="">— 直接粘贴 —</option>'
    + entries.map(e => '<option value="' + e.id + '">' + esc(e.title.slice(0, 50)) + '</option>').join('') + '</select></label>'
    + '<label class="field small"><span>平台</span><select id="psPlatform"><option>通用</option><option>抖音</option><option>小红书</option><option>B站</option><option>公众号</option></select></label></div>'
    + '<label class="field"><span>或粘贴原文</span><textarea id="psText" rows="8" placeholder="把口播稿、字幕、访谈原样贴进来，会自动去口水话、凝练思想、补风暴解读"></textarea></label>'
    + '<div class="hint">提示：如果是视频链接，先去「转写工坊」（左侧「转写工坊」入口已并入流水线）转成文本，再回来整理。</div>'
    + '<div class="row-btns"><button class="btn btn-primary" id="psGo"><svg><use href="#i-sparkle"/></svg>生成成稿</button>'
    + '<button class="btn" id="psTranscribe">去转写视频</button><span id="psOut" class="hint"></span></div>'
    + '</div><div id="psResult"></div>';
  $('#psTranscribe').onclick = () => setView('convert');
  $('#psGo').onclick = async () => {
    const eid = +$('#psEntry').value;
    const text = $('#psText').value.trim();
    if (!eid && !text) return toast('先选一篇或粘贴文本', 'warn');
    const btn = $('#psGo'); btn.disabled = true; $('#psOut').textContent = '生成中…';
    try {
      const r = await api('/pipeline', { method: 'POST', body: { entry_ids: eid ? [eid] : [], text, platform: $('#psPlatform').value, domain: '通用' } });
      $('#psOut').textContent = '';
      renderPipelineResult($('#psResult'), r, { entry_ids: eid ? [eid] : [], text });
    } catch (e) { toast(e.message, 'err'); $('#psOut').textContent = ''; }
    finally { btn.disabled = false; }
  };
}

function pipeMulti(body, entries, byId) {
  const sel = [...state.pipeSel].map(id => byId.get(id)).filter(Boolean);
  body.innerHTML = '<div class="card">'
    + '<div class="panel-title"><svg><use href="#i-merge"/></svg>多文件 → 合并成一篇新文档</div>'
    + '<div class="pickbar" id="pmChips"></div>'
    + '<div class="field-row"><label class="field"><span>添加文件</span><select id="pmAdd"><option value="">＋ 选择文件…</option>'
    + entries.map(e => '<option value="' + e.id + '"' + (state.pipeSel.has(e.id) ? ' disabled' : '') + '>' + esc(e.title.slice(0, 50)) + '</option>').join('') + '</select></label>'
    + '<label class="field small"><span>风格</span><select id="pmStyle"><option>深度长文</option><option>口播稿</option><option>要点清单</option></select></label>'
    + '<label class="field small"><span>平台</span><select id="pmPlatform"><option>通用</option><option>抖音</option><option>小红书</option><option>B站</option><option>公众号</option></select></label></div>'
    + '<div class="row-btns"><button class="btn btn-primary" id="pmGo"><svg><use href="#i-merge"/></svg>合并 ' + sel.length + ' 篇</button>'
    + '<button class="btn" id="pmClear">清空</button><span id="pmOut" class="hint"></span></div></div><div id="pmResult"></div>';
  const paint = () => {
    const list = [...state.pipeSel].map(id => byId.get(id)).filter(Boolean);
    $('#pmChips').innerHTML = list.length ? list.map(e => '<span class="chip" data-id="' + e.id + '">' + esc(e.title.slice(0, 22)) + '<b>×</b></span>').join('')
      : '<span class="hint">还没有选文件。从下拉里加，或去文本库/知识架构里右键「加入内容流水线」。</span>';
    $$('#pmChips .chip').forEach(ch => ch.onclick = () => { state.pipeSel.delete(+ch.dataset.id); renderPipelineHub($('#content')); });
    $('#pmGo').textContent = '合并 ' + list.length + ' 篇';
  };
  paint();
  $('#pmAdd').onchange = e => { if (e.target.value) { state.pipeSel.add(+e.target.value); renderPipelineHub($('#content')); } };
  $('#pmClear').onclick = () => { state.pipeSel.clear(); renderPipelineHub($('#content')); };
  $('#pmGo').onclick = async () => {
    const ids = [...state.pipeSel];
    if (ids.length < 2) return toast('至少选 2 篇', 'warn');
    const btn = $('#pmGo'); btn.disabled = true; $('#pmOut').textContent = '合并中…';
    try {
      const r = await api('/combine', { method: 'POST', body: { entry_ids: ids, style: $('#pmStyle').value, platform: $('#pmPlatform').value } });
      $('#pmOut').textContent = '';
      $('#pmResult').innerHTML = '<div class="card"><div class="result-head"><b>' + esc(r.title) + '</b><span class="hint">' + (r.mode === 'ai' ? 'AI 润色' : '离线整合') + ' · ' + r.sources.length + ' 篇</span></div>'
        + '<pre class="doc-pre">' + esc(r.content) + '</pre>'
        + '<div class="row-btns"><button class="btn btn-primary" id="pmSave">保存为新条目</button><button class="btn" id="pmCopy">复制</button>'
        + '<button class="btn" id="pmToStudio">拿去思维整理</button></div></div>';
      $('#pmSave').onclick = async () => { const s = await api('/combine', { method: 'POST', body: { entry_ids: ids, style: $('#pmStyle').value, platform: $('#pmPlatform').value, save: true } }); toast('已保存为派生条目 #' + s.entry_id); };
      $('#pmCopy').onclick = () => { navigator.clipboard.writeText(r.content); toast('已复制'); };
      $('#pmToStudio').onclick = () => { state.studioSel = new Set(ids); state.studioTab = 'storm'; setView('studio'); };
    } catch (e) { toast(e.message, 'err'); $('#pmOut').textContent = ''; }
    finally { btn.disabled = false; }
  };
}

const PIPE_DOMAINS = [
  { k: 'AI自媒体', d: '把素材整理成可以发的 AI 自媒体内容：钩子、观点、案例、金句、结尾 CTA' },
  { k: 'AI教育', d: '整理成课程/讲义：目标、前置、概念、步骤、误区、练习' },
  { k: '美发', d: '整理成美发专业内容：发质脸型判断、操作步骤、产品工具、客户话术' },
];
function pipeDomain(body, entries, byId) {
  body.innerHTML = '<div class="card">'
    + '<div class="panel-title"><svg><use href="#i-grid"/></svg>领域流水线：按你的业务线成稿</div>'
    + '<div class="dom-cards" id="pdCards">' + PIPE_DOMAINS.map((d, i) =>
      '<div class="dom-card ' + (i === 0 ? 'on' : '') + '" data-d="' + d.k + '"><div class="dc-t">' + d.k + '</div><div class="dc-d">' + d.d + '</div></div>').join('') + '</div>'
    + '<div class="pickbar" id="pdChips"></div>'
    + '<div class="field-row"><label class="field"><span>添加素材</span><select id="pdAdd"><option value="">＋ 选择文件…</option>'
    + entries.map(e => '<option value="' + e.id + '">' + esc(e.title.slice(0, 50)) + '</option>').join('') + '</select></label>'
    + '<label class="field small"><span>平台</span><select id="pdPlatform"><option>抖音</option><option>小红书</option><option>B站</option><option>公众号</option><option>通用</option></select></label></div>'
    + '<div class="row-btns"><button class="btn btn-primary" id="pdGo"><svg><use href="#i-sparkle"/></svg>生成成稿</button><span id="pdOut" class="hint"></span></div></div><div id="pdResult"></div>';
  let dom = 'AI自媒体';
  let sel = new Set();
  const paint = () => {
    $('#pdChips').innerHTML = sel.size ? [...sel].map(id => { const e = byId.get(id); return '<span class="chip" data-id="' + id + '">' + esc((e ? e.title : '#' + id).slice(0, 22)) + '<b>×</b></span>'; }).join('')
      : '<span class="hint">选 1 篇或多篇素材（也可先去知识架构右键加入）。</span>';
    $$('#pdChips .chip').forEach(ch => ch.onclick = () => { sel.delete(+ch.dataset.id); paint(); });
  };
  paint();
  $$('#pdCards .dom-card').forEach(cd => cd.onclick = () => { dom = cd.dataset.d; $$('#pdCards .dom-card').forEach(x => x.classList.toggle('on', x === cd)); });
  $('#pdAdd').onchange = e => { if (e.target.value) { sel.add(+e.target.value); paint(); } };
  $('#pdGo').onclick = async () => {
    if (!sel.size) return toast('先选素材', 'warn');
    const btn = $('#pdGo'); btn.disabled = true; $('#pdOut').textContent = '生成中…';
    try {
      const r = await api('/pipeline', { method: 'POST', body: { entry_ids: [...sel], domain: dom, platform: $('#pdPlatform').value } });
      $('#pdOut').textContent = '';
      renderPipelineResult($('#pdResult'), r, { entry_ids: [...sel] }, dom);
    } catch (e) { toast(e.message, 'err'); $('#pdOut').textContent = ''; }
    finally { btn.disabled = false; }
  };
}

function renderPipelineResult(box, r, src, domain) {
  box.innerHTML = '<div class="card"><div class="result-head"><b>' + esc(r.title) + '</b>'
    + '<span class="hint">' + esc(r.domain || domain || '通用') + ' · ' + r.chars + ' 字 · 素材 ' + (r.source_titles || []).length + ' 篇</span></div>'
    + '<div class="psec"><div class="ps-t">标题备选</div>' + r.titles.map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
    + '<div class="psec"><div class="ps-t">开场钩子</div>' + r.hook.map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
    + r.sections.map(s => '<div class="psec"><div class="ps-t">' + esc(s.name) + '</div>' + s.points.map(p => '<div class="ps-l">· ' + esc(p) + '</div>').join('') + '</div>').join('')
    + (r.quotes && r.quotes.length ? '<div class="psec"><div class="ps-t">可直接引用的原话</div>' + r.quotes.map(q => '<div class="ps-l">「' + esc(q) + '」</div>').join('') + '</div>' : '')
    + '<div class="psec"><div class="ps-t">结尾行动</div>' + r.cta.map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
    + '<div class="psec"><div class="ps-t">平台适配</div><div class="ps-l">' + esc(r.platform_note) + '</div></div>'
    + '<details class="fold"><summary>查看完整 Markdown 成稿（' + r.chars + ' 字）</summary><pre class="doc-pre">' + esc(r.draft) + '</pre></details>'
    + '<div class="row-btns"><button class="btn btn-primary" id="prSave">保存为条目</button><button class="btn" id="prCopy">复制成稿</button></div></div>';
  $('#prCopy').onclick = () => { navigator.clipboard.writeText(r.draft); toast('已复制'); };
  $('#prSave').onclick = async () => {
    try {
      const body = Object.assign({ save: true, domain: r.domain }, src);
      if (domain) body.domain = domain;
      const s = await api('/pipeline', { method: 'POST', body });
      toast('已保存 #' + (s.entry_id || '')); 
    } catch (e) { toast(e.message, 'err'); }
  };
}

/* ---------- 思维整理风暴（风暴 + 思想整理 合并） ---------- */
async function renderStudio(c) {
  v13init();
  const all = await api('/entries?limit=500&brief=1');
  const byId = new Map(all.entries.map(e => [e.id, e]));
  c.innerHTML = '<div class="vtabs">'
    + '<button class="vtab ' + (state.studioTab === 'storm' ? 'on' : '') + '" data-st="storm">思维风暴</button>'
    + '<button class="vtab ' + (state.studioTab === 'refine' ? 'on' : '') + '" data-st="refine">思想整理</button>'
    + '<div class="spacer"></div><span class="hint">选中：' + state.studioSel.size + ' 项</span></div>'
    + '<div id="stBody"></div>';
  $$('.vtab', c).forEach(b => b.onclick = () => { state.studioTab = b.dataset.st; renderStudio(c); });
  const body = $('#stBody');
  const selCount = state.studioSel.size;
  body.innerHTML = '<div class="card">'
    + '<div class="panel-title"><svg><use href="#i-bolt"/></svg>' + (state.studioTab === 'storm' ? '思维风暴：从一个观点拓展更多可能' : '思想整理：把口头叙事重排成有逻辑、有方法、有支撑的表达') + '</div>'
    + '<div class="pickbar" id="stChips"></div>'
    + '<div class="field-row"><label class="field"><span>选文件（可多选，多选会先合并再处理）</span><select id="stAdd"><option value="">＋ 选择文件…</option>'
    + all.entries.map(e => '<option value="' + e.id + '">' + esc(e.title.slice(0, 50)) + '</option>').join('') + '</select></label></div>'
    + '<label class="field"><span>或粘贴原文</span><textarea id="stText" rows="7" placeholder="粘贴一段口播/访谈/笔记"></textarea></label>'
    + '<div class="row-btns"><button class="btn btn-primary" id="stGo"><svg><use href="#i-sparkle"/></svg>生成</button>'
    + '<button class="btn" id="stClear">清空选择</button><span id="stOut" class="hint"></span></div></div><div id="stResult"></div>';
  const paint = () => {
    $('#stChips').innerHTML = state.studioSel.size ? [...state.studioSel].map(id => { const e = byId.get(id); return '<span class="chip" data-id="' + id + '">' + esc((e ? e.title : '#' + id).slice(0, 22)) + '<b>×</b></span>'; }).join('') : '<span class="hint">没有选文件；也可在文本库/知识架构右键「加入思维整理风暴」。</span>';
    $$('#stChips .chip').forEach(ch => ch.onclick = () => { state.studioSel.delete(+ch.dataset.id); renderStudio($('#content')); });
  };
  paint();
  $('#stAdd').onchange = e => { if (e.target.value) { state.studioSel.add(+e.target.value); renderStudio($('#content')); } };
  $('#stClear').onclick = () => { state.studioSel.clear(); renderStudio($('#content')); };
  $('#stGo').onclick = async () => {
    const ids = [...state.studioSel];
    const text = $('#stText').value.trim();
    if (!ids.length && !text) return toast('先选文件或粘贴文本', 'warn');
    const payloadText = text;
    const multiIds = (ids.length > 1 && !text) ? ids : null;
    const btn = $('#stGo'); btn.disabled = true; $('#stOut').textContent = '生成中…';
    try {
      let r;
      if (state.studioTab === 'storm') {
        r = await api('/brainstorm', { method: 'POST', body: ids.length === 1 && !text ? { entry_id: ids[0] } : (multiIds ? { entry_ids: multiIds, title: (byId.get(ids[0]) || {}).title || '' } : { text: payloadText, title: ids.length ? (byId.get(ids[0]) || {}).title : '' }) });
        $('#stResult').innerHTML = '<div class="card"><div class="result-head"><b>' + esc(r.title) + '</b><span class="hint">' + (r.mode === 'ai' ? 'AI' : '离线引擎') + '</span></div>'
          + '<div class="psec"><div class="ps-t">核心命题</div><div class="ps-l">' + esc(r.core) + '</div></div>'
          + '<div class="psec"><div class="ps-t">论点</div>' + (r.theses || []).map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
          + '<div class="psec"><div class="ps-t">论据 / 素材</div>' + (r.evidences || []).map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
          + '<div class="psec"><div class="ps-t">边界与反例</div>' + (r.boundaries || []).map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
          + '<div class="psec"><div class="ps-t">可执行动作</div>' + (r.actions || []).map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
          + (r.quotes && r.quotes.length ? '<div class="psec"><div class="ps-t">金句</div>' + r.quotes.map(q => '<div class="ps-l">「' + esc(q) + '」</div>').join('') + '</div>' : '')
          + '<div class="psec"><div class="ps-t">深挖角度</div>' + (r.angles || []).map(a => '<div class="ps-l">· ' + esc(typeof a === 'string' ? a : (a.q || a.title || '')) + '</div>').join('') + '</div>'
          + '<details class="fold"><summary>展开完整拓展稿</summary><pre class="doc-pre">' + esc(r.draft) + '</pre></details>'
          + '<div class="row-btns"><button class="btn btn-primary" id="stSave">保存为条目</button><button class="btn" id="stCopy">复制</button></div></div>';
      } else {
        r = await api('/restructure', { method: 'POST', body: ids.length === 1 && !text ? { entry_id: ids[0] } : (multiIds ? { entry_ids: multiIds, title: (byId.get(ids[0]) || {}).title || '' } : { text: payloadText, title: ids.length ? (byId.get(ids[0]) || {}).title : '' }) });
        $('#stResult').innerHTML = '<div class="card"><div class="result-head"><b>' + esc(r.title) + '</b><span class="hint">' + (r.mode === 'ai' ? 'AI' : '离线引擎') + '</span></div>'
          + '<div class="psec"><div class="ps-t">他到底在讲什么</div><div class="ps-l">' + esc(r.claim) + '</div></div>'
          + '<div class="psec"><div class="ps-t">逻辑链</div>' + (r.chain || []).map(x => '<div class="ps-l"><b>' + esc(x.tag) + '</b> ' + esc(x.text) + '</div>').join('') + '</div>'
          + (r.sections || []).map(s => '<div class="psec"><div class="ps-t">' + esc(s.name) + '</div>' + (s.points || []).map(p => '<div class="ps-l">· ' + esc(p) + '</div>').join('') + '</div>').join('')
          + '<div class="psec"><div class="ps-t">方法</div>' + (r.methods || []).map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
          + '<div class="psec"><div class="ps-t">支撑材料</div>' + (r.evidences || []).map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
          + '<div class="psec"><div class="ps-t">边界与代价</div>' + (r.boundaries || []).map(t => '<div class="ps-l">· ' + esc(t) + '</div>').join('') + '</div>'
          + '<details class="fold" open><summary>完整重写稿</summary><pre class="doc-pre">' + esc(r.draft) + '</pre></details>'
          + '<div class="row-btns"><button class="btn btn-primary" id="stSave">保存为派生条目</button><button class="btn" id="stCopy">复制</button></div></div>';
      }
      const saveBody = () => (state.studioTab === 'storm'
        ? (ids.length === 1 && !text ? { entry_id: ids[0], save: true } : { text: payloadText, save: true })
        : (ids.length === 1 && !text ? Object.assign({ entry_id: ids[0], save: true }, { mode: 'offline' }) : { text: payloadText, save: true, mode: 'offline' }));
      $('#stCopy').onclick = () => { navigator.clipboard.writeText(r.draft); toast('已复制'); };
      $('#stSave').onclick = async () => {
        try {
          const path = state.studioTab === 'storm' ? '/brainstorm' : '/restructure';
          const s = await api(path, { method: 'POST', body: saveBody() });
          toast('已保存 #' + (s.entry_id || ''));
        } catch (e) { toast(e.message, 'err'); }
      };
    } catch (e) { toast(e.message, 'err'); }
    finally { btn.disabled = false; $('#stOut').textContent = ''; }
  };
}

/* ---------- 领域管理（创作区） ---------- */
async function renderDomains(c) {
  c.innerHTML = '<div class="card"><div class="empty"><span class="spin"></span> 正在统计…</div></div>';
  const [r, st0] = await Promise.all([api('/kn/domains'), api('/stats')]);
  c.innerHTML = '<div class="card">'
    + '<div class="panel-title"><svg><use href="#i-grid"/></svg>领域管理：每个文件属于哪个领域，就进哪个树</div>'
    + '<div class="hint" style="margin-bottom:12px">领域来自对每篇正文的扫描（关键词聚类）。过泛的领域（信息 / 老师 / 事情…）建议改名或合并；改完会同步知识架构与 Obsidian 库。</div>'
    + (r.suggestions && r.suggestions.length ? '<div class="kd-sug"><b>建议</b>' + r.suggestions.slice(0, 8).map(s => '<div class="kd-sug-row"><span>' + esc(s.reason) + '</span><button class="btn btn-sm btn-primary kd-apply" data-from="' + esc(s.from) + '" data-to="' + esc(s.to) + '" data-mode="' + (s.mode === 'rename' ? 'rename' : 'merge') + '">' + (s.mode === 'rename' ? '改名' : '合并') + '</button></div>').join('') + '</div>' : '')
    + '<div class="kd-list" id="kdList2">' + (r.domains || []).map(d => '<div class="kd-row" data-dom="' + esc(d.domain || '') + '">'
      + '<div class="kd-name"><b>' + esc(d.domain || '未分领域') + '</b><span class="kb">' + d.count + '</span>' + (d.generic ? ' <span class="kd-warn">过泛</span>' : '') + '</div>'
      + '<div class="kd-fields"><input class="kd-new" placeholder="新名字（留空不改）" value="' + esc(d.suggest || '') + '">'
      + '<label class="check"><input type="checkbox" class="kd-merge"> 合并进同名领域</label>'
      + '<button class="btn btn-sm kd-go">改名</button></div></div>').join('') + '</div>'
    + '<div class="row-btns"><button class="btn btn-primary" id="kdRescan"><svg><use href="#i-sparkle"/></svg>重新扫描全部文件，按领域归入知识架构</button>'
    + '<span class="hint">会读全部 ' + st0.entries + ' 篇（有多少读多少），可先预览</span></div>'
    + '</div>';
  $$('#kdList2 .kd-go').forEach(b => b.onclick = async () => {
    const row = b.closest('.kd-row'); const old = row.dataset.dom;
    const nv = row.querySelector('.kd-new').value.trim();
    if (!nv) return toast('先填新名字', 'warn');
    const merge = row.querySelector('.kd-merge').checked;
    try {
      const res = await api('/kn/domain/rename', { method: 'POST', body: { old, new: nv, merge } });
      toast('已' + (res.merged ? '并入' : '改为') + '「' + res.to + '」，影响 ' + res.renamed + ' 个节点');
      renderDomains($('#content'));
    } catch (e) { toast(e.message, 'err'); }
  });
  $$('.kd-apply').forEach(b => b.onclick = async () => {
    try {
      const ren = b.dataset.mode === 'rename';
      const res = await api('/kn/domain/rename', { method: 'POST', body: { old: b.dataset.from, new: b.dataset.to, merge: !ren } });
      toast((ren ? '已改名：' : '已合并：') + '「' + b.dataset.from + '」→「' + res.to + '」');
      renderDomains($('#content'));
    } catch (e) { toast(e.message, 'err'); }
  });
  $('#kdRescan').onclick = () => knAutoDialog();
}


/* ---------- 总览（紧凑版） ---------- */
async function renderDashboardV13(c) {
  c.innerHTML = '<div class="empty"><span class="spin"></span> 加载中…</div>';
  const [st, recent, cats] = await Promise.all([api('/stats'), api('/entries?limit=14&brief=1'), api('/categories')]);
  const flat = (cats.flat || []).filter(x => (x.count || 0) > 0).sort((a, b) => (b.count || 0) - (a.count || 0)).slice(0, 8);
  const uncat = (cats.flat || []).reduce((s, x) => s + (x.id == null ? (x.count || 0) : 0), 0);
  c.innerHTML = '<div class="dash">'
    + '<div class="dash-stats">'
    + '<div class="ds"><div class="k">条目</div><div class="v">' + st.entries + '</div></div>'
    + '<div class="ds"><div class="k">总字数</div><div class="v">' + words(st.words) + '</div></div>'
    + '<div class="ds"><div class="k">分类</div><div class="v">' + st.categories + '</div></div>'
    + '<div class="ds"><div class="k">派生</div><div class="v">' + st.combos + '</div></div>'
    + '<div class="ds"><div class="k">知识节点</div><div class="v" id="dsKn">—</div></div>'
    + '</div>'
    + '<div class="dash-mid">'
    + '<div class="dash-quick">'
    + [['library', 'i-plus', '新建 / 粘贴', '收录一条思想'],
      ['pipeline', 'i-flow', '内容流水线', '单篇/多篇 → 成稿'],
      ['studio', 'i-bolt', '思维整理风暴', '风暴 + 逻辑重排'],
      ['domains', 'i-grid', '领域管理', '按内容分领域'],
      ['reader', 'i-reader', '沉浸阅读', '长文舒适读']].map(q =>
      '<div class="dq" data-go="' + q[0] + '"><svg><use href="#' + q[1] + '"/></svg><div><div class="t">' + q[2] + '</div><div class="d">' + q[3] + '</div></div></div>').join('')
    + '</div>'
    + '<div class="dash-cats"><div class="dc-head">分类分布<span class="dc-tools"><button class="btn btn-sm" id="dcCatAll" title="按内容把未分类的原文全部归入分类">一键归类</button><button class="btn btn-sm btn-ghost" id="dcCatRefresh" title="刷新分类分布">刷新</button></span></div>'
    + '<div class="dc-uncat hint" id="dcUncat"></div>'
    + (flat.length ? flat.map(x => '<div class="dc-row"><span class="dc-n">' + esc(x.name) + '</span><span class="dc-bar"><i style="width:' + Math.max(4, Math.round(100 * (x.count || 0) / Math.max(1, flat[0].count || 1))) + '%"></i></span><span class="dc-c">' + (x.count || 0) + '</span></div>').join('') : '<div class="hint">还没有分类</div>')
    + '</div></div>'
    + '<div class="dash-recent"><div class="dr-head"><span>最近收录</span><span class="hint">双击进沉浸阅读 · 右键更多</span></div>'
    + '<div class="dr-list" id="drList"></div></div>'
    + '</div>';
  $$('.dq[data-go]').forEach(q => q.onclick = () => {
    const g = q.dataset.go;
    if (g === 'audioTrans' || g === 'videoTrans') { state.convertTab = g === 'videoTrans' ? 'video' : 'audio'; state.transcribeKind = state.convertTab; state.transcribeFile = null; setView('convert'); return; }
    setView(g);
  });
  api('/kn/tree').then(d => { const el = $('#dsKn'); if (el) el.textContent = (d.nodes || []).length; }).catch(() => { });
  const rl = $('#drList');
  if (!recent.entries.length) { rl.innerHTML = '<div class="empty">还没有内容。点「新建 / 粘贴」开始。</div>'; return; }
  rl.innerHTML = recent.entries.map(e => '<div class="dr-item" data-id="' + e.id + '">'
    + '<span class="dr-src ' + e.source_type + '">' + srcLabel(e.source_type) + '</span>'
    + '<span class="dr-t">' + esc(e.title) + '</span>'
    + '<span class="dr-c">' + words(e.word_count) + '字</span>'
    + '<span class="dr-d">' + esc((e.created_at || '').slice(5, 10)) + '</span></div>').join('');
  $$('#drList .dr-item').forEach(it => {
    it.onclick = () => { state.currentEntryId = +it.dataset.id; state.libCat = 'all'; setView('files'); };
    it.ondblclick = () => openReader(+it.dataset.id);
    it.oncontextmenu = (ev) => entryActionMenu(ev, { entryId: +it.dataset.id });
  });
}


/* ================================================================ v1.9.0: 图片转文本 */
async function renderOcr(c) {
  c.innerHTML = `<div class="work">
    <div class="card">
      <div class="panel-title"><svg><use href="#i-image"/></svg>图片转文本</div>
      <div class="hint" style="margin-bottom:10px">选择或拖拽图片（PNG / JPG / BMP / WEBP / TIFF），使用本地 OCR 提取图片里的文字；提取后可修改、保存到文本库并交给 AI 穿透整理。</div>
      <div class="ocr-drop" id="ocrDrop">
        <svg><use href="#i-image"/></svg>
        <div class="t">点击选择图片，或把图片拖到这里</div>
        <div class="hint">支持截图、照片、扫描件（文字越大越清晰，识别越准）</div>
        <input type="file" id="ocrFile" accept="image/*,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff" style="display:none">
      </div>
      <div id="ocrStatus" class="hint" style="margin-top:8px"></div>
    </div>
    <div class="card">
      <div class="panel-title"><svg><use href="#i-edit"/></svg>识别结果 <span class="count muted" id="ocrCount"></span></div>
      <div id="ocrResult"><div class="empty">① 选一张图片 → ② 识别文字 → ③ 保存到文本库 / AI 整理</div></div>
    </div>
  </div>`;
  const drop = $('#ocrDrop'); const fi = $('#ocrFile');
  if (!drop || !fi) return;
  drop.onclick = () => fi.click();
  fi.onchange = () => { const f = fi.files && fi.files[0]; fi.value = ''; if (f) ocrPickFile(f); };
  ['dragenter', 'dragover'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove('over'); }));
  drop.addEventListener('drop', e => { const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]; if (f) ocrPickFile(f); });
  if (state.ocrText) paintOcrResult(state.ocrText);
}
function paintOcrResult(text) {
  const box = $('#ocrResult'); if (!box) return;
  state.ocrText = text || '';
  const cnt = $('#ocrCount'); if (cnt) cnt.textContent = state.ocrText ? words(state.ocrText.length) + ' 字' : '';
  if (!state.ocrText) { box.innerHTML = '<div class="empty">① 选一张图片 → ② 识别文字 → ③ 保存到文本库 / AI 整理</div>'; return; }
  box.innerHTML = `<textarea id="ocrText" class="ocr-text" rows="14">${esc(state.ocrText)}</textarea>
    <div class="row-btns" style="margin-top:10px">
      <button class="btn btn-primary" id="ocrSave"><svg><use href="#i-plus"/></svg>保存到文本库</button>
      <button class="btn" id="ocrSaveAI"><svg><use href="#i-sparkle"/></svg>保存并 AI 穿透整理</button>
      <button class="btn btn-ghost" id="ocrCopy">复制全文</button>
      <button class="btn btn-ghost" id="ocrAgain">重新选择图片</button>
    </div>`;
  const ta = $('#ocrText');
  ta.oninput = () => { state.ocrText = ta.value; if (cnt) cnt.textContent = words(ta.value.length) + ' 字'; };
  $('#ocrCopy').onclick = () => copyText(ta.value);
  $('#ocrAgain').onclick = () => { state.ocrText = ''; paintOcrResult(''); const f2 = $('#ocrFile'); if (f2) f2.click(); };
  $('#ocrSave').onclick = () => ocrSave(false);
  $('#ocrSaveAI').onclick = () => ocrSave(true);
}
async function ocrPickFile(file) {
  if (!file) return;
  if (!/^image\/|\.(png|jpe?g|webp|bmp|tiff?)$/i.test(file.type || file.name || '')) { toast('请选择图片文件（PNG / JPG / WEBP / BMP / TIFF）', 'warn'); return; }
  if (file.size > 30 * 1024 * 1024) { toast('图片超过 30MB，请压缩后再试', 'warn'); return; }
  const st = $('#ocrStatus'); if (st) st.innerHTML = '<span class="spin"></span> 正在识别图片文字（本地 OCR）…';
  try {
    const data = await b64FromFile(file);
    const r = await api('/ocr', { method: 'POST', body: { name: file.name, data } });
    state.ocrName = file.name;
    if (st) st.textContent = `已识别《${file.name}》· ${r.chars} 字`;
    paintOcrResult(r.text);
  } catch (e) {
    if (st) st.innerHTML = `<span style="color:var(--danger)">识别失败：${esc(e.message)}</span>`;
    toast('识别失败：' + e.message, 'err');
  }
}
async function ocrSave(withAI) {
  const ta = $('#ocrText'); const text = (ta ? ta.value : state.ocrText || '').trim();
  if (!text) return toast('没有可保存的文字', 'warn');
  try {
    const title = ((state.ocrName || '图片文字').replace(/\.[^.]+$/, '') || '图片文字') + '（图片OCR）';
    const e = await api('/entries', { method: 'POST', body: { title, content: text, source_type: 'image', source_url: 'OCR:' + (state.ocrName || ''), tags: [] } });
    toast('已保存到文本库：' + (e.title || title));
    if (withAI && typeof runPenetrate === 'function') { try { await runPenetrate(e.id, false, false); } catch (err) { toast('AI 穿透失败：' + err.message, 'warn'); } }
    state.currentEntryId = e.id; state.ocrText = ''; state.ocrName = '';
    const box = $('#ocrResult'); if (box) box.innerHTML = `<div class="empty">已保存到文本库（#${e.id}）。可以 <a href="#/library" onclick="state.currentEntryId=${e.id};state.libCat='all';">打开文本库查看</a>，或继续选择下一张图片。</div>`;
    const cnt = $('#ocrCount'); if (cnt) cnt.textContent = '';
  } catch (e) { toast('保存失败：' + e.message, 'err'); }
}

/* ================================================================ v1.9.0: 自由模板（自定义技能） */
const SKILL_PRESETS = [
  { name: '费曼学习法', icon: '💡', description: '用最简单的话讲给小白，类比 + 例子 + 常见误解', prompt: '1) 先用一句话说明这篇内容到底在讲什么；2) 用「假设对方是完全没有基础的小白」能听懂的语言重新讲解，必须用至少 2 个生活化类比或例子；3) 列出原文中的关键概念并逐个解释；4) 指出 2~3 个最常见的误解并纠正；5) 最后给出可立即执行的动作清单。不要照抄原文，不要编造原文没有的事实。' },
  { name: 'SQ3R 深度阅读', icon: '📖', description: '浏览 → 提问 → 精读 → 复述 → 复习', prompt: '请按 SQ3R 法整理：S 浏览：用 5 条要点概括全文结构；Q 提问：提出 6~10 个关键问题（问题要具体可回答）；3R 阅读：逐题从原文找答案并标注依据； recite 复述：用自己的话连贯复述全文核心逻辑； review 复习：给出 3 个自测问题和答案。' },
  { name: '康奈尔笔记', icon: '📝', description: '线索栏 / 笔记栏 / 总结栏三段式', prompt: '把原文整理成康奈尔笔记格式：输出一个 Markdown 表格，三列分别为「线索栏（问题/关键词）」「笔记栏（要点/细节）」「总结栏（自己的总结）」，至少 6 行；最后再给出一段 5 句以内的总总结和 3 个复习问题。' },
  { name: '卡片盒笔记', icon: '🗂️', description: '原子化卡片：一卡一观点 + 连接', prompt: '把原文拆成 5~9 张原子化知识卡片。每张卡片按「标题 / 一句话主张 / 摘要（3~5 句）/ 原文依据 / 可连接的已有概念（至少 2 个）/ 标签」格式输出；最后画出这些卡片之间的关联关系（用缩进列表或 Mermaid 图）。' },
  { name: '逻辑结构大纲', icon: '🧠', description: '提炼成层级大纲，可直接转结构图', prompt: '请把原文提炼成严格的层级结构大纲（中心主题 → 3~6 个一级分支 → 每个分支 2~4 个子节点），每个节点用不超过 15 字的短语；输出 Markdown 嵌套列表，并补充一段「核心论证链」：前提 → 推理 → 结论。' },
];
async function loadSkills() {
  try { const d = await api('/skills'); state.skills = d.items || []; state.skillsMax = d.max || 8; } catch (e) { state.skills = []; }
  renderSideSkills();
}
function renderSideSkills() {
  const list = $('#skcList'); if (!list) return;
  const items = state.skills || [];
  const max = state.skillsMax || 8;
  const add = $('#skAdd');
  if (add) { add.disabled = items.length >= max; add.title = items.length >= max ? `自由模板已满 ${max} 个` : '新建自由模板'; }
  list.innerHTML = items.length ? items.map(s => `<button class="skc-item" data-id="${s.id}" title="${esc(s.icon + ' ' + s.name)}（点击应用 / 编辑）">${esc(s.icon || '✨')}</button>`).join('') : `<span class="skc-empty">点 ＋ 新建</span>`;
  $$('.skc-item', list).forEach(b => b.onclick = () => { const s = items.find(x => x.id === +b.dataset.id); if (s) openSkillMenu(s); });
}
function openSkillMenu(skill) {
  openDialog(`${skill.icon || '✨'} ${skill.name}`, `
    <div class="sk-menu">
      <div class="sk-menu-desc">${esc(skill.description || '（没有填写说明）')}</div>
      <div class="sk-menu-prompt"><b>方法与约束</b><div class="hint" style="white-space:pre-wrap;max-height:150px;overflow:auto;margin-top:4px">${esc(skill.prompt || '')}</div></div>
    </div>`, [
      { text: '删除模板', cls: 'btn-danger', onClick: (m, close) => {
        openDialog('删除自由模板', `<p>确定删除自由模板「${esc(skill.name)}」？已用该模板生成的内容不受影响。</p>`, [
          { text: '取消' },
          { text: '删除', cls: 'btn-danger', onClick: async (m2, close2) => {
            try { await api('/skills/' + skill.id, { method: 'DELETE' }); close2(); close(); await loadSkills(); toast('已删除'); }
            catch (e) { toast(e.message, 'err'); }
          } },
        ]);
      } },
      { text: '编辑模板', onClick: (m, close) => { close(); openSkillEditor(skill); } },
      { text: '用此模板整理', cls: 'btn-primary', onClick: (m, close) => { close(); openSkillApply(skill); } },
    ]);
}
function openSkillEditor(skill) {
  const isEdit = !!(skill && skill.id);
  const d = openDialog(isEdit ? '编辑自由模板' : '新建自由模板', `
    <div class="sk-form">
      <div class="sk-form-row">
        <label class="field small" style="flex:0 0 76px"><span>图标</span><input id="skIcon" value="${esc((skill && skill.icon) || '✨')}" maxlength="4"></label>
        <label class="field" style="flex:1"><span>模板名称（技能名）</span><input id="skName" value="${esc((skill && skill.name) || '')}" placeholder="如：我的读书整理法"></label>
      </div>
      <label class="field"><span>一句话说明</span><input id="skDesc" value="${esc((skill && skill.description) || '')}" placeholder="这套技能解决什么、怎么整理"></label>
      <label class="field"><span>方法与约束（核心：步骤、规则、输出格式、禁止事项）</span>
        <textarea id="skPrompt" rows="9" placeholder="例：1) 先提炼一句话主张；2) 按「问题 → 方法 → 案例 → 行动」四段整理；3) 每个要点必须引用原文依据……">${esc((skill && skill.prompt) || '')}</textarea></label>
      <div class="sk-presets" id="skPresets">
        <span class="hint">快速套用示例：</span>
        ${SKILL_PRESETS.map((p, i) => `<button class="chip sk-preset" data-i="${i}" type="button">${p.icon} ${esc(p.name)}</button>`).join('')}
      </div>
      <div class="hint">自由模板最多 ${state.skillsMax || 8} 个。整理时会把全文交给 AI，严格按这套方法与约束输出成品，可保存到「整理数据库」。</div>
    </div>`, [
      { text: '取消' },
      { text: isEdit ? '保存修改' : '创建模板', cls: 'btn-primary', onClick: async (m, close) => {
        const body = {
          id: skill && skill.id,
          icon: $('#skIcon', m).value.trim() || '✨',
          name: $('#skName', m).value.trim(),
          description: $('#skDesc', m).value.trim(),
          prompt: $('#skPrompt', m).value.trim(),
        };
        if (!body.name) return toast('先填模板名称', 'warn');
        if (!body.prompt || body.prompt.length < 10) return toast('方法与约束至少写 10 个字', 'warn');
        try { await api('/skills', { method: 'POST', body }); toast(isEdit ? '已保存修改' : '已创建自由模板'); close(); await loadSkills(); }
        catch (e) { toast(e.message, 'err'); }
      } },
    ]);
  d.body.querySelectorAll('.sk-preset').forEach(b => b.onclick = () => {
    const p = SKILL_PRESETS[+b.dataset.i];
    $('#skIcon', d.body).value = p.icon; $('#skName', d.body).value = p.name;
    $('#skDesc', d.body).value = p.description; $('#skPrompt', d.body).value = p.prompt;
  });
}
async function openSkillApply(skill) {
  let entries = [];
  try { const d = await api('/entries?limit=800&brief=1'); entries = d.entries || []; } catch (e) { return toast(e.message, 'err'); }
  const dlg = openDialog('应用自由模板：' + skill.name, `
    <div class="sk-apply">
      <div class="hint" style="margin-bottom:8px">选择要按「${esc(skill.name)}」整理的文档（可多选，最多 12 篇）；AI 会读取全文，严格按技能的方法与约束输出成品。</div>
      <input id="skApplySearch" class="sk-input" placeholder="搜索标题…">
      <div class="sk-pick" id="skPick"></div>
      <label class="check" style="margin-top:8px"><input type="checkbox" id="skApplySave" checked> 保存到「整理数据库」（同时归档到 文件库/09_自由模板）</label>
    </div>`, [
      { text: '取消' },
      { text: '开始整理', cls: 'btn-primary', onClick: async (m, close) => {
        const ids = Array.from(m.querySelectorAll('.sk-pick input:checked')).map(x => +x.value);
        if (!ids.length) return toast('至少勾选一篇文档', 'warn');
        if (ids.length > 12) return toast('一次最多 12 篇，避免超出上下文', 'warn');
        const save = $('#skApplySave', m).checked;
        const bodyEl = dlg.body;
        const btns = m.querySelectorAll('.modal-foot button');
        btns.forEach(b => b.disabled = true);
        bodyEl.innerHTML = '<div class="empty"><span class="spin"></span> AI 正在按技能整理 ' + ids.length + ' 篇文档，请稍候…</div>';
        const h3 = m.querySelector('.modal-head h3'); if (h3) h3.textContent = '整理结果：' + skill.name;
        try {
          const r = await api('/skills/' + skill.id + '/apply', { method: 'POST', body: { entry_ids: ids, save } });
          bodyEl.innerHTML = `<div class="sk-result">
            <div class="result-head"><b>${esc(r.title)}</b><span class="chip mini">${r.mode === 'ai' ? 'AI' : '离线引擎'}</span>${r.entry_id ? `<span class="chip mini">已存 #${r.entry_id}</span>` : ''}</div>
            <div class="doc sk-doc">${md(r.content)}</div>
            <div class="row-btns" style="margin-top:10px"><button class="btn" id="skResCopy">复制全文</button>${r.entry_id ? '<button class="btn btn-primary" id="skResGo">去整理数据库查看</button>' : ''}</div></div>`;
          const cb = $('#skResCopy', bodyEl); if (cb) cb.onclick = () => copyText(r.content);
          const go = $('#skResGo', bodyEl); if (go) go.onclick = () => { close(); setView('organize'); };
          if (btns[0]) { btns[0].textContent = '关闭'; btns[0].disabled = false; btns[0].onclick = () => close(); }
          if (btns[1]) btns[1].style.display = 'none';
        } catch (e) {
          btns.forEach(b => b.disabled = false);
          bodyEl.innerHTML = `<div class="hint" style="color:var(--danger)">整理失败：${esc(e.message)}</div>`;
        }
      } },
    ]);
  const list = dlg.body.querySelector('#skPick');
  const paint = (kw = '') => {
    const q = kw.trim().toLowerCase();
    const rows = entries.filter(e => !q || (e.title || '').toLowerCase().includes(q)).slice(0, 120);
    list.innerHTML = rows.length ? rows.map(e => `<label class="sk-row"><input type="checkbox" value="${e.id}"><span class="sk-rt">${esc(e.title || '未命名')}</span><span class="hint">${words(e.word_count || 0)}字</span></label>`).join('') : '<div class="hint" style="padding:8px">没有匹配的文档</div>';
  };
  paint('');
  dlg.body.querySelector('#skApplySearch').addEventListener('input', e => paint(e.target.value));
}

/* ================= 产出资产包 v1.10.0 ================= */
async function openAssetPackDialog() {
  let cats = [];
  try { const r = await api('/categories'); cats = r.flat || []; } catch (e) { }
  const catBoxes = cats.map(x =>
    '<label class="ap-cat"><input type="checkbox" value="' + x.id + '"> <span>' + esc(x.name) + '</span><em>' + (x.count || 0) + '</em></label>'
  ).join('') || '<div class="hint">还没有分类</div>';
  const body = `
    <div class="ap-lead">把文本库、整理库、知识架构与图谱打成一个 <b>zip 资产包</b>。解压后可直接用 <b>Obsidian</b> 打开，也能导入 <b>Notion / 飞书 / 腾讯文档 / Google 文档</b>。包内附《00_开始使用.md》写明每个软件怎么用。</div>
    <div class="ap-grid">
      <label class="ap-opt"><input type="checkbox" id="apEntries" checked><div><b>文本库 Markdown</b><span>按分类分目录，带标签 / 来源 / 时间等属性</span></div></label>
      <label class="ap-opt"><input type="checkbox" id="apOrg" checked><div><b>整理数据库</b><span>AI 穿透 / 整理的摘要、论点、问答、正文</span></div></label>
      <label class="ap-opt"><input type="checkbox" id="apMerged" checked><div><b>合并全文</b><span>按分类合并的单文件，便于一次导入在线文档</span></div></label>
      <label class="ap-opt"><input type="checkbox" id="apCsv" checked><div><b>索引 CSV</b><span>Excel / Notion 数据库 / 飞书 / 腾讯文档表格</span></div></label>
      <label class="ap-opt"><input type="checkbox" id="apKn" checked><div><b>知识架构大纲</b><span>主干 / 枝 / 细枝 / 叶 / 花 / 果 层级 + 关联</span></div></label>
      <label class="ap-opt"><input type="checkbox" id="apGraph" checked><div><b>知识图谱</b><span>HTML 交互图谱 + Obsidian canvas + JSON</span></div></label>
      <label class="ap-opt"><input type="checkbox" id="apDocx" checked><div><b>Word 合集 .docx</b><span>适合 Google 文档 / 飞书 / 腾讯文档直接导入</span></div></label>
    </div>
    <div class="ap-row">
      <label class="field" style="margin:0"><span>导出范围</span><select id="apScope"><option value="all">全部文本</option><option value="uncategorized">仅未分类文本</option><option value="category">按分类选择…</option></select></label>
      <div class="hint" style="align-self:flex-end;flex:1">输出位置：程序同级「助跑AI_产出\\资产包」；包内不含 API 密钥与配置</div>
    </div>
    <div class="ap-cats" id="apCats" hidden>${catBoxes}</div>
    <div class="ap-result" id="apResult"></div>`;
  const d = openDialog('产出资产包', body, [
    { text: '关闭' },
    {
      text: '生成资产包', cls: 'btn-primary', onClick: async (mask, close) => {
        const sc = mask.querySelector('#apScope').value;
        const catIds = [...mask.querySelectorAll('#apCats input:checked')].map(x => +x.value);
        if (sc === 'category' && !catIds.length) { toast('请勾选至少一个分类', 'err'); return; }
        const opts = {
          scope: sc, category_ids: catIds,
          include_entries: mask.querySelector('#apEntries').checked,
          include_organized: mask.querySelector('#apOrg').checked,
          include_merged: mask.querySelector('#apMerged').checked,
          include_csv: mask.querySelector('#apCsv').checked,
          include_kn: mask.querySelector('#apKn').checked,
          include_graph: mask.querySelector('#apGraph').checked,
          include_docx: mask.querySelector('#apDocx').checked,
        };
        const btn = [...mask.querySelectorAll('.modal-foot button')].find(b => b.textContent.includes('生成资产包'));
        const resEl = mask.querySelector('#apResult');
        if (btn) { btn.disabled = true; btn.textContent = '正在打包…'; }
        resEl.innerHTML = '<div class="ap-loading"><span class="spin"></span> 正在收集文本、整理成果与图谱并压缩，请稍候…</div>';
        try {
          const r = await api('/assetpack', { method: 'POST', body: opts });
          resEl.innerHTML = '<div class="ap-done"><div class="ap-done-h">✓ 资产包已生成</div>'
            + '<div class="ap-file">' + esc(r.path) + '</div>'
            + '<div class="ap-stats">文本 ' + r.stats.entries + ' 篇 · 分类 ' + r.stats.categories + ' 个 · 整理成果 ' + r.stats.organized + ' 份 · 知识节点 ' + r.stats.kn_nodes + ' 个 · 图谱节点 ' + r.stats.graph_nodes + ' 个 · ' + fmtSize(r.size) + '</div>'
            + '<div class="ap-list">' + (r.contents || []).map(x => '<div><b>' + esc(x.group) + '</b> <span>' + esc(x.desc) + (x.count ? '（' + x.count + '）' : '') + '</span></div>').join('') + '</div>'
            + '<div class="ap-acts"><button class="btn btn-sm btn-primary" id="apOpenDir">打开所在文件夹</button><button class="btn btn-sm" id="apCopyPath">复制路径</button></div></div>';
          const ob = resEl.querySelector('#apOpenDir');
          if (ob) ob.onclick = () => api('/open', { method: 'POST', body: { path: r.path } }).catch(e => toast(e.message || '打开失败', 'err'));
          const cb = resEl.querySelector('#apCopyPath');
          if (cb) cb.onclick = () => copyText(r.path);
          toast('资产包已生成：' + r.name);
        } catch (e) {
          resEl.innerHTML = '<div class="ap-err">生成失败：' + esc(e.message || String(e)) + '</div>';
          toast(e.message || '生成失败', 'err');
        } finally {
          if (btn) { btn.disabled = false; btn.textContent = '再次生成'; }
        }
      }
    }
  ]);
  const scopeSel = d.body.querySelector('#apScope');
  const catsEl = d.body.querySelector('#apCats');
  if (scopeSel) scopeSel.onchange = () => { catsEl.hidden = scopeSel.value !== 'category'; };
}

/* ================================================================
   知识树 KnowTree：领域 → 主题 → 知识点 三级穿透浏览
   ================================================================ */
function ktState() {
  if (!state.kt) state.kt = { sel: { type: 'overview' }, tree: null, buildTimer: null };
  return state.kt;
}
function ktStars(n) {
  n = +n || 0; let s = '';
  for (let i = 1; i <= 5; i++) s += `<span class="kt-star ${i <= n ? 'on' : ''}">★</span>`;
  return `<span class="kt-stars" title="重要度 ${n}/5">${s}</span>`;
}
async function renderKnowTree(c) {
  const kt = ktState();
  c.innerHTML = `<div class="kt-wrap">
    <aside class="kt-side">
      <div class="kt-side-head">
        <div><div class="kt-side-title">知识树</div><div class="kt-side-sub" id="ktSideSub">领域 · 主题 · 知识点</div></div>
        <div class="kt-side-acts">
          <button class="btn btn-sm btn-primary" id="ktBuildBtn">批量穿透</button>
          <button class="btn btn-sm" id="ktSynthAllBtn" title="把每个主题下的知识点批量融合成知识脉络">批量脉络</button>
        </div>
      </div>
      <div class="kt-stats" id="ktStats"></div>
      <div class="kt-progress" id="ktProgress" style="display:none"></div>
      <div class="kt-tree" id="ktTree"><div class="empty"><span class="spin"></span> 加载中…</div></div>
    </aside>
    <section class="kt-main" id="ktMain"><div class="empty"><span class="spin"></span> 加载中…</div></section>
  </div>`;
  $('#ktBuildBtn').onclick = () => ktBuildDialog();
  $('#ktSynthAllBtn').onclick = () => ktSynthAllDialog();
  await ktLoad();
  try { const s = await api('/kt/status'); if (s && s.running) ktStartPoll(); } catch (e) {}
  try { const s2 = await api('/kt/synth/status'); if (s2 && s2.running) ktStartSynthPoll(); } catch (e) {}
}
async function ktLoad() {
  const kt = ktState();
  try { kt.tree = await api('/kt/tree'); }
  catch (e) { const t = $('#ktTree'); if (t) t.innerHTML = `<div class="empty">加载失败：${esc(e.message)}</div>`; return; }
  ktRenderSide(); ktRenderMain();
}
function ktRenderSide() {
  const kt = ktState(); const d = kt.tree; if (!d) return;
  const s = d.stats || {};
  const st = $('#ktStats'); if (st) st.innerHTML = `
    <div class="kt-stat"><b>${s.points || 0}</b><span>知识点</span></div>
    <div class="kt-stat"><b>${s.domains || 0}/${s.topics || 0}</b><span>领域 / 主题</span></div>
    <div class="kt-stat"><b>${s.docs_done || 0}/${s.docs_total || 0}</b><span>已穿透文档</span></div>
    <div class="kt-stat"><b>${s.docs_pending || 0}</b><span>待穿透</span></div>`;
  const sub = $('#ktSideSub'); if (sub) sub.textContent = `共 ${s.points || 0} 个知识点 · 来自 ${s.docs_done || 0} 篇`;
  const box = $('#ktTree'); if (!box) return;
  const domains = d.domains || [];
  if (!domains.length) {
    box.innerHTML = `<div class="empty" style="padding:30px 12px"><b>知识树还是空的</b><br>点右上「批量穿透」，AI 会把文档拆成知识点挂到树上。</div>`;
    return;
  }
  box.innerHTML = domains.map(dm => `
    <div class="kt-dom" data-dom="${esc(dm.domain)}">
      <div class="kt-dom-row"><span class="kt-caret">▾</span><span class="kt-dom-name">${esc(dm.domain)}</span><span class="kt-n">${dm.point_count}</span></div>
      <div class="kt-topics">
        ${(dm.topics || []).map(tp => `
          <div class="kt-topic-group">
            <div class="kt-topic" data-dom="${esc(dm.domain)}" data-topic="${esc(tp.topic)}"><span class="kt-topic-name">${esc(tp.topic)}</span><span class="kt-n2">${tp.point_count}</span></div>
            <div class="kt-points">
              ${(tp.points || []).map(p => `<div class="kt-pt" data-pid="${p.id}"><span class="kt-dot i${p.importance}"></span><span class="kt-pt-name">${esc(p.title)}</span></div>`).join('')}
            </div>
          </div>`).join('')}
      </div>
    </div>`).join('');
  box.querySelectorAll('.kt-dom-row').forEach(r => r.onclick = () => {
    const dom = r.closest('.kt-dom'); dom.classList.toggle('collapsed');
    r.querySelector('.kt-caret').textContent = dom.classList.contains('collapsed') ? '▸' : '▾';
  });
  box.querySelectorAll('.kt-topic').forEach(t => t.onclick = e => {
    e.stopPropagation(); ktSelect('topic', { domain: t.dataset.dom, topic: t.dataset.topic });
  });
  box.querySelectorAll('.kt-pt').forEach(p => p.onclick = e => {
    e.stopPropagation(); ktSelect('point', { id: +p.dataset.pid });
  });
  ktMarkSideActive();
}
function ktRenderMain() {
  const kt = ktState(); const sel = kt.sel || { type: 'overview' };
  if (!$('#ktMain')) return;
  if (sel.type === 'domain' && sel.domain) return ktRenderDomain(sel.domain);
  if (sel.type === 'topic' && sel.domain && sel.topic) return ktRenderTopic(sel.domain, sel.topic);
  if (sel.type === 'point' && sel.id) return ktRenderPoint(sel.id);
  return ktRenderOverview();
}
function ktRenderOverview() {
  const kt = ktState(); const d = kt.tree || {}; const s = d.stats || {};
  const m = $('#ktMain'); if (!m) return;
  const domains = d.domains || [];
  const cards = domains.map(dm => `
    <div class="kt-card kt-domcard" data-dom="${esc(dm.domain)}">
      <div class="kt-domcard-h"><span>${esc(dm.domain)}</span><span class="kt-badge">${dm.point_count}</span></div>
      <div class="kt-domcard-sub">${dm.topic_count} 个主题 · ${dm.point_count} 个知识点</div>
      <div class="kt-domcard-topics">${(dm.topics || []).slice(0, 6).map(t => `<span class="kt-chip">${esc(t.topic)}</span>`).join('')}</div>
    </div>`).join('');
  m.innerHTML = `
    <div class="kt-main-head"><div><h2>知识树总览</h2>
      <div class="kt-main-sub">先把知识收进树里：${s.points || 0} 个知识点，分布在 ${s.domains || 0} 个领域、${s.topics || 0} 个主题。点任一领域 → 主题 → 知识点，逐层看到具体内容、知识脉络和文章范围。</div></div></div>
    ${s.docs_pending > 0 ? `<div class="kt-banner"><span>还有 <b>${s.docs_pending}</b> 篇文档尚未穿透整理。</span><button class="btn btn-sm btn-primary" id="ktBuild2">开始批量穿透</button></div>` : ''}
    ${(s.synth_pending > 0) ? `<div class="kt-banner kt-banner-warn"><span>还有 <b>${s.synth_pending}</b> 个主题（≥3 个知识点）还没有「知识脉络」，点进去只能现算。</span><button class="btn btn-sm btn-primary" id="ktSynthAll">批量生成脉络</button></div>` : (s.synth_topics ? `<div class="kt-banner"><span>已有 <b>${s.synth_topics}</b> 个主题预生成知识脉络，点进主题即可看到综合脉络与发散问题。</span></div>` : '')}
    ${(s.unclassified > 0 || s.weak > 0) ? `<div class="kt-banner kt-banner-warn"><span>还有 <b>${(s.unclassified || 0) + (s.weak || 0)}</b> 个知识点未归好类（未分类或兜底分类）。</span><button class="btn btn-sm btn-primary" id="ktReclassify">强制分类</button></div>` : ''}
    <div class="kt-banner" id="ktVec"></div>
    ${domains.length ? `<div class="kt-cards">${cards}</div>` : `<div class="empty" style="padding:50px 20px"><b>还没有知识点</b><br>点左侧「批量穿透」，AI 会把每篇文档拆成知识点并挂到知识树上。</div>`}`;
  m.querySelectorAll('.kt-domcard').forEach(el => el.onclick = () => ktSelect('domain', { domain: el.dataset.dom }));
  const b2 = $('#ktBuild2'); if (b2) b2.onclick = () => ktBuildDialog();
  const sa = $('#ktSynthAll'); if (sa) sa.onclick = () => ktSynthAllDialog();
  const rc2 = $('#ktReclassify');
  if (rc2) rc2.onclick = async () => {
    rc2.disabled = true; rc2.textContent = '分类中…';
    try {
      const r = await api('/kt/reclassify', { method: 'POST', body: { use_ai: true, refresh_weak: true } });
      toast('已强制分类 ' + (r.updated || 0) + ' 个知识点，剩余未分类 ' + (r.left || 0));
      await ktLoad(); ktRenderMain();
    } catch (e) { toast(e.message, 'warn'); rc2.disabled = false; rc2.textContent = '强制分类'; }
  };
  ktLoadVectorInfo();
}
/* 语义检索（向量）建索引进度：让用户知道 AI 什么时候能做语义找法 */
async function ktLoadVectorInfo() {
  const box = $('#ktVec'); if (!box) return;
  let st;
  try { st = await api('/int/qmd/embed'); }
  catch (e) { try { st = { progress: await api('/int/qmd/progress') }; } catch (e2) { box.remove(); return; } }
  const p = st.progress || {};
  if (st.running) setTimeout(() => { if ($('#ktVec')) ktLoadVectorInfo(); }, 8000);
  if (!$('#ktVec')) return;
  if (!p || p.ok === false) { box.remove(); return; }
  const done = (p.percent || 0) >= 100;
  box.className = 'kt-banner' + (done ? '' : ' kt-banner-warn');
  box.innerHTML = done
    ? `<span>全文检索 + 语义检索已就绪：<b>${p.documents}</b> 篇文档、<b>${p.chunks}</b> 个向量块已建索引，AI 可以按意思找内容。</span>`
    : `<span>语义检索建索引中：<b>${p.embedded_docs || 0}</b>/${p.documents} 篇（${p.percent || 0}%）。建完之前 AI 只能按关键词找。</span>
       <button class="btn btn-sm btn-primary" id="ktVecGo">继续建索引</button>`;
  const go = $('#ktVecGo');
  if (!go) return;
  go.onclick = async () => {
    go.disabled = true; go.textContent = '启动中…';
    try {
      await api('/int/qmd/embed', { method: 'POST', body: {} });
      toast('已在后台建索引，进度会自动刷新');
      setTimeout(() => { if ($('#ktVec')) ktLoadVectorInfo(); }, 6000);
    } catch (e) { toast(e.message, 'warn'); }
    go.disabled = false; go.textContent = '继续建索引';
  };
}
async function ktRenderDomain(domain) {
  const m = $('#ktMain'); if (!m) return;
  m.innerHTML = `<div class="empty"><span class="spin"></span> 加载中…</div>`;
  let d; try { d = await api('/kt/domain?domain=' + encodeURIComponent(domain)); }
  catch (e) { m.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  if (!$('#ktMain')) return;
  const topics = d.topics || [];
  const cards = topics.map(t => `
    <div class="kt-card kt-topiccard" data-topic="${esc(t.topic)}">
      <div class="kt-topiccard-h"><span>${esc(t.topic)}</span><span class="kt-badge">${t.point_count}</span></div>
      <div class="kt-topiccard-sub">${t.source_count} 篇来源</div>
      <div class="kt-topiccard-lead">${esc(t.lead_title || '')}</div>
    </div>`).join('') || `<div class="empty">这个领域还没有主题。</div>`;
  m.innerHTML = `
    <div class="kt-crumb"><a data-nav="overview">总览</a><span>/</span><b>${esc(domain)}</b></div>
    <div class="kt-main-head"><div><h2>${esc(domain)}</h2><div class="kt-main-sub">${topics.length} 个主题，共 ${d.point_count || 0} 个知识点 · ${(d.sources || []).length} 篇来源文件。点主题看具体知识，点文件读原文。</div></div></div>
    <div class="kt-cards">${cards}</div>
    <div class="kt-sec"><div class="kt-sec-h">分类下的文件 · ${(d.sources || []).length} 篇</div>
      <div class="kt-files">${(d.sources || []).map(s => `<div class="kt-file" data-eid="${s.entry_id}"><span class="kt-file-title">${esc(s.title)}</span><span class="kt-file-meta">${esc(s.category_name || '')} · ${words(s.word_count)}字</span></div>`).join('') || '<span class="kt-muted">无</span>'}</div></div>`;
  bindKtCrumb();
  m.querySelectorAll('.kt-topiccard').forEach(el => el.onclick = () => ktSelect('topic', { domain, topic: el.dataset.topic }));
  m.querySelectorAll('.kt-file').forEach(el => el.onclick = () => openReader(+el.dataset.eid, 'knowtree'));
}
async function ktRenderTopic(domain, topic) {
  const m = $('#ktMain'); if (!m) return;
  m.innerHTML = `<div class="empty"><span class="spin"></span> 加载中…</div>`;
  let d; try { d = await api('/kt/topic?domain=' + encodeURIComponent(domain) + '&topic=' + encodeURIComponent(topic)); }
  catch (e) { m.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  if (!$('#ktMain')) return;
  const points = d.points || [];
  const pts = points.map(p => `
    <div class="kt-kp" data-pid="${p.id}">
      <div class="kt-kp-h"><span class="kt-kp-title">${esc(p.title)}</span>${ktStars(p.importance)}</div>
      <div class="kt-kp-thesis">${esc(p.thesis)}</div>
      <div class="kt-kp-body">${esc((p.body || '').slice(0, 130))}${(p.body || '').length > 130 ? '…' : ''}</div>
      <div class="kt-kp-tags">${(p.tags || []).map(t => `<span class="kt-tag">${esc(t)}</span>`).join('')}${p.mode === 'offline' ? '<span class="kt-tag warn">离线</span>' : ''}</div>
    </div>`).join('') || '<div class="empty">暂无知识点。</div>';
  const syn = d.synthesis
    ? `<div class="kt-synth"><div class="kt-synth-h">知识脉络 <span class="kt-synth-time">${esc(fmtDate(d.synth_updated_at))}</span></div>
         <div class="kt-synth-body">${inlineMd(d.synthesis)}</div>
         ${(d.synth_questions || []).length ? `<div class="kt-synth-q"><b>可发散的问题</b><ul>${d.synth_questions.map(q => `<li>${esc(q)}</li>`).join('')}</ul></div>` : ''}
       </div>`
    : `<div class="kt-synth kt-synth-empty"><span>把这些知识点融合成一段「知识脉络」，并给出可以继续发散的问题。</span><button class="btn btn-sm" id="ktSynthBtn">生成主题脉络</button></div>`;
  m.innerHTML = `
    <div class="kt-crumb"><a data-nav="overview">总览</a><span>/</span><a data-nav="domain" data-dom="${esc(domain)}">${esc(domain)}</a><span>/</span><b>${esc(topic)}</b></div>
    <div class="kt-main-head"><div><h2>${esc(topic)}</h2><div class="kt-main-sub">${points.length} 个知识点 · ${(d.sources || []).length} 篇来源文章</div></div></div>
    ${syn}
    <div class="kt-kps">${pts}</div>
    <div class="kt-sec"><div class="kt-sec-h">来源文件 · ${(d.sources || []).length} 篇</div>
      <div class="kt-files">${(d.sources || []).map(s => `<div class="kt-file" data-eid="${s.entry_id}"><span class="kt-file-title">${esc(s.title)}</span><span class="kt-file-meta">${esc(s.category_name || '')} · ${words(s.word_count)}字</span></div>`).join('') || '<span class="kt-muted">无</span>'}</div></div>`;
  bindKtCrumb();
  m.querySelectorAll('.kt-kp').forEach(el => el.onclick = () => ktSelect('point', { id: +el.dataset.pid }));
  m.querySelectorAll('.kt-file').forEach(el => el.onclick = () => openReader(+el.dataset.eid, 'knowtree'));
  const sb = $('#ktSynthBtn'); if (sb) sb.onclick = () => ktSynth(domain, topic);
}
async function ktRenderPoint(pid) {
  const m = $('#ktMain'); if (!m) return;
  m.innerHTML = `<div class="empty"><span class="spin"></span> 加载中…</div>`;
  let p; try { p = await api('/kt/points/' + pid); }
  catch (e) { m.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  if (!$('#ktMain')) return;
  if (!p) { m.innerHTML = '<div class="empty">知识点不存在。</div>'; return; }
  const sib = (p.siblings || []).map(x => `<div class="kt-link" data-pid="${x.id}">${esc(x.title)}</div>`).join('') || '<span class="kt-muted">无</span>';
  const rel = (p.related || []).map(x => `<div class="kt-link kt-rel" data-pid="${x.id}"><span class="kt-rel-badge">${esc(x.relation || '相关')}</span><span class="kt-link-dom">${esc(x.domain)}·${esc(x.topic)}</span>${esc(x.title)}${x.cross_doc && x.entry_title ? `<span class="kt-rel-src">· 出自《${esc(x.entry_title)}》</span>` : ''}</div>`).join('') || '<span class="kt-muted">暂无（标签重叠或结论相近的知识点会自动出现）</span>';
  const docK = (p.doc_knowledge || []).map(x => `<div class="kt-link" data-pid="${x.id}"><span class="kt-link-dom">${esc(x.domain)}·${esc(x.topic)}</span>${esc(x.title)}</div>`).join('');
  const srcs = (p.sources || []).map(s => `
    <div class="kt-src">
      <div class="kt-src-h"><span class="kt-src-title">${esc(s.title)}</span><span class="kt-src-meta">${esc(s.category_name || '未分类')} · ${words(s.word_count)}字</span></div>
      ${s.quote ? `<div class="kt-src-quote">“${esc(s.quote)}”</div>` : (s.summary ? `<div class="kt-src-quote">${esc(s.summary)}</div>` : '')}
      <button class="btn btn-sm kt-src-read" data-eid="${s.entry_id}">阅读全文</button>
    </div>`).join('') || '<div class="empty">无来源记录</div>';
  const topicSyn = p.topic_synthesis ? `<div class="kt-sec"><div class="kt-sec-h">所属主题的整体知识脉络 · ${esc(p.topic_point_count || 0)} 个知识点融合<a data-nav="topic" data-dom="${esc(p.domain)}" data-topic="${esc(p.topic)}" class="kt-sec-link">进入「${esc(p.topic)}」</a></div>
    <div class="kt-synth-body">${inlineMd(p.topic_synthesis)}</div>
    ${(p.topic_questions || []).length ? `<div class="kt-synth-q"><b>可发散的问题</b><ul>${p.topic_questions.map(q => `<li>${esc(q)}</li>`).join('')}</ul></div>` : ''}</div>`
    : `<div class="kt-sec"><div class="kt-sec-h">所属主题的整体知识脉络</div><div class="kt-sec-sub">这个主题还没生成脉络。<a data-nav="topic" data-dom="${esc(p.domain)}" data-topic="${esc(p.topic)}" class="kt-sec-link">进入「${esc(p.topic)}」生成</a></div></div>`;
  m.innerHTML = `
    <div class="kt-crumb"><a data-nav="overview">总览</a><span>/</span><a data-nav="domain" data-dom="${esc(p.domain)}">${esc(p.domain)}</a><span>/</span><a data-nav="topic" data-dom="${esc(p.domain)}" data-topic="${esc(p.topic)}">${esc(p.topic)}</a><span>/</span><b>${esc(p.title)}</b></div>
    <div class="kt-point">
      <div class="kt-point-h"><h2>${esc(p.title)}</h2>${ktStars(p.importance)}</div>
      <div class="kt-thesis">${esc(p.thesis)}</div>
      <div class="kt-body">${md(p.body || '')}</div>
      ${p.evidence ? `<div class="kt-evidence"><div class="kt-evidence-h">原文证据</div>“${esc(p.evidence)}”</div>` : ''}
      <div class="kt-kp-tags" style="margin-top:6px">${(p.tags || []).map(t => `<span class="kt-tag">${esc(t)}</span>`).join('')}</div>
      ${(p.questions || []).length ? `<div class="kt-q"><b>可继续深挖</b><ul>${p.questions.map(q => `<li>${esc(q)}</li>`).join('')}</ul></div>` : ''}
    </div>
    ${topicSyn}
    <div class="kt-sec"><div class="kt-sec-h">知识脉络 · 和谁串联</div>
      <div class="kt-sec-sub">同主题的其他知识点（同题异文）</div><div class="kt-links">${sib}</div>
      <div class="kt-sec-sub">跨文件、跨主题/跨领域的知识串联（按标签与结论相似度自动关联）</div><div class="kt-links">${rel}</div>
    </div>
    <div class="kt-sec"><div class="kt-sec-h">本文知识串联</div>
      <div class="kt-sec-sub">同一篇文章里拆出的其他知识点（一份文件可同时含思维模型、商业洞察等多类知识）</div>
      <div class="kt-links">${docK || '<span class="kt-muted">无</span>'}</div>
    </div>
    <div class="kt-sec"><div class="kt-sec-h">文章范围 · ${(p.sources || []).length} 篇来源</div><div class="kt-srcs">${srcs}</div></div>`;
  bindKtCrumb();
  m.querySelectorAll('.kt-link').forEach(el => el.onclick = () => ktSelect('point', { id: +el.dataset.pid }));
  m.querySelectorAll('.kt-src-read').forEach(b => b.onclick = () => openReader(+b.dataset.eid, 'knowtree'));
}
function ktSelect(type, payload) {
  const kt = ktState();
  kt.sel = Object.assign({ type }, payload || {});
  ktMarkSideActive();
  ktRenderMain();
  const m = $('#ktMain'); if (m) m.scrollTop = 0;
}
function ktMarkSideActive() {
  const kt = ktState(); const sel = kt.sel || {};
  $$('#ktTree .kt-dom-row').forEach(r => r.classList.remove('sel'));
  $$('#ktTree .kt-topic').forEach(t => { t.classList.remove('sel'); const g = t.closest('.kt-topic-group'); if (g) g.classList.remove('open'); });
  $$('#ktTree .kt-pt').forEach(p => p.classList.remove('sel'));
  if (sel.type === 'domain') {
    $$('#ktTree .kt-dom').forEach(dm => { if (dm.dataset.dom === sel.domain) { const r = dm.querySelector('.kt-dom-row'); if (r) r.classList.add('sel'); } });
  } else if (sel.type === 'topic') {
    $$('#ktTree .kt-topic').forEach(t => { if (t.dataset.dom === sel.domain && t.dataset.topic === sel.topic) { t.classList.add('sel'); const g = t.closest('.kt-topic-group'); if (g) g.classList.add('open'); } });
  } else if (sel.type === 'point') {
    const el = $$('#ktTree .kt-pt').find(p => +p.dataset.pid === sel.id);
    if (el) { el.classList.add('sel'); const g = el.closest('.kt-topic-group'); if (g) g.classList.add('open'); }
  }
}
function bindKtCrumb() {
  $$('#ktMain .kt-crumb a').forEach(a => a.onclick = () => {
    if (a.dataset.nav === 'overview') ktSelect('overview', {});
    else if (a.dataset.nav === 'domain') ktSelect('domain', { domain: a.dataset.dom });
    else if (a.dataset.nav === 'topic') ktSelect('topic', { domain: a.dataset.dom, topic: a.dataset.topic });
  });
}
async function ktSynth(domain, topic) {
  const btn = $('#ktSynthBtn'); if (btn) { btn.disabled = true; btn.textContent = '生成中…'; }
  try {
    const r = await api('/kt/topic/synth', { method: 'POST', body: { domain, topic } });
    if (r && r.ok) await ktRenderTopic(domain, topic);
    else { toast((r && r.error) || '生成失败', 'err'); if (btn) { btn.disabled = false; btn.textContent = '生成主题脉络'; } }
  } catch (e) { toast(e.message, 'err'); if (btn) { btn.disabled = false; btn.textContent = '生成主题脉络'; } }
}
function ktBuildDialog() {
  const dlg = openDialog('批量穿透文档', `
    <p class="kt-muted" style="margin:0 0 8px;line-height:1.6">AI 会把选中的文档逐篇拆成知识点（主题 / 论点 / 正文 / 原文证据 / 标签），并挂到知识树上。文档越多耗时越久，可分批进行。</p>
    <div class="kt-field"><label>本批处理篇数</label>
      <select id="ktLimitSel"><option value="20">20 篇</option><option value="50">50 篇</option><option value="100">100 篇</option><option value="0">全部剩余</option></select></div>
    <div class="kt-muted" id="ktPendingTip"></div>`,
    [{ text: '开始', cls: 'btn-primary', onClick: async (mask, close) => { const sel = $('#ktLimitSel', mask); const lim = sel ? +sel.value : 20; close(); await ktStartBuild(lim); } },
     { text: '取消', onClick: (m, c) => c() }]);
  api('/kt/overview').then(s => { const t = $('#ktPendingTip', dlg.mask); if (t) t.textContent = `当前还有 ${s.docs_pending} 篇未穿透（共 ${s.docs_total} 篇）。`; }).catch(() => {});
}
async function ktStartBuild(limit) {
  try {
    const r = await api('/kt/build', { method: 'POST', body: { limit: (limit === 0 ? 100000 : limit) } });
    if (!r || !r.ok) { toast((r && r.error) || '无法开始', 'err'); return; }
    toast('已开始批量穿透，共 ' + (r.total || 0) + ' 篇');
    ktStartPoll();
  } catch (e) { toast(e.message, 'err'); }
}
function ktStartPoll() {
  const kt = ktState();
  if (kt.buildTimer) clearInterval(kt.buildTimer);
  const box = $('#ktProgress'); if (box) box.style.display = 'block';
  const tick = async () => {
    if (!$('#ktProgress')) { clearInterval(kt.buildTimer); kt.buildTimer = null; return; }
    let s; try { s = await api('/kt/status'); } catch (e) { return; }
    const pct = s.total ? Math.round(s.done / s.total * 100) : 0;
    const b = $('#ktProgress'); if (!b) { clearInterval(kt.buildTimer); kt.buildTimer = null; return; }
    b.innerHTML = `<div class="kt-prog-l"><span>${s.running ? '穿透中…' : '已完成'}</span><span>${s.done}/${s.total} · 新增 ${s.points || 0} 知识点</span></div>
      <div class="kt-bar"><i style="width:${pct}%"></i></div>
      <div class="kt-prog-cur">${esc(s.current || '')}</div>`;
    if (!s.running) {
      clearInterval(kt.buildTimer); kt.buildTimer = null;
      toast('批量穿透完成');
      await ktLoad();
    }
  };
  tick();
  kt.buildTimer = setInterval(tick, 1800);
}
/* ---- 批量生成主题脉络（第三层：知识脉络） ---- */
function ktSynthAllDialog() {
  const dlg = openDialog('批量生成知识脉络', `
    <p class="kt-muted" style="margin:0 0 8px;line-height:1.6">AI 会把每个主题下（至少 3 个知识点）的知识点融合成一段「知识脉络」+ 4~6 个发散问题，点进主题就能直接看到，不用现算。</p>
    <div class="kt-field"><label>知识点门槛</label>
      <select id="ktSynthMin"><option value="3">≥3 个知识点（推荐）</option><option value="2">≥2 个知识点</option><option value="5">≥5 个知识点</option></select></div>
    <div class="kt-muted" id="ktSynthTip"></div>`,
    [{ text: '开始生成', cls: 'btn-primary', onClick: async (mask, close) => { const s = $('#ktSynthMin', mask); const mp = s ? +s.value : 3; close(); await ktStartSynth(0, mp, false); } },
     { text: '取消', onClick: (m, c) => c() }]);
  api('/kt/synth/pending?min_points=3').then(r => { const t = $('#ktSynthTip', dlg.mask); if (t) t.textContent = `当前还有 ${r.count || 0} 个主题等待生成脉络。`; }).catch(() => {});
}
async function ktStartSynth(limit, minPoints, refresh) {
  try {
    const r = await api('/kt/synth/batch', { method: 'POST', body: { limit: limit || 0, min_points: minPoints || 3, refresh: !!refresh } });
    if (!r || !r.ok) { toast((r && r.error) || '无法开始', 'err'); return; }
    toast('已开始生成 ' + (r.total || 0) + ' 个主题的知识脉络');
    ktStartSynthPoll();
  } catch (e) { toast(e.message, 'err'); }
}
function ktStartSynthPoll() {
  const kt = ktState();
  if (kt.synthTimer) clearInterval(kt.synthTimer);
  const box = $('#ktProgress'); if (box) box.style.display = 'block';
  const tick = async () => {
    if (!$('#ktProgress')) { clearInterval(kt.synthTimer); kt.synthTimer = null; return; }
    let s; try { s = await api('/kt/synth/status'); } catch (e) { return; }
    const pct = s.total ? Math.round(s.done / s.total * 100) : 0;
    const b = $('#ktProgress'); if (!b) { clearInterval(kt.synthTimer); kt.synthTimer = null; return; }
    b.innerHTML = `<div class="kt-prog-l"><span>${s.running ? '生成脉络中…' : '已完成'}</span><span>${s.done}/${s.total} · 成功 ${s.ok_count || 0} 失败 ${s.failed || 0}</span></div>
      <div class="kt-bar"><i style="width:${pct}%"></i></div>
      <div class="kt-prog-cur">${esc(s.current || '')}</div>`;
    if (!s.running) {
      clearInterval(kt.synthTimer); kt.synthTimer = null;
      toast('知识脉络生成完成：成功 ' + (s.ok_count || 0) + ' 个' + ((s.failed ? '，失败 ' + s.failed : '')));
      await ktLoad(); ktRenderMain();
    }
  };
  tick();
  kt.synthTimer = setInterval(tick, 2500);
}

/* 知识轮盘：内嵌 iframe（在本程序内浏览，不再跳转新窗口） */
function renderOrbit(c) {
  c.innerHTML = '<iframe title="知识轮盘" src="/orbit2/index.html" '
    + 'style="width:100%;height:calc(100vh - 140px);border:0;border-radius:14px;'
    + 'background:#f8f6f0;box-shadow:0 8px 30px rgba(0,0,0,.06)"></iframe>';
}
