/* ai.js — v1.6：AI 穿透 / 整理数据库 / 结构图导出 / 新会话智能体 / 拖拽上传 / 语音输入
   依赖 app.js 的全局：$、$$、api、esc、md、toast、openDialog、state、setView、renderDetail、loadEntries */
function aiState() {
  if (!state.aiui) state.aiui = { agentHistory: [], attach: [], rec: null, busy: false, organTab: 'all' };
  return state.aiui;
}
function fmtBytes(n) {
  if (n == null) return '';
  if (n < 1024) return n + ' B';
  if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
  return (n / 1048576).toFixed(2) + ' MB';
}
function structHtml(node, depth = 0) {
  if (!node) return '';
  if (typeof node === 'string') return `<li><span class="st-t">${esc(node)}</span></li>`;
  const kids = (node.children || []).map(k => structHtml(k, depth + 1)).join('');
  return `<li><div class="st-row ${depth === 0 ? 'root' : ''}"><span class="st-dot"></span><span class="st-t">${esc(node.title || node.name || '')}</span>${node.note ? `<span class="st-n">${esc(node.note)}</span>` : ''}</div>${kids ? `<ul>${kids}</ul>` : ''}</li>`;
}
function qaHtml(questions, log) {
  let h = '';
  (questions || []).forEach((q, i) => {
    h += `<div class="qa-item"><div class="qa-q"><b>Q${i + 1}.</b> ${esc(q.q || '')}</div>
      ${q.why ? `<div class="qa-why">为什么重要：${esc(q.why)}</div>` : ''}
      <div class="qa-a"><span class="qa-tag">答案</span>${md(q.answer || '（暂无答案）')}</div>
      ${q.action ? `<div class="qa-act">行动：${esc(q.action)}</div>` : ''}</div>`;
  });
  (log || []).forEach((l, i) => {
    h += `<div class="qa-item"><div class="qa-q"><b>追问 ${i + 1}.</b> ${esc(l.q || '')}</div>
      <div class="qa-a"><span class="qa-tag">解答</span>${md(l.a || '')}</div></div>`;
  });
  return h || '<div class="empty">还没有问答</div>';
}
function filesHtml(files) {
  if (!files || !files.length) return '';
  return `<div class="ai-files">` + files.map(f => {
    const url = f.url || (f.output_id ? '/api/outputs/' + f.output_id + '/file' : '');
    const img = /^(png|jpg|jpeg|webp|gif)$/i.test(f.format || '');
    return img && url
      ? `<a class="ai-file ai-img" href="${url}" target="_blank"><img src="${url}?t=${Date.now()}" alt="${esc(f.name || '')}"><span>${esc(f.name || '')}</span></a>`
      : `<a class="ai-file" href="${url || '#'}" target="_blank" download><span class="ai-ftype">${esc((f.format || 'file').toUpperCase())}</span><span>${esc(f.name || '')}</span></a>`;
  }).join('') + `</div>`;
}

/* ---------------- 全局上传 / 拖拽 / 粘贴 ---------------- */
function initAUI() {
  if (document.getElementById('aiFileInput')) return;
  const inp = document.createElement('input');
  inp.type = 'file'; inp.id = 'aiFileInput'; inp.multiple = true; inp.hidden = true;
  inp.accept = '.txt,.md,.markdown,.doc,.docx,.pdf,.xlsx,.xls,.pptx,.ppt,.csv,.json,.html,.htm,.rtf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,.mp3,.wav,.m4a,.ogg';
  document.body.appendChild(inp);
  inp.onchange = () => { const files = Array.from(inp.files || []); inp.value = ''; if (files.length) uploadFiles(files, { agent: state.view === 'agent' }); };
  const ov = document.createElement('div');
  ov.id = 'dropOverlay'; ov.className = 'drop-overlay hidden';
  ov.innerHTML = '<div class="drop-card"><svg><use href="#i-download"/></svg><div>松手即可导入</div><div class="hint">图片 / PDF / Word / Excel / PPT / 文本 → 自动提取文字、OCR、归类</div></div>';
  document.body.appendChild(ov);
  let depth = 0;
  window.addEventListener('dragenter', e => { if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return; depth++; ov.classList.remove('hidden'); });
  window.addEventListener('dragleave', e => { depth = Math.max(0, depth - 1); if (!depth) ov.classList.add('hidden'); });
  window.addEventListener('dragover', e => { if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) e.preventDefault(); });
  window.addEventListener('drop', e => {
    if (!e.dataTransfer) return;
    const files = Array.from(e.dataTransfer.files || []);
    depth = 0; ov.classList.add('hidden');
    if (!files.length) return;
    e.preventDefault();
    if (state.view === 'ocr') return; // 图片转文本页自己处理拖拽
    uploadFiles(files, { agent: state.view === 'agent' });
  });
  window.addEventListener('paste', e => {
    if (state.view !== 'agent') return;
    const items = (e.clipboardData && e.clipboardData.items) || [];
    const files = [];
    for (const it of items) if (it.kind === 'file') { const f = it.getAsFile(); if (f) files.push(f); }
    if (files.length) { e.preventDefault(); uploadFiles(files, { agent: true }); }
  });
}
function b64FromFile(file) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => { const s = String(fr.result || ''); resolve(s.includes(',') ? s.split(',', 2)[1] : s); };
    fr.onerror = () => reject(new Error('读取文件失败'));
    fr.readAsDataURL(file);
  });
}
async function uploadFiles(files, opt = {}) {
  const st = aiState();
  for (const file of files) {
    toast('正在读取并 AI 穿透：' + file.name + '（大文件/图片 OCR 需要几十秒）');
    try {
      const data = await b64FromFile(file);
      const r = await api('/upload', { method: 'POST', body: { name: file.name, data, auto_ai: true } });
      const ai = r.ai || {};
      if (opt.agent) {
        st.attach.push({ kind: 'file', name: file.name, entry_id: r.entry_id, title: r.title, chars: r.chars, kindLabel: r.kind });
        if (state.view === 'agent') render(); else setView('agent');
        toast('已加入会话素材：' + (r.title || file.name));
      } else {
        const ok = !r.ai || !r.ai.error;
        toast(`已入库《${r.title || file.name}》${ok ? ' · 分类：' + (ai.category || '—') + ' · 标签：' + ((ai.tags || []).slice(0, 4).join('、') || '—') : ' · AI 未完成：' + (ai.error || '')}`, ok ? '' : 'warn');
        setView('library');
        state.currentEntryId = r.entry_id;
        if (state.view === 'library') { loadEntries().then(renderDetail); }
      }
    } catch (e) { toast('导入失败：' + file.name + ' — ' + e.message, 'err'); }
  }
}
async function importWeb(url, opt = {}) {
  const st = aiState();
  if (!url) return;
  toast('正在抓取网页正文并 AI 穿透…');
  try {
    const r = await api('/import/web', { method: 'POST', body: { url, auto_ai: true } });
    if (opt.agent) {
      st.attach.push({ kind: 'web', name: url, entry_id: r.entry_id, title: r.title, chars: r.chars, kindLabel: 'web' });
      if (state.view === 'agent') render(); else setView('agent');
      toast('网页已导入并加入会话素材：《' + r.title + '》');
    } else {
      toast(`网页已入库《${r.title}》· ${r.chars} 字 · 分类：${(r.ai || {}).category || '—'}`);
      setView('library'); state.currentEntryId = r.entry_id; loadEntries().then(renderDetail);
    }
  } catch (e) { toast('网页导入失败：' + e.message, 'err'); }
}

/* ---------------- AI 穿透 / 追问 / 结构图 ---------------- */
async function runPenetrate(entryId, deep, silent, onDone) {
  try {
    toast(deep ? 'AI 正在深入拆解并延展分支…' : 'AI 正在穿透阅读：分类 / 打标 / 归档 / 出图 / 提问并解答…');
    const r = await api('/ai/penetrate', { method: 'POST', body: { entry_id: entryId, deep: !!deep } });
    if (r.error) { toast('AI 穿透失败：' + r.error, 'err'); return r; }
    toast(`AI 穿透完成（${r.mode === 'ai' ? 'AI' : '离线'}）：${r.category} · ${(r.tags || []).length} 个标签 · ${(r.questions || []).length} 组问答`);
    if (!silent) showOrganizeResult(r, entryId);
    if (typeof onDone === 'function') onDone(r);
    else if (state.view === 'library' || state.view === 'files') { if (state.currentEntryId === entryId) renderDetail(); }
    return r;
  } catch (e) { toast('AI 穿透失败：' + e.message, 'err'); throw e; }
}
function showOrganizeResult(r, entryId) {
  const d = openDialog('AI 穿透结果 · ' + (r.title || ''), `
    <div class="ai-res-top">
      <span class="mode-pill ${r.mode === 'ai' ? '' : 'offline'}">${r.mode === 'ai' ? 'AI 模型' : '离线引擎'}</span>
      <span class="chip">分类 <b>${esc(r.category || '—')}</b></span>
      <span class="chip">标签 <b>${(r.tags || []).length}</b></span>
      <span class="chip">问答 <b>${(r.questions || []).length}</b></span>
      ${r.kn && r.kn.leaf_id ? `<span class="chip">已挂入知识架构</span>` : ''}
    </div>
    <div class="tagline">${(r.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join(' ')}</div>
    <div class="ai-res-grid">
      <div><div class="sec-h">摘要</div><div class="ai-sum">${esc(r.summary || '—')}</div>
        <div class="sec-h">知识结构</div><div class="st-tree"><ul>${structHtml(r.structure)}</ul></div>
        ${(r.theses || []).length ? `<div class="sec-h">核心论点</div><ul class="ai-theses">${r.theses.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : ''}
      </div>
      <div><div class="sec-h">提问 · 解答</div><div class="qa-list">${qaHtml(r.questions, [])}</div></div>
    </div>
    ${filesHtml(r.files || [])}
    <div class="hint" style="margin-top:10px">结果已同步到「整理数据库」，文件已写入产出目录。</div>`,
    [
      { text: '导出结构图', onClick: (m, close) => { close(); openDiagramDialog(entryId, r.title || '', r.organize_id); } },
      { text: '去整理数据库', cls: 'btn-primary', onClick: (m, close) => { close(); setView('organize'); } },
      { text: '关闭' }
    ]);
  return d;
}
async function findOrganize(entryId) {
  try {
    const res = await api('/organize?limit=300');
    const items = res.items || [];
    const m = items.filter(x => x.entry_id === entryId);
    if (m.length) return m[0];
  } catch (e) { }
  return null;
}
async function runAsk(entryId) {
  let org = await findOrganize(entryId);
  let detail = null;
  if (org) { try { detail = await api('/organize/' + org.id); } catch (e) { detail = null; } }
  const d = openDialog('提问 · 解答', `
    <div id="askWrap">
      <div class="hint" id="askHint">${org ? '基于该文档已有整理结果回答，答案会自动保存进整理数据库。' : '该文档还没有整理结果，发送问题时会先做一次 AI 穿透。'}</div>
      <div class="qa-list" id="askList">${detail ? qaHtml(detail.questions, detail.qa_log) : ''}</div>
      <label class="field" style="margin-top:10px"><span>你的问题（答案由 AI 生成并同步保存）</span>
        <textarea id="askQ" rows="3" placeholder="例：这条规律迁移到我的领域会具体变成哪个动作？"></textarea></label>
      <div class="row-btns"><button class="btn btn-primary" id="askGo">发送并解答</button><span id="askOut" class="hint"></span></div>
    </div>`, [{ text: '关闭' }]);
  const go = async () => {
    const q = $('#askQ', d.mask).value.trim();
    if (!q) return toast('先写问题', 'warn');
    const btn = $('#askGo', d.mask); btn.disabled = true; $('#askOut', d.mask).innerHTML = '<span class="spin"></span> AI 正在思考并解答…';
    try {
      if (!org) {
        const p = await api('/ai/penetrate', { method: 'POST', body: { entry_id: entryId } });
        org = { id: p.organize_id };
        detail = await api('/organize/' + p.organize_id);
        $('#askList', d.mask).innerHTML = qaHtml(detail.questions, detail.qa_log);
      }
      const r = await api('/ai/ask', { method: 'POST', body: { organize_id: org.id, entry_id: entryId, question: q } });
      detail = await api('/organize/' + org.id);
      $('#askList', d.mask).innerHTML = qaHtml(detail.questions, detail.qa_log);
      $('#askQ', d.mask).value = '';
      $('#askOut', d.mask).textContent = '已解答并同步到整理数据库';
      $('#askList', d.mask).scrollTop = $('#askList', d.mask).scrollHeight;
    } catch (e) { $('#askOut', d.mask).textContent = ''; toast('解答失败：' + e.message, 'err'); }
    finally { btn.disabled = false; }
  };
  $('#askGo', d.mask).onclick = go;
  $('#askQ', d.mask).addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) go(); });
}
const DIAGRAM_KINDS = [['mindmap', '思维导图'], ['logic', '逻辑图'], ['structure', '组织结构图'], ['graph', '关系图谱'], ['path', '路径步骤图']];
function openDiagramDialog(entryId, title, organizeId) {
  const d = openDialog('导出结构图 · ' + (title || ''), `
    <div class="hint" style="margin-bottom:10px">把知识具现成图片 / PDF，可直接分享。支持 png、jpg、pdf。</div>
    <div class="field-row">
      <label class="field"><span>表达形式</span><select id="dgKind">${DIAGRAM_KINDS.map(k => `<option value="${k[0]}">${k[1]}</option>`).join('')}</select></label>
      <label class="field small"><span>副标题（可选）</span><input id="dgSub" placeholder="如：教材 · 第3章"></label>
    </div>
    <div class="tagline">
      <label class="check"><input type="checkbox" id="dgPng" checked> PNG</label>
      <label class="check"><input type="checkbox" id="dgJpg"> JPG</label>
      <label class="check"><input type="checkbox" id="dgPdf" checked> PDF</label>
    </div>
    <div class="row-btns"><button class="btn btn-primary" id="dgGo"><svg><use href="#i-image"/></svg>生成结构图</button><span id="dgOut" class="hint"></span></div>
    <div id="dgResult" style="margin-top:12px"></div>`, [{ text: '关闭' }]);
  $('#dgGo', d.mask).onclick = async () => {
    const fmts = [];
    if ($('#dgPng', d.mask).checked) fmts.push('png');
    if ($('#dgJpg', d.mask).checked) fmts.push('jpg');
    if ($('#dgPdf', d.mask).checked) fmts.push('pdf');
    if (!fmts.length) return toast('至少选一种格式', 'warn');
    const btn = $('#dgGo', d.mask); btn.disabled = true; $('#dgOut', d.mask).innerHTML = '<span class="spin"></span> 正在绘制…';
    try {
      const body = { kind: $('#dgKind', d.mask).value, formats: fmts, subtitle: $('#dgSub', d.mask).value.trim() };
      if (organizeId) body.organize_id = organizeId; else if (entryId) body.entry_id = entryId;
      const r = await api('/diagram/export', { method: 'POST', body });
      $('#dgOut', d.mask).textContent = '';
      $('#dgResult', d.mask).innerHTML = `<div class="hint">已生成 ${esc(r.kind_label)}（${r.width}×${r.height}）→ 产出目录「知识图」</div>${filesHtml(r.files)}`;
      toast('已导出：' + r.files.map(f => f.format).join(' / '));
    } catch (e) { $('#dgOut', d.mask).textContent = ''; toast('导出失败：' + e.message, 'err'); }
    finally { btn.disabled = false; }
  };
}
function knDiagramFromNode(n) {
  const d = openDialog('生成结构图 · ' + n.title, `
    <div class="hint" style="margin-bottom:10px">用这个知识节点的内容生成结构图。</div>
    <div class="field-row">
      <label class="field"><span>表达形式</span><select id="dgKind">${DIAGRAM_KINDS.map(k => `<option value="${k[0]}">${k[1]}</option>`).join('')}</select></label>
      <label class="field small"><span>副标题</span><input id="dgSub" value="${esc(n.title)}"></label>
    </div>
    <div class="tagline"><label class="check"><input type="checkbox" id="dgPng" checked> PNG</label><label class="check"><input type="checkbox" id="dgPdf" checked> PDF</label></div>
    <div class="row-btns"><button class="btn btn-primary" id="dgGo">生成结构图</button><span id="dgOut" class="hint"></span></div>
    <div id="dgResult" style="margin-top:12px"></div>`, [{ text: '关闭' }]);
  $('#dgGo', d.mask).onclick = async () => {
    const fmts = ['png']; if ($('#dgPdf', d.mask).checked) fmts.push('pdf');
    $('#dgOut', d.mask).innerHTML = '<span class="spin"></span> 正在绘制…';
    try {
      const r = await api('/diagram/export', { method: 'POST', body: { text: n.body || n.summary || n.title, title: n.title, kind: $('#dgKind', d.mask).value, subtitle: $('#dgSub', d.mask).value.trim(), formats: fmts } });
      $('#dgOut', d.mask).textContent = '';
      $('#dgResult', d.mask).innerHTML = filesHtml(r.files);
    } catch (e) { $('#dgOut', d.mask).textContent = ''; toast('失败：' + e.message, 'err'); }
  };
}

/* ---------------- 整理数据库 ---------------- */
const ORGAN_KIND = { penetrate: 'AI 穿透', deepen: '深入拆解', agent: '智能体会话', organize: '整理' };
async function renderOrganize(c) {
  const st = aiState();
  c.innerHTML = `<div class="org">
    <div class="org-head">
      <div class="org-tabs">
        ${[['all', '全部'], ['penetrate', 'AI 穿透'], ['deepen', '深入拆解'], ['agent', '智能体会话']].map(t =>
          `<button class="vtab ${st.organTab === t[0] ? 'on' : ''}" data-ot="${t[0]}">${t[1]}</button>`).join('')}
      </div>
      <div class="spacer"></div>
      <button class="btn btn-sm btn-primary" id="orgBatch"><svg><use href="#i-sparkle"/></svg>一键穿透未整理文件</button>
      <button class="btn btn-sm" id="orgOut"><svg><use href="#i-folder"/></svg>打开产出目录</button>
      <button class="btn btn-sm" id="orgRefresh">刷新</button>
    </div>
    <div class="hint" id="orgDirHint">产出目录：<span class="mono">读取中…</span></div>
    <div class="org-list" id="orgList"><div class="empty"><span class="spin"></span> 加载中…</div></div>
  </div>`;
  const load = async () => {
    let res;
    try { res = await api('/organize?limit=300' + (st.organTab !== 'all' ? '&kind=' + st.organTab : '')); }
    catch (e) { $('#orgList').innerHTML = `<div class="empty">加载失败：${esc(e.message)}</div>`; return; }
    try { const o = await api('/outputs?limit=1'); $('#orgDirHint').innerHTML = `产出目录：<span class="mono">${esc(o.dir || '')}</span> · 所有结果已存于此`; } catch (e) { }
    const items = res.items || [];
    const box = $('#orgList');
    if (!items.length) { box.innerHTML = `<div class="empty">还没有整理记录。去「文本库」选中一篇文章点「AI 穿透」，或拖拽文件进来自动整理。</div>`; return; }
    box.innerHTML = items.map(it => `<div class="org-card" data-oid="${it.id}">
        <div class="oc-top">
          <span class="oc-kind k-${esc(it.kind)}">${esc(ORGAN_KIND[it.kind] || it.kind || '整理')}</span>
          <div class="oc-title">${esc(it.title || '未命名')}</div>
          <span class="oc-time">${fmtDate(it.created_at)}</span>
        </div>
        <div class="oc-meta">
          ${it.category ? `<span class="kn-mchip accent">${esc(it.category)}</span>` : ''}
          ${(it.tags || []).slice(0, 6).map(t => `<span class="tag">${esc(t)}</span>`).join('')}
          <span class="oc-src">${esc(it.source === 'ai' ? 'AI 模型' : '离线引擎')}</span>
        </div>
        <div class="oc-sum">${esc(it.summary || '')}</div>
        <div class="oc-acts">
          <button class="btn btn-sm btn-primary" data-act="open" data-oid="${it.id}">查看详情</button>
          ${it.entry_id ? `<button class="btn btn-sm" data-act="entry" data-entry="${it.entry_id}">打开原文</button>
          <button class="btn btn-sm" data-act="ask" data-entry="${it.entry_id}">继续提问</button>` : ''}
          <button class="btn btn-sm" data-act="diagram" data-oid="${it.id}" data-title="${esc(it.title || '')}">导出结构图</button>
          <span class="spacer"></span>
          <button class="btn btn-sm btn-danger" data-act="del" data-oid="${it.id}">删除</button>
        </div>
      </div>`).join('');
    $$('#orgList [data-act]').forEach(b => b.onclick = async (ev) => {
      ev.stopPropagation();
      const act = b.dataset.act, oid = +b.dataset.oid;
      if (act === 'open') return viewOrganizeDetail(oid);
      if (act === 'entry') { state.currentEntryId = +b.dataset.entry; setView('library'); return; }
      if (act === 'ask') return runAsk(+b.dataset.entry);
      if (act === 'diagram') {
        const item = items.find(x => x.id === oid) || {};
        return openDiagramDialog(item.entry_id || 0, b.dataset.title, oid);
      }
      if (act === 'del') {
        openDialog('确认删除', `<p>删除整理记录《${esc(itTitle(oid, items))}》？产出文件不会被删除。</p>`, [{ text: '取消' }, { text: '删除', cls: 'btn-danger', onClick: async (m, close) => { await api('/organize/' + oid, { method: 'DELETE' }); close(); toast('已删除'); load(); } }]);
      }
    });
    $$('#orgList .org-card').forEach(card => card.ondblclick = () => viewOrganizeDetail(+card.dataset.oid));
  };
  const itTitle = (oid, items) => (items.find(x => x.id === oid) || {}).title || '';
  $$('.org-tabs .vtab', c).forEach(b => b.onclick = () => { st.organTab = b.dataset.ot; renderOrganize(c); });
  $('#orgRefresh').onclick = load;
  $('#orgOut').onclick = async () => { try { const r = await api('/outputs/open', { method: 'POST', body: {} }); toast('已打开：' + r.path); } catch (e) { toast(e.message, 'err'); } };
  $('#orgBatch').onclick = async () => {
    const btn = $('#orgBatch'); btn.disabled = true; const old = btn.innerHTML;
    btn.innerHTML = '<span class="spin"></span> AI 穿透中（每篇约 20~50 秒）…';
    try {
      let total = 0, errors = 0, remain = null;
      for (let i = 0; i < 50; i++) {
        const r = await api('/ai/penetrate/batch', { method: 'POST', body: { limit: 1, only_missing: true } });
        total += r.processed || 0; errors += (r.errors || []).length; remain = r.remaining;
        btn.innerHTML = `<span class="spin"></span> 已整理 ${total} 篇 · 剩余 ${remain}…`;
        if (!r.processed) break;
      }
      toast(`批量穿透完成：${total} 篇，失败 ${errors} 个，剩余 ${remain == null ? 0 : remain} 篇`);
      await load();
    } catch (e) { toast('批量穿透失败：' + e.message, 'err'); }
    finally { btn.disabled = false; btn.innerHTML = old; }
  };
  await load();
}
async function viewOrganizeDetail(oid) {
  let d;
  try { d = await api('/organize/' + oid); } catch (e) { toast(e.message, 'err'); return; }
  if (!d) { toast('记录不存在', 'warn'); return; }
  const dlg = openDialog('整理详情 · ' + (d.title || ''), `
    <div class="ai-res-top">
      <span class="mode-pill ${d.source === 'ai' ? '' : 'offline'}">${d.source === 'ai' ? 'AI 模型' : '离线引擎'}</span>
      <span class="chip">分类 <b>${esc(d.category || '—')}</b></span>
      <span class="chip">${esc(ORGAN_KIND[d.kind] || d.kind || '')}</span>
      <span class="chip">${esc(fmtDate(d.created_at))}</span>
    </div>
    <div class="tagline">${(d.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join(' ')}</div>
    <div class="tagline">
      <button class="btn btn-sm" id="odAsk">基于本篇提问 / 继续解答</button>
      <button class="btn btn-sm" id="odDiagram">导出结构图 / PDF</button>
      ${d.entry_id ? `<button class="btn btn-sm" id="odEntry">打开原文</button>` : ''}
    </div>
    <div class="ai-res-grid">
      <div>
        <div class="sec-h">摘要</div><div class="ai-sum">${esc(d.summary || '—')}</div>
        <div class="sec-h">知识结构</div><div class="st-tree"><ul>${structHtml(d.structure)}</ul></div>
        ${(d.theses || []).length ? `<div class="sec-h">核心论点</div><ul class="ai-theses">${d.theses.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : ''}
        <div class="sec-h">整理全文</div><div class="doc od-doc">${md(d.content || '')}</div>
      </div>
      <div>
        <div class="sec-h">提问 · 解答（含追问）</div>
        <div class="qa-list" id="odQa">${qaHtml(d.questions, d.qa_log)}</div>
        ${d.entry_id ? `<div class="row-btns" style="margin-top:10px"><input id="odQ" class="od-q" placeholder="继续追问…"><button class="btn btn-sm btn-primary" id="odGo">解答</button></div>` : ''}
      </div>
    </div>
    ${d.outputs && d.outputs.length ? `<div class="sec-h">产出文件（${d.outputs.length}）</div><div class="ai-files">${d.outputs.map(o => `<a class="ai-file" href="${o.file_url}" target="_blank"><span class="ai-ftype">${esc((o.format || '').toUpperCase())}</span><span>${esc(o.title)} · ${esc(o.kind)}</span></a>`).join('')}</div>` : ''}`,
    [{ text: '关闭' }]);
  $('#odAsk', dlg.mask).onclick = () => { dlg.close(); if (d.entry_id) runAsk(d.entry_id); };
  $('#odDiagram', dlg.mask).onclick = () => openDiagramDialog(d.entry_id || 0, d.title || '', d.id);
  const oe = $('#odEntry', dlg.mask); if (oe) oe.onclick = () => { dlg.close(); state.currentEntryId = d.entry_id; setView('library'); };
  const go = async () => {
    const q = $('#odQ', dlg.mask).value.trim(); if (!q) return;
    $('#odGo', dlg.mask).disabled = true; $('#odGo', dlg.mask).innerHTML = '<span class="spin"></span>';
    try {
      await api('/ai/ask', { method: 'POST', body: { organize_id: d.id, entry_id: d.entry_id, question: q } });
      const nd = await api('/organize/' + d.id);
      $('#odQa', dlg.mask).innerHTML = qaHtml(nd.questions, nd.qa_log);
      $('#odQ', dlg.mask).value = ''; toast('已解答并同步保存');
    } catch (e) { toast(e.message, 'err'); }
    finally { $('#odGo', dlg.mask).disabled = false; $('#odGo', dlg.mask).textContent = '解答'; }
  };
  const goBtn = $('#odGo', dlg.mask); if (goBtn) goBtn.onclick = go;
  const qIn = $('#odQ', dlg.mask); if (qIn) qIn.addEventListener('keydown', e => { if (e.key === 'Enter') go(); });
}

/* ---------------- 新会话（智能体） ---------------- */
function agentSave() {
  try { localStorage.setItem('zp_agent_history', JSON.stringify(aiState().agentHistory.slice(-40))); } catch (e) { }
}
function agentLoad() {
  try { const h = JSON.parse(localStorage.getItem('zp_agent_history') || '[]'); if (Array.isArray(h)) aiState().agentHistory = h; } catch (e) { }
}
async function renderAgent(c) {
  const st = aiState();
  if (!st.agentLoaded) { st.agentLoaded = true; agentLoad(); }
  const hist = st.agentHistory;
  c.innerHTML = `<div class="agent-wrap">
    <div class="agent-top">
      <div class="agent-hero">
        <img src="/logo.png" alt="">
        <div><div class="ag-h">新会话</div><div class="hint">说出你想要的知识，我直接调用本地知识库 → 生成答案 + 逻辑图 / 架构图 / 结构图，并保存到整理数据库</div></div>
      </div>
      <div class="agent-tools">
        <label class="small muted">图类型</label>
        <select id="agKind" class="rd-sel"><option value="">自动识别</option>${DIAGRAM_KINDS.map(k => `<option value="${k[0]}">${k[1]}</option>`).join('')}</select>
        <label class="check"><input type="checkbox" id="agPng" checked> PNG</label>
        <label class="check"><input type="checkbox" id="agPdf" checked> PDF</label>
        <button class="btn btn-sm btn-ghost" id="agClear">清空会话</button>
      </div>
    </div>
    <div class="agent-mid" id="agMid">
      ${hist.length ? hist.map((m, i) => agentMsgHtml(m, i)).join('') : `<div class="agent-empty">
        <div class="ag-sug"><b>试试：</b></div>
        <div class="ag-sugs">
          <button class="ag-sug-btn" data-sug="把知识库里费曼学习法的内容做成逻辑图">费曼学习法 → 逻辑图</button>
          <button class="ag-sug-btn" data-sug="用知识架构图梳理我库里关于「认知」的知识">「认知」知识架构图</button>
          <button class="ag-sug-btn" data-sug="把中小学语文课文的阅读理解方法做成思维导图">教材知识 → 思维导图</button>
          <button class="ag-sug-btn" data-sug="总结知识库里的核心方法论，并指出我还缺什么">盘点核心方法论 + 缺口</button>
        </div>
        <div class="hint" style="margin-top:14px">支持：拖拽图片 / PDF / Word / TXT 到窗口 · 粘贴图片 · 语音输入（点麦克风）· 输入网页链接</div>
      </div>`}
    </div>
    <div class="agent-composer">
      <div class="ag-attach" id="agAttach">${agentAttachHtml()}</div>
      <div class="ag-inputrow">
        <button class="icon-btn" id="agUpload" title="上传文件 / 图片"><svg><use href="#i-folder"/></svg></button>
        <button class="icon-btn" id="agWeb" title="导入网页"><svg><use href="#i-globe"/></svg></button>
        <button class="icon-btn ${st.rec ? 'rec' : ''}" id="agMic" title="语音输入"><svg><use href="#i-mic"/></svg></button>
        <textarea id="agText" rows="1" placeholder="告诉 AI 你要什么知识 / 什么图…（Enter 发送，Shift+Enter 换行）"></textarea>
        <button class="btn btn-primary" id="agSend"><svg><use href="#i-chat"/></svg>${st.busy ? '生成中…' : '发送'}</button>
      </div>
    </div>
  </div>`;
  const ta = $('#agText');
  ta.addEventListener('input', () => { ta.style.height = 'auto'; ta.style.height = Math.min(160, ta.scrollHeight) + 'px'; });
  ta.focus();
  const send = async () => {
    if (st.busy) return;
    const msg = ta.value.trim();
    if (!msg && !st.attach.length) return toast('说点什么，或先拖入 / 上传素材', 'warn');
    const entries = st.attach.filter(a => a.entry_id).map(a => a.entry_id);
    const attachNames = st.attach.map(a => a.name);
    const formats = [];
    if ($('#agPng').checked) formats.push('png');
    if ($('#agPdf').checked) formats.push('pdf');
    if (!formats.length) formats.push('png');
    const kind = $('#agKind').value || null;
    st.busy = true;
    hist.push({ role: 'user', content: msg || '（拖入素材）', attach: attachNames });
    st.attach = [];
    agentSave();
    const mid = $('#agMid');
    mid.insertAdjacentHTML('beforeend', agentMsgHtml(hist[hist.length - 1], hist.length - 1));
    const thinking = document.createElement('div');
    thinking.className = 'ag-msg ag-assistant'; thinking.id = 'agThinking';
    thinking.innerHTML = `<div class="ag-bubble"><div class="empty"><span class="spin"></span> 正在检索知识库、推理并绘制结构图…（约 10~40 秒）</div></div>`;
    mid.appendChild(thinking);
    mid.scrollTop = mid.scrollHeight;
    $('#agAttach').innerHTML = ''; ta.value = ''; ta.style.height = 'auto';
    const btn = $('#agSend'); btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 生成中…';
    try {
      const body = { message: msg, history: hist.slice(0, -1).map(m => ({ role: m.role === 'user' ? 'user' : 'assistant', content: m.content || '' })).slice(-6), entry_ids: entries, formats };
      if (kind) body.diagram_kind = kind;
      const r = await api('/agent/chat', { method: 'POST', body });
      if (r.ui_action && r.ui_action.type === 'reader_theme' && r.ui_action.reader) {
        state.reader = Object.assign({}, state.reader, r.ui_action.reader);
        if (state.view === 'reader') renderReader($('#content'));
      }
      const am = { role: 'assistant', content: r.reply || '', files: r.files || [], organize_id: r.organize_id, title: r.title, kind_label: r.kind_label, sources: r.sources || [], mode: r.mode, diagram_kind: r.diagram_kind };
      hist.push(am); agentSave();
      const t = $('#agThinking'); if (t) t.remove();
      mid.insertAdjacentHTML('beforeend', agentMsgHtml(am, hist.length - 1));
      mid.scrollTop = mid.scrollHeight;
    } catch (e) {
      const t = $('#agThinking'); if (t) t.remove();
      toast('生成失败：' + e.message, 'err');
    } finally {
      st.busy = false; btn.disabled = false; btn.innerHTML = '<svg><use href="#i-chat"/></svg>发送';
      const ta2 = $('#agText'); if (ta2) { ta2.focus(); }
    }
  };
  if (!$('#agSend')) return;
  $('#agSend').onclick = send;
  ta.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
  $('#agUpload').onclick = () => { const f = $('#aiFileInput'); if (f) f.click(); };
  $('#agWeb').onclick = () => {
    const d = openDialog('导入网页', `<div class="hint" style="margin-bottom:10px">抓取网页正文 → 整理成文本 → 入库并 AI 穿透 → 加入本次会话素材。</div>
      <label class="field"><span>网页地址</span><input id="webUrl" placeholder="https://..."></label>`, [
      { text: '取消' }, { text: '导入', cls: 'btn-primary', onClick: async (m, close) => { const u = $('#webUrl', m).value.trim(); if (!u) return toast('请填写地址', 'warn'); close(); await importWeb(u, { agent: true }); } }
    ]);
    setTimeout(() => { const i = $('#webUrl', d.mask); if (i) i.focus(); }, 60);
  };
  $('#agMic').onclick = toggleRec;
  $('#agClear').onclick = () => { st.agentHistory = []; st.attach = []; agentSave(); render(); };
  $$('.ag-sug-btn', c).forEach(b => b.onclick = () => { ta.value = b.dataset.sug; ta.focus(); });
  bindAgentMsgs();
  const mid = $('#agMid'); mid.scrollTop = mid.scrollHeight;
}
function agentAttachHtml() {
  const st = aiState();
  if (!st.attach.length) return '';
  return st.attach.map((a, i) => `<span class="ag-chip"><b>${a.kind === 'web' ? '网页' : a.kind === 'voice' ? '语音' : '文件'}</b> ${esc(a.name || a.title || '')} <button data-rm="${i}" title="移除">×</button></span>`).join('');
}
function agentMsgHtml(m, i) {
  if (m.role === 'user') {
    return `<div class="ag-msg ag-user"><div class="ag-bubble">${esc(m.content || '')}${(m.attach && m.attach.length) ? `<div class="ag-ma">${m.attach.map(a => `<span class="tag">${esc(a)}</span>`).join('')}</div>` : ''}</div></div>`;
  }
  return `<div class="ag-msg ag-assistant" data-mi="${i}">
    <div class="ag-bubble">
      <div class="ag-mhead"><span class="mode-pill ${m.mode === 'ai' ? '' : 'offline'}">${m.mode === 'ai' ? 'AI' : '离线'}</span>${m.kind_label ? `<span class="chip">${esc(m.kind_label)}</span>` : ''}${m.title ? `<span class="ag-mt">${esc(m.title)}</span>` : ''}</div>
      <div class="doc">${md(m.content || '')}</div>
      ${(m.sources && m.sources.length) ? `<div class="ag-src">引用：${m.sources.map(s => `<span class="tag">${esc(s.title || ('#' + s.id))}</span>`).join('')}</div>` : ''}
      ${filesHtml(m.files || [])}
      <div class="ag-macts">
        <button class="btn btn-sm btn-ghost" data-acopy="${i}">复制回答</button>
        ${m.content ? `<button class="btn btn-sm btn-ghost" data-apdf="${i}">把回答导出 JPG / PDF</button>` : ''}
        ${m.organize_id ? `<button class="btn btn-sm btn-ghost" data-aorg="${m.organize_id}">查看整理记录</button>` : ''}
      </div>
    </div>
  </div>`;
}
function bindAgentMsgs() {
  const st = aiState();
  $$('#agAttach [data-rm]').forEach(b => b.onclick = () => { st.attach.splice(+b.dataset.rm, 1); $('#agAttach').innerHTML = agentAttachHtml(); bindAgentMsgs(); });
  $$('[data-acopy]').forEach(b => b.onclick = () => { const m = st.agentHistory[+b.dataset.acopy]; if (m) copyText(m.content || ''); });
  $$('[data-aorg]').forEach(b => b.onclick = () => viewOrganizeDetail(+b.dataset.aorg));
  $$('[data-apdf]').forEach(b => b.onclick = () => {
    const m = st.agentHistory[+b.dataset.apdf]; if (!m) return;
    const d = openDialog('导出回答为结构图', `<div class="hint" style="margin-bottom:10px">选择形式与格式：</div>
      <div class="field-row"><label class="field"><span>表达形式</span><select id="dgKind">${DIAGRAM_KINDS.map(k => `<option value="${k[0]}">${k[1]}</option>`).join('')}</select></label></div>
      <div class="tagline"><label class="check"><input type="checkbox" id="dgPng" checked> PNG</label><label class="check"><input type="checkbox" id="dgJpg" checked> JPG</label><label class="check"><input type="checkbox" id="dgPdf" checked> PDF</label></div>
      <div class="row-btns"><button class="btn btn-primary" id="dgGo">生成</button><span id="dgOut" class="hint"></span></div><div id="dgResult"></div>`, [{ text: '关闭' }]);
    $('#dgGo', d.mask).onclick = async () => {
      const fmts = []; ['Png', 'Jpg', 'Pdf'].forEach(x => { if ($('#dg' + x, d.mask).checked) fmts.push(x.toLowerCase()); });
      $('#dgOut', d.mask).innerHTML = '<span class="spin"></span> 正在绘制…';
      try {
        const r = await api('/diagram/export', { method: 'POST', body: { organize_id: m.organize_id || undefined, text: m.content, title: m.title || '回答', kind: $('#dgKind', d.mask).value, formats: fmts } });
        $('#dgOut', d.mask).textContent = '';
        $('#dgResult', d.mask).innerHTML = filesHtml(r.files);
      } catch (e) { $('#dgOut', d.mask).textContent = ''; toast(e.message, 'err'); }
    };
  });
}
async function toggleRec() {
  const st = aiState();
  if (st.rec) {
    try { st.rec.stop(); } catch (e) { }
    return;
  }
  if (!navigator.mediaDevices || !window.MediaRecorder) { toast('当前环境不支持录音', 'warn'); return; }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mr = new MediaRecorder(stream);
    st.rec = mr;
    const chunks = [];
    mr.ondataavailable = e => { if (e.data && e.data.size) chunks.push(e.data); };
    mr.onstop = async () => {
      st.rec = null;
      stream.getTracks().forEach(t => t.stop());
      const btn = $('#agMic'); if (btn) btn.classList.remove('rec');
      const blob = new Blob(chunks, { type: mr.mimeType || 'audio/webm' });
      if (!blob.size) return;
      const data = await b64FromFile(blob);
      toast('正在转写语音（本地 faster-whisper）…');
      try {
        const r = await api('/voice/transcribe', { method: 'POST', body: { name: 'voice.webm', data } });
        const ta = $('#agText');
        if (ta) { ta.value = (ta.value ? ta.value + ' ' : '') + (r.text || ''); ta.focus(); ta.dispatchEvent(new Event('input')); }
        toast('语音已转成文字');
      } catch (e) { toast('语音转写失败：' + e.message, 'err'); }
    };
    mr.start();
    const btn = $('#agMic'); if (btn) btn.classList.add('rec');
    toast('录音中… 再点一次麦克风结束');
  } catch (e) { toast('无法打开麦克风：' + e.message, 'err'); }
}

/* ================= v1.7 AI 全量扫描 · 分类管理 · 拖拽移动 ================= */
function confirmDialog(title, msg, okText) {
  return new Promise(resolve => {
    openDialog(title, `<p style="font-size:13px;line-height:1.75;margin:2px 0">${msg}</p>`, [
      { text: '取消', onClick: (m, close) => { resolve(false); close(); } },
      { text: okText || '确定', cls: 'btn-primary', onClick: (m, close) => { resolve(true); close(); } },
    ]);
  });
}

function openInputDialog(title, label, initial = '', placeholder = '') {
  return new Promise(resolve => {
    const d = openDialog(title, `<label class="field"><span>${esc(label)}</span><input id="inpDlg" value="${esc(initial)}" placeholder="${esc(placeholder)}"></label>`, [
      { text: '取消', onClick: (m, close) => { resolve(null); close(); } },
      { text: '确定', cls: 'btn-primary', onClick: (m, close) => { const v = (m.querySelector('#inpDlg').value || '').trim(); resolve(v); close(); } },
    ]);
    const el = d.mask.querySelector('#inpDlg');
    setTimeout(() => { if (el) { el.focus(); el.select(); } }, 50);
    if (el) el.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); resolve(ev.target.value.trim()); d.close(); } });
  });
}

async function openScanAIDialog() {
  let plan;
  try { plan = await api('/ai/scan-plan'); } catch (e) { toast('读取扫描计划失败：' + e.message, 'err'); return; }
  const body = `
    <div class="scan-hero">
      <div class="scan-orb"><svg><use href="#i-sparkle"/></svg></div>
      <div class="scan-hero-tx">
        <div class="scan-title">AI 全量扫描所有文件</div>
        <div class="scan-sub">逐个读取每个文件的内容 → API 思考识别主题 → 自动归类；没有合适的分类时自动新建分类条目。</div>
      </div>
    </div>
    <div class="scan-stats">
      <div class="scan-stat accent"><b>${plan.total}</b><span>文件总数</span></div>
      <div class="scan-stat"><b>${plan.uncategorized}</b><span>未分类</span></div>
      <div class="scan-stat"><b>${plan.unscanned}</b><span>未整理</span></div>
      <div class="scan-stat"><b>${plan.categories}</b><span>现有分类</span></div>
    </div>
    <div class="scan-opts">
      <div class="scan-opt-label">扫描范围</div>
      <label class="scan-radio"><input type="radio" name="scanScope" value="all" checked><span><b>全部文件</b><i>${plan.total} 篇，全部重新识别内容并归类</i></span></label>
      <label class="scan-radio"><input type="radio" name="scanScope" value="unscanned"><span><b>仅未整理</b><i>${plan.unscanned} 篇还没有被 AI 扫描整理过的文件</i></span></label>
      <label class="scan-radio"><input type="radio" name="scanScope" value="uncategorized"><span><b>仅未分类</b><i>${plan.uncategorized} 篇还没有分类的文件</i></span></label>
    </div>
    <label class="scan-check"><input type="checkbox" id="scanFull"><span><b>同时完整穿透</b><i>额外生成摘要、结构树、问答答案、知识架构与结构图（每篇更慢）</i></span></label>
    <div class="scan-warn ${plan.ai_configured ? '' : 'show'}">${plan.ai_configured ? `当前模型：<b>${esc(plan.model || '已配置')}</b> · 每篇文件约需数秒，请保持窗口打开` : '⚠ 尚未配置 API 模型：扫描会退化为离线关键词分类。请到「设置 → AI」配置 API 后重试，才能 100% 由 AI 识别归类。'}</div>
    <div class="hint" style="margin-top:8px">每一步的识别结果都会写入「整理数据库」；扫描完成后弹出确认报告：扫描了哪些文件、各自归入哪里、新建了哪些分类、各归了多少条。中途可点“停止”查看已完成部分。</div>`;
  const dlg = openDialog('AI 全量扫描 · 内容识别与自动归类', body, [
    { text: '取消' },
    { text: '开始扫描', cls: 'btn-primary', onClick: async (mask, close) => {
      if (mask._scanRunning) return;
      mask._scanRunning = true;
      const scope = (mask.querySelector('input[name=scanScope]:checked') || {}).value || 'all';
      const full = !!(mask.querySelector('#scanFull') || {}).checked;
      if (!plan.ai_configured) {
        const ok = await confirmDialog('未配置 API', '当前还没有配置 API 模型，扫描将使用离线关键词引擎识别内容，结果不如 AI 精准。仍要继续吗？', '用离线引擎继续');
        if (!ok) { mask._scanRunning = false; return; }
      }
      if (!plan.total) { toast('文本库里还没有文件', 'warn'); mask._scanRunning = false; return; }
      const foot = mask.querySelector('.modal-foot'); if (foot) foot.style.display = 'none';
      const bodyEl = mask.querySelector('.modal-body');
      bodyEl.innerHTML = `
        <div class="scan-prog">
          <div class="scan-prog-head">
            <div class="scan-orb small spin"><svg><use href="#i-sparkle"/></svg></div>
            <div><div class="scan-prog-title">正在逐一扫描文件…</div><div class="scan-prog-sub" id="scanNow">准备中</div></div>
            <div class="scan-pct" id="scanPct">0%</div>
          </div>
          <div class="scan-bar"><div class="scan-bar-fill" id="scanBarFill" style="width:0%"></div></div>
          <div class="scan-stats">
            <div class="scan-stat accent"><b id="scanS0">0</b><span>已扫描</span></div>
            <div class="scan-stat"><b id="scanS1">0</b><span>已归类</span></div>
            <div class="scan-stat"><b id="scanS2">0</b><span>新建分类</span></div>
            <div class="scan-stat"><b id="scanS3">${plan.total}</b><span>总文件</span></div>
          </div>
          <div class="scan-feed" id="scanFeed"></div>
          <div class="scan-prog-foot"><span class="hint" id="scanElapsed">已用 0 秒</span><button class="btn btn-sm" id="scanStop">停止并查看结果</button></div>
        </div>`;
      const allItems = [], allFailed = [], newCats = {}, catCount = {};
      const feed = [];
      let total = plan.total, scanned = 0, offset = 0, stopped = false, lastErr = '';
      const t0 = Date.now();
      const stopBtn = mask.querySelector('#scanStop');
      stopBtn.onclick = () => { stopped = true; stopBtn.disabled = true; stopBtn.textContent = '正在停止…'; };
      const chunk = full ? 1 : 4;
      const setT = (id, v) => { const el = mask.querySelector('#' + id); if (el) el.textContent = v; };
      while (true) {
        if (stopped) break;
        setT('scanNow', '正在读取第 ' + Math.min(offset + 1, total) + ' / ' + total + ' 篇文件，请稍候…');
        let r;
        try {
          r = await api('/ai/scan-all', { method: 'POST', body: { scope, offset, limit: chunk, full, use_ai: true } });
        } catch (err) { lastErr = err.message || String(err); break; }
        if (!r) break;
        total = r.total || total;
        offset = (typeof r.offset === 'number' ? r.offset : offset) + (r.processed || 0);
        scanned += (r.processed || 0);
        (r.items || []).forEach(it => {
          allItems.push(it);
          const key = it.category || '未分类';
          catCount[key] = (catCount[key] || 0) + 1;
          feed.unshift({ title: it.title, category: key, mode: it.mode });
        });
        (r.failed || []).forEach(f => { allFailed.push(f); feed.unshift({ title: f.title || ('#' + f.entry_id), category: '识别失败', err: f.error, mode: 'fail' }); });
        (r.new_categories || []).forEach(nc => { newCats[nc.name] = (newCats[nc.name] || 0) + nc.count; });
        const pct = total ? Math.min(100, Math.round(offset / total * 100)) : 100;
        setT('scanPct', pct + '%'); setT('scanS0', scanned); setT('scanS1', allItems.length); setT('scanS2', Object.keys(newCats).length); setT('scanS3', total);
        const fill = mask.querySelector('#scanBarFill'); if (fill) fill.style.width = pct + '%';
        const fd = mask.querySelector('#scanFeed');
        if (fd) fd.innerHTML = feed.slice(0, 7).map(x => `<div class="scan-feed-row ${x.mode === 'fail' ? 'bad' : ''}"><span class="sf-dot"></span><span class="sf-t">${esc((x.title || '').slice(0, 34))}</span><span class="sf-arrow">→</span><span class="sf-c">${esc(x.category)}</span><span class="sf-mode">${x.mode === 'fail' ? '失败' : (x.mode === 'offline' ? '离线' : 'AI')}</span></div>`).join('');
        setT('scanElapsed', '已用 ' + Math.round((Date.now() - t0) / 1000) + ' 秒');
        if (r.done || !r.processed) break;
      }
      try { await loadCategories(); } catch (e) {}
      if ($('#libCats')) { try { renderCats(); loadEntries(); } catch (e) {} }
      const secs = Math.round((Date.now() - t0) / 1000);
      const okN = allItems.length;
      const offlineN = allItems.filter(x => x.mode === 'offline').length;
      const newList = Object.entries(newCats).sort((a, b) => b[1] - a[1]);
      const catList = Object.entries(catCount).sort((a, b) => b[1] - a[1]);
      const sample = {};
      allItems.forEach(it => { const k = it.category || '未分类'; (sample[k] = sample[k] || []).push(it.title); });
      bodyEl.innerHTML = `
        <div class="scan-done ${lastErr || stopped ? 'warn' : ''}">
          <div class="scan-done-ico">${stopped ? '⏸' : '✓'}</div>
          <div>
            <div class="scan-done-title">${stopped ? '已停止 · 以下是已扫描部分的结果' : (lastErr ? '部分完成 · 以下是已扫描部分的结果' : '全部扫描完成')}</div>
            <div class="scan-done-sub">已逐篇读取文本内容、识别主题并完成归类，写入「整理数据库」· 用时 ${secs} 秒${lastErr ? ' · 中断原因：' + esc(lastErr) : ''}</div>
          </div>
        </div>
        <div class="scan-stats six">
          <div class="scan-stat accent"><b>${scanned}</b><span>扫描文件</span></div>
          <div class="scan-stat"><b>${okN}</b><span>归类成功</span></div>
          <div class="scan-stat ${newList.length ? 'good' : ''}"><b>${newList.length}</b><span>新建分类</span></div>
          <div class="scan-stat"><b>${catList.length}</b><span>归属分类</span></div>
          <div class="scan-stat"><b>${offlineN}</b><span>离线归类</span></div>
          <div class="scan-stat ${allFailed.length ? 'bad' : ''}"><b>${allFailed.length}</b><span>失败</span></div>
        </div>
        ${newList.length ? `<div class="scan-sec"><div class="scan-sec-title">新建的分类条目 <em>${newList.length} 个</em></div>
          <div class="scan-newcats">${newList.map(([n, c]) => `<span class="scan-newcat">${esc(n)}<b>${c} 篇</b></span>`).join('')}</div></div>` : ''}
        <div class="scan-sec"><div class="scan-sec-title">归类分布 <em>${catList.length} 个分类</em></div>
          ${catList.length ? `<div class="scan-cats">${catList.map(([n, c]) => `<div class="scan-cat-row"><span class="scr-name">${esc(n)}</span><div class="scr-bar"><i style="width:${Math.max(6, Math.round(c / Math.max(1, okN) * 100))}%"></i></div><span class="scr-num">${c} 条</span></div><div class="scr-samples">${(sample[n] || []).slice(0, 3).map(t => `<span>${esc((t || '').slice(0, 26))}</span>`).join('')}${(sample[n] || []).length > 3 ? `<span class="more">等 ${(sample[n] || []).length} 篇</span>` : ''}</div>`).join('')}</div>` : '<div class="hint">本次没有成功归类的文件。</div>'}
        </div>
        ${allItems.length ? `<details class="scan-detail"><summary>查看逐条结果 · 扫描了什么 → 归类到哪里（${allItems.length} 条）</summary>
          <div class="scan-detail-list">${allItems.map(it => `<div class="scan-detail-row"><span class="sdr-t">${esc(it.title || '')}</span><span class="sdr-arrow">→</span><span class="sdr-c">${esc(it.category || '未分类')}</span>${it.creates && it.creates.length ? `<span class="sdr-new">新建 ${esc(it.creates.join('、'))}</span>` : ''}<span class="sdr-mode">${it.mode === 'offline' ? '离线' : 'AI'}</span></div>`).join('')}</div></details>` : ''}
        ${allFailed.length ? `<div class="scan-sec"><div class="scan-sec-title bad">失败的文件 <em>${allFailed.length} 篇</em></div><div class="scan-failed">${allFailed.map(f => `<div class="scan-fail-row"><span>${esc(f.title || ('#' + f.entry_id))}</span><i>${esc(f.error || '')}</i></div>`).join('')}</div></div>` : ''}
        <div class="scan-actions">
          <button class="btn btn-sm" id="scanGoManage">管理分类</button>
          <button class="btn btn-sm" id="scanGoLib">去文本库查看</button>
          <button class="btn btn-sm btn-primary" id="scanClose">完成</button>
        </div>`;
      const gl = bodyEl.querySelector('#scanGoLib'); if (gl) gl.onclick = () => { close(); setView('library'); };
      const gm = bodyEl.querySelector('#scanGoManage'); if (gm) gm.onclick = () => { openCategoryManager(); };
      const gc = bodyEl.querySelector('#scanClose'); if (gc) gc.onclick = () => close();
    } }
  ]);
  if (state.libCat === 'none') {
    const u = dlg.mask.querySelector('input[name=scanScope][value=uncategorized]');
    if (u) { u.checked = true; const sy = dlg.mask.querySelector('#scanFull'); if (sy) sy.checked = true; }
  }
}

/* ---------- 分类管理：新建 / 改名 / 调整层级 / 删除 ---------- */
function catOrdered(flat) {
  const out = [];
  const walk = (nodes, depth) => nodes.forEach(n => {
    out.push({ c: n, depth });
    walk(flat.filter(x => x.parent_id === n.id), depth + 1);
  });
  walk(flat.filter(c => !c.parent_id), 0);
  return out;
}
function catDescIds(flat, id) {
  const out = new Set([id]);
  let more = true;
  while (more) {
    more = false;
    flat.forEach(x => { if (x.parent_id && out.has(x.parent_id) && !out.has(x.id)) { out.add(x.id); more = true; } });
  }
  return out;
}
function catParentOptions(flat, excludeId, selectedId) {
  const banned = excludeId != null ? catDescIds(flat, excludeId) : new Set();
  const rows = catOrdered(flat).filter(({ c }) => !banned.has(c.id));
  return `<option value="">${excludeId == null ? '顶级分类' : '顶级分类（无上级）'}</option>` + rows.map(({ c, depth }) => `<option value="${c.id}" ${selectedId == c.id ? 'selected' : ''}>${'　'.repeat(depth)}${esc(c.name)}</option>`).join('');
}

async function openCategoryManager() {
  await loadCategories();
  let flat = state.categories.flat.filter(c => c.id !== 'none');
  let d;
  d = openDialog('分类管理 · 新建 / 改名 / 移动 / 删除', `
    <div class="cm-tip"><b>新建、改名、调整上下级或删除分类条目。</b>在文本库列表中把文件拖到左侧分类上即可移动文件；删除分类时，其中的文件会自动移到上一级（删除顶级分类后文件变为未分类）。</div>
    <div class="cm-top">
      <input id="cmNewName" placeholder="新分类名称，如：人工智能 / 大模型" maxlength="24">
      <select id="cmNewParent">${catParentOptions(flat, null, null)}</select>
      <button class="btn btn-sm btn-primary" id="cmAdd">+ 新建分类</button>
    </div>
    <div id="cmList" class="cm-list"></div>`, [
    { text: '完成', cls: 'btn-primary', onClick: (m, close) => { close(); refreshLibraryIfOpen(); } }
  ]);
  const draw = () => {
    const list = d.mask.querySelector('#cmList');
    const rows = catOrdered(flat);
    list.innerHTML = rows.length ? rows.map(({ c, depth }) => `
      <div class="cm-row" data-id="${c.id}">
        <div class="cm-row-main" style="padding-left:${depth * 18}px">
          <span class="dotc" style="background:${c.color || 'var(--accent)'}"></span>
          <input class="cm-name" value="${esc(c.name)}" maxlength="24" title="分类名称">
          <span class="badge">${c.count || 0} 篇</span>
          <button class="btn btn-sm btn-primary cm-save">保存</button>
          <button class="btn btn-sm cm-child" title="在此分类下新建子分类">+ 子分类</button>
          <button class="btn btn-sm cm-del btn-danger" title="删除分类（文件移到上一级）">删除</button>
        </div>
        <div class="cm-row-sub" style="padding-left:${depth * 18 + 22}px">
          <span class="cm-lab">上级分类</span>
          <select class="cm-parent">${catParentOptions(flat, c.id, c.parent_id)}</select>
        </div>
      </div>`).join('') : '<div class="empty">还没有分类，先在上方新建一个。</div>';
    list.querySelectorAll('.cm-row').forEach(row => {
      const id = +row.dataset.id;
      const c = flat.find(x => x.id === id) || {};
      const inp = row.querySelector('.cm-name');
      const par = row.querySelector('.cm-parent');
      const reload = async () => { await loadCategories(); flat = state.categories.flat.filter(x => x.id !== 'none'); draw(); refreshLibraryIfOpen(); };
      row.querySelector('.cm-save').onclick = async () => {
        const nm = (inp.value || '').trim();
        if (!nm) return toast('分类名称不能为空', 'warn');
        const pid = par.value ? +par.value : null;
        const dup = flat.some(x => x.id !== id && x.parent_id === (c.parent_id || null) && x.name === nm);
        try {
          await api('/categories/' + id, { method: 'PUT', body: { name: nm, parent_id: pid } });
          toast('已保存「' + nm + '」'); await reload();
        } catch (e) { toast('保存失败：' + e.message, 'err'); }
      };
      row.querySelector('.cm-child').onclick = async () => {
        const nm = await openInputDialog('新建子分类', '在「' + (c.name || '') + '」下新建子分类', '', '子分类名称');
        if (!nm) return;
        try {
          await api('/categories', { method: 'POST', body: { name: nm.slice(0, 24), parent_id: id } });
          toast('已新建子分类「' + nm + '」'); await reload();
        } catch (e) { toast('新建失败：' + e.message, 'err'); }
      };
      row.querySelector('.cm-del').onclick = async () => {
        const ok = await confirmDialog('删除分类', `确定删除「${esc(c.name || '')}」？其中的 <b>${c.count || 0}</b> 篇文件将移到上一级${c.parent_id ? '' : '（变为未分类）'}。`, '删除');
        if (!ok) return;
        try {
          const r = await api('/categories/' + id, { method: 'DELETE' });
          toast('已删除，移动了 ' + (r.moved_entries || 0) + ' 篇文件'); await reload();
        } catch (e) { toast('删除失败：' + e.message, 'err'); }
      };
      inp.addEventListener('keydown', ev => { if (ev.key === 'Enter') row.querySelector('.cm-save').click(); });
    });
  };
  draw();
  d.mask.querySelector('#cmAdd').onclick = async () => {
    const nm = (d.mask.querySelector('#cmNewName').value || '').trim();
    if (!nm) return toast('请输入分类名称', 'warn');
    const pid = d.mask.querySelector('#cmNewParent').value ? +d.mask.querySelector('#cmNewParent').value : null;
    if (flat.some(x => x.parent_id === pid && x.name === nm.slice(0, 24))) return toast('同一级下已存在同名分类', 'warn');
    try {
      await api('/categories', { method: 'POST', body: { name: nm.slice(0, 24), parent_id: pid } });
      await loadCategories(); flat = state.categories.flat.filter(x => x.id !== 'none');
      d.mask.querySelector('#cmNewName').value = '';
      d.mask.querySelector('#cmNewParent').innerHTML = catParentOptions(flat, null, null);
      toast('已新建分类「' + nm + '」'); draw(); refreshLibraryIfOpen();
    } catch (e) { toast('新建失败：' + e.message, 'err'); }
  };
}

function refreshLibraryIfOpen() {
  loadCategories().then(() => {
    if ($('#libCats')) { renderCats(); loadEntries(); if (state.currentEntryId) renderDetail(); }
  }).catch(() => {});
}

async function moveEntryToCategory(entryId, categoryId) {
  try {
    await api('/entries/' + entryId, { method: 'PUT', body: { category_id: categoryId, note: '移动分类' } });
    const nm = categoryId ? ((state.categories.flat.find(x => x.id === categoryId) || {}).name || '') : '未分类';
    toast('已移动到「' + nm + '」');
    await loadCategories(); renderCats(); await loadEntries();
    if (state.currentEntryId === entryId) renderDetail();
  } catch (e) { toast('移动失败：' + e.message, 'err'); }
}
