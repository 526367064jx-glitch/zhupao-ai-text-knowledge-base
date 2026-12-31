/* ============================================================
   dedup.js — v1.30
   1) 同页「查重去重」视图（导航 data-view="dedup"，不跳二级页面）
   2) 导入强制查重审核弹层：文件放进库之前先看重复对比，逐条选择
      「保留并入库 / 不保留（不入库）」，确认后才真正写库。
   依赖 app.js 里的全局：state / api / esc / toast。
   ============================================================ */

const DEDUP_STATE = {
  init: false,
  threshold: 0.85,
  data: null,
  at: 0,
  loading: false,
  busy: false,
  error: '',
  seq: 0,
};

/* ================= 同页查重去重 ================= */

function dedupNormThreshold(v, fallback) {
  let th = parseFloat(v);
  if (!isFinite(th)) th = isFinite(+fallback) ? +fallback : 0.85;
  th = Math.min(0.999, Math.max(0.5, Math.round(th * 1000) / 1000));
  return th;
}

function renderDedupView(c) {
  const S = DEDUP_STATE;
  if (!S.init) {
    S.init = true;
    try {
      const saved = localStorage.getItem('zp_dedup_threshold');
      if (saved != null && isFinite(parseFloat(saved))) S.threshold = dedupNormThreshold(saved, 0.85);
    } catch (e) { }
  }
  c.innerHTML = `<div class="dd-view" id="ddView">
    <section class="dd-hero">
      <div class="dd-hero-main">
        <div class="dd-hero-ico"><svg><use href="#i-box"/></svg></div>
        <div>
          <h2>查重去重</h2>
          <p>就在本页扫描、对比、处理重复知识点——结果显示在当前页面里，不跳转、不打开新页面、不来回切换。</p>
        </div>
      </div>
      <div class="dd-hero-stats">
        <div class="dd-stat"><b id="ddStatScanned">—</b><span>已扫描知识点</span></div>
        <div class="dd-stat hot"><b id="ddStatGroups">—</b><span>重复组</span></div>
        <div class="dd-stat hot"><b id="ddStatRedundant">—</b><span>冗余条数</span></div>
      </div>
    </section>
    <section class="dd-toolbar">
      <label class="dd-th">相似阈值
        <input type="number" id="ddThreshold" min="0.5" max="0.999" step="0.01" value="${S.threshold}">
      </label>
      <button class="btn btn-primary" id="ddScan" type="button"><svg><use href="#i-search"/></svg><span id="ddScanLabel">重新扫描</span></button>
      <button class="btn" id="ddAllMerge" type="button" disabled><svg><use href="#i-flow"/></svg><span>按建议全部合并</span></button>
      <div class="dd-flex"></div>
      <div class="dd-scan-state" id="ddScanState"><span class="dd-dot"></span><span></span></div>
    </section>
    <div class="dd-note"><svg><use href="#i-bolt"/></svg><div>判定规则：<b>同领域 · 同主题</b>下，标题 / 主张归一化后完全相同，或两者相似度 ≥ 阈值（0.85 即 85%）就判为重复。<b>合并到保留项</b>会把重复项的「原文来源」并入保留项后再删除重复项，来源不丢；<b>删除未保留项</b>才会直接删掉。</div></div>
    <div class="dd-list" id="ddList"></div>
  </div>`;

  const scanBtn = c.querySelector('#ddScan');
  if (scanBtn) scanBtn.onclick = () => ddScan(true);
  const allBtn = c.querySelector('#ddAllMerge');
  if (allBtn) allBtn.onclick = () => ddMergeAll();
  const th = c.querySelector('#ddThreshold');
  if (th) th.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); ddScan(true); } };
  const list = c.querySelector('#ddList');
  if (list) {
    list.addEventListener('change', (e) => {
      const t = e.target;
      if (t && t.matches && t.matches('input[name^="dd-keep-"]')) {
        const grp = t.closest('.dd-group');
        if (grp) ddSyncGroup(+grp.dataset.g);
      } else if (t && t.matches && t.matches('.dd-treat input')) {
        t.dataset.touched = '1';
        const grp = t.closest('.dd-group');
        if (grp) ddSyncGroup(+grp.dataset.g);
      }
    });
    list.addEventListener('click', (e) => {
      const t = e.target && e.target.closest ? e.target : null;
      if (!t) return;
      const m = t.closest('[data-dd-merge]');
      if (m) { if (!m.disabled) ddMergeGroup(+m.dataset.ddMerge); return; }
      const d = t.closest('[data-dd-del]');
      if (d) { if (!d.disabled) ddDeleteGroup(+d.dataset.ddDel); }
    });
  }
  ddPaint();
  ddScan(false);
}

function ddFmtTime(ts) {
  if (!ts) return '';
  try {
    return new Date(ts).toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch (e) { return ''; }
}

function ddPaint() {
  const c = document.getElementById('ddView');
  if (!c) return;
  const S = DEDUP_STATE;
  const d = S.data;
  const scanning = S.loading || S.busy;

  const setStat = (id, v) => { const el = c.querySelector('#' + id); if (el) el.textContent = v; };
  setStat('ddStatScanned', d ? (+d.scanned || 0).toLocaleString('zh-CN') : '—');
  setStat('ddStatGroups', d ? (+d.group_count || 0).toLocaleString('zh-CN') : '—');
  setStat('ddStatRedundant', d ? (+d.redundant || 0).toLocaleString('zh-CN') : '—');

  const scanBtn = c.querySelector('#ddScan');
  if (scanBtn) scanBtn.disabled = scanning;
  const label = c.querySelector('#ddScanLabel');
  if (label) label.textContent = S.busy ? '处理中…' : (S.loading ? '扫描中…' : '重新扫描');
  const allBtn = c.querySelector('#ddAllMerge');
  if (allBtn) allBtn.disabled = scanning || !(d && d.groups && d.groups.length);

  const st = c.querySelector('#ddScanState');
  if (st) {
    st.classList.toggle('is-busy', S.loading || S.busy);
    const tx = st.querySelector('span:last-child');
    if (tx) tx.textContent = S.busy ? '正在处理…' : (S.loading ? '正在扫描…' : (S.error ? '扫描失败' : (d ? '上次扫描 ' + ddFmtTime(S.at) : '尚未扫描')));
  }

  const list = c.querySelector('#ddList');
  if (!list) return;
  const groups = (d && d.groups) || [];
  let html = '';
  if (S.error && !d) {
    html = `<div class="dd-empty"><div class="dd-big">⚠</div><b>扫描失败</b><span>${esc(S.error)}</span></div>`;
  } else if (!d) {
    html = `<div class="dd-empty"><div class="dd-big">…</div><b>正在扫描全库知识点</b><span>正在比对相似度，结果会直接显示在本页。</span></div>`;
  } else {
    if (S.error) {
      html += `<div class="dd-note warn"><svg><use href="#i-bolt"/></svg><div>最近一次扫描失败：${esc(S.error)}。下面是上一次的结果，点「重新扫描」重试。</div></div>`;
    }
    if (!groups.length) {
      html += `<div class="dd-empty"><div class="dd-big">✓</div><b>没有发现重复知识点</b><span>阈值 ${esc(d.threshold != null ? d.threshold : S.threshold)} 下，全库 ${+d.scanned || 0} 条知识点很干净。</span></div>`;
    } else {
      html += groups.map((g, gi) => ddGroupHtml(g, gi)).join('');
    }
  }
  list.innerHTML = html;
  if (d && !S.error) groups.forEach((_, gi) => ddSyncGroup(gi));
}

function ddGroupHtml(g, gi) {
  const items = (g.items || []).map(it => {
    const isKeep = it.id === g.keep_id;
    return `<div class="dd-item ${isKeep ? 'is-keep' : ''}" data-id="${it.id}">
      <div class="dd-pick">
        <input type="radio" name="dd-keep-${gi}" value="${it.id}" ${isKeep ? 'checked' : ''} title="保留这一条">
        <span>保留</span>
      </div>
      <div class="dd-ibody">
        <div class="dd-itop"><span class="dd-ititle">${esc(it.title || '（无标题）')}</span><span class="dd-sug">建议保留</span></div>
        <div class="dd-ipath">${esc(it.domain || '')}${it.domain && it.topic ? ' · ' : ''}${esc(it.topic || '')}</div>
        ${it.thesis ? `<div class="dd-ithesis">${esc(it.thesis)}</div>` : ''}
        <div class="dd-imeta">
          <span class="imp">重要度 ${esc(it.importance == null ? '—' : it.importance)}</span>
          <span>知识点 #${it.id}</span>
          ${it.mode ? `<span>${esc(it.mode)}</span>` : ''}
          ${it.entry_id ? `<span>原文 #${it.entry_id}</span>` : ''}
        </div>
        <div class="dd-icontrols">
          <label class="dd-treat"><input type="checkbox" value="${it.id}" ${isKeep ? 'disabled' : 'checked'}><span>${isKeep ? '保留这一条（不会被合并或删除）' : '勾选：作为要合并或删除的重复项'}</span></label>
        </div>
      </div>
    </div>`;
  }).join('');
  return `<section class="dd-group" data-g="${gi}">
    <div class="dd-ghead">
      <span class="dd-tag warn">重复 ${esc(g.count == null ? (g.items || []).length : g.count)} 条</span>
      <span class="dd-gsim">最低相似度 ${esc(g.min_sim == null ? '—' : g.min_sim)}</span>
      <div class="dd-gacts">
        <button class="btn btn-sm" type="button" data-dd-merge="${gi}">合并到保留项</button>
        <button class="btn btn-sm btn-danger dd-btn-x" type="button" data-dd-del="${gi}">删除未保留项</button>
      </div>
    </div>
    ${items}
  </section>`;
}

function ddSelectedDels(grp, keep) {
  return Array.from(grp.querySelectorAll('.dd-treat input:checked:not(:disabled)'))
    .map(x => +x.value).filter(id => id !== keep);
}

function ddGroupState(gi) {
  const grp = document.querySelector(`#ddList .dd-group[data-g="${gi}"]`);
  if (!grp) return { keep: null, dels: [], grp: null };
  const kr = grp.querySelector(`input[name="dd-keep-${gi}"]:checked`);
  const g = DEDUP_STATE.data && DEDUP_STATE.data.groups && DEDUP_STATE.data.groups[gi];
  const keep = kr ? +kr.value : (g ? g.keep_id : null);
  return { keep, dels: ddSelectedDels(grp, keep), grp };
}

function ddSyncGroup(gi) {
  const grp = document.querySelector(`#ddList .dd-group[data-g="${gi}"]`);
  if (!grp) return;
  const kr = grp.querySelector(`input[name="dd-keep-${gi}"]:checked`);
  const g = DEDUP_STATE.data && DEDUP_STATE.data.groups && DEDUP_STATE.data.groups[gi];
  const keep = kr ? +kr.value : (g ? g.keep_id : null);
  grp.querySelectorAll('.dd-item').forEach(row => {
    const id = +row.dataset.id;
    const isKeep = id === keep;
    row.classList.toggle('is-keep', isKeep);
    const cb = row.querySelector('.dd-treat input');
    if (cb) {
      if (isKeep) {
        cb.checked = false; cb.disabled = true; delete cb.dataset.touched;
      } else {
        cb.disabled = false;
        if (!cb.dataset.touched) cb.checked = true;
      }
    }
    const txt = row.querySelector('.dd-treat span');
    if (txt) txt.textContent = isKeep ? '保留这一条（不会被合并或删除）' : '勾选：作为要合并或删除的重复项';
  });
  const dels = ddSelectedDels(grp, keep);
  const disabled = DEDUP_STATE.busy || DEDUP_STATE.loading || !dels.length;
  grp.querySelectorAll('[data-dd-merge],[data-dd-del]').forEach(b => { b.disabled = disabled; });
}

async function ddScan() {
  const S = DEDUP_STATE;
  const inp = document.getElementById('ddThreshold');
  let th = S.threshold;
  if (inp) {
    th = dedupNormThreshold(inp.value, S.threshold);
    inp.value = String(th);
  }
  S.threshold = th;
  try { localStorage.setItem('zp_dedup_threshold', String(th)); } catch (e) { }
  const seq = ++S.seq;
  S.loading = true;
  S.error = '';
  ddPaint();
  try {
    const d = await api('/kt/duplicates?threshold=' + encodeURIComponent(th));
    if (seq !== S.seq) return;
    S.data = d && d.ok !== false ? d : null;
    if (d && d.ok === false) S.error = d.error || '扫描失败';
    S.at = Date.now();
  } catch (e) {
    if (seq !== S.seq) return;
    S.error = (e && e.message) ? e.message : '扫描失败';
  } finally {
    if (seq === S.seq) {
      S.loading = false;
      ddPaint();
    }
  }
}

async function ddAct(url, payload, okMsg) {
  const S = DEDUP_STATE;
  if (S.busy || S.loading) { toast('正在处理，请稍候', 'warn'); return; }
  S.busy = true;
  ddPaint();
  try {
    const r = await api(url, { method: 'POST', body: payload });
    S.busy = false;
    if (r && r.ok === false) {
      toast(r.error || '操作未完成', 'err');
      ddPaint();
      return;
    }
    const cnt = r && r.count != null ? `（${r.count} 条）` : '';
    toast(okMsg + cnt);
    await ddScan();
  } catch (e) {
    S.busy = false;
    ddPaint();
    toast('操作失败：' + ((e && e.message) || e), 'err');
  }
}

async function ddMergeGroup(gi) {
  const S = DEDUP_STATE;
  const g = S.data && S.data.groups && S.data.groups[gi];
  if (!g) return;
  const { keep, dels } = ddGroupState(gi);
  if (!keep || !dels.length) { toast('没有勾选要处理的重复项', 'warn'); return; }
  const keepItem = (g.items || []).find(x => x.id === keep) || {};
  const msg = `把 ${dels.length} 条重复项「合并到保留项」？\n\n保留：《${keepItem.title || ('#' + keep)}》\n这 ${dels.length} 条重复项的原文来源会并入保留项，然后删除这些重复项。`;
  if (!confirm(msg)) return;
  await ddAct('/kt/duplicates/merge', { keep, remove: dels }, `已合并 ${dels.length} 条重复项到保留项`);
}

async function ddDeleteGroup(gi) {
  const { dels } = ddGroupState(gi);
  if (!dels.length) { toast('没有勾选要处理的重复项', 'warn'); return; }
  if (!confirm(`确定删除 ${dels.length} 条未保留的重复知识点？\n\n删除后不可恢复；若只是想去重，优先用「合并到保留项」，来源不会丢。`)) return;
  await ddAct('/kt/duplicates/delete', { ids: dels }, `已删除 ${dels.length} 条未保留的重复知识点`);
}

async function ddMergeAll() {
  const S = DEDUP_STATE;
  const groups = (S.data && S.data.groups) || [];
  if (!groups.length || S.busy || S.loading) return;
  const removeCount = groups.reduce((a, g) => a + Math.max(0, (g.items || []).length - 1), 0);
  if (!confirm(`按建议处理全部 ${groups.length} 组重复？\n\n每组保留建议项，其余 ${removeCount} 条合并进保留项后删除。\n会保留原文来源，但被合并的重复知识点本身会消失。`)) return;
  S.busy = true;
  ddPaint();
  let ok = 0, fail = 0;
  for (const g of groups) {
    const remove = (g.items || []).filter(x => x.id !== g.keep_id).map(x => x.id);
    if (!remove.length) continue;
    try {
      const r = await api('/kt/duplicates/merge', { method: 'POST', body: { keep: g.keep_id, remove } });
      if (r && r.ok === false) fail++;
      else ok += (r && r.count != null) ? r.count : remove.length;
    } catch (e) { fail++; }
  }
  S.busy = false;
  toast(`已合并 ${ok} 条${fail ? `，${fail} 组失败` : ''}`, fail ? 'err' : '');
  await ddScan();
}

/* ================= 导入强制查重审核弹层 ================= */

function importResultCounts(res) {
  res = res || {};
  const created = res.created_count != null ? +res.created_count : ((res.created || []).length || 0);
  const skipped = res.skipped_count != null ? +res.skipped_count : ((res.skipped || []).length || 0);
  const errors = res.error_count != null ? +res.error_count : ((res.errors || []).length || 0);
  const kept = +(res.duplicates_kept || 0);
  const dupSkipped = +(res.duplicates_skipped || 0);
  return { created, skipped, errors, kept, dupSkipped, otherSkipped: Math.max(0, skipped - dupSkipped) };
}

function importResultToast(res) {
  const n = importResultCounts(res);
  let msg = `已入库 / 更新 ${n.created} 篇` + (n.kept ? `（含保留的重复 ${n.kept} 篇）` : '');
  if (n.dupSkipped) msg += ` · 不保留重复 ${n.dupSkipped} 篇（未入库）`;
  if (n.otherSkipped) msg += ` · 其他跳过 ${n.otherSkipped} 篇`;
  if (n.errors) msg += ` · 失败 ${n.errors} 个`;
  return msg;
}

async function apiImportWithReview(url, baseBody, opts = {}) {
  // 第一阶段：后端强制执行查重，只分析不写库
  const first = await api(url, { method: 'POST', body: baseBody });
  if (!first || !first.need_review || !first.review) return first;
  // 有重复：弹出审核层，确认后第二阶段带 confirm + decisions 才真正入库
  return await openImportReviewDialog(first.review, (decisions) =>
    api(url, { method: 'POST', body: Object.assign({}, baseBody, { confirm: true, decisions }) }), opts || {});
}

function openImportReviewDialog(review, confirmFn, opts = {}) {
  return new Promise((resolve) => {
    const dups = Array.isArray(review.duplicates) ? review.duplicates : [];
    const errors = Array.isArray(review.errors) ? review.errors : [];
    const newCount = +review.new_count || 0;
    const preSkipped = +review.pre_skipped_count || 0;
    const decisions = {};
    dups.forEach(d => { decisions[d.path] = 'skip'; });
    let busy = false, settled = false;

    const isExact = (d) => d.match === 'exact';
    const candKind = (c) => (c && c.kind === 'batch') ? '与本批文件重复' : '与库内已有内容重复';
    const candTag = (c) => (c && c.kind === 'batch') ? '本批文件已有' : '库内已有';
    const matchText = (d) => isExact(d) ? '内容完全一致' : '内容高度相似';

    const cards = dups.map((d, i) => {
      const cand = d.candidate || {};
      return `<article class="dup-card" data-card="${i}">
        <div class="dup-card-head">
          <span class="dup-no">重复 ${i + 1}</span>
          <span class="dup-sim ${isExact(d) ? 'exact' : ''}">相似度 ${esc(d.similarity == null ? '—' : d.similarity)}% · ${matchText(d)}</span>
          <span class="dup-candkind">${candKind(cand)}</span>
          <span class="dup-state" data-state="${i}">不保留 · 不入库</span>
        </div>
        <div class="dup-compare">
          <section class="dup-side dup-new">
            <div class="dup-side-h"><span class="dup-side-tag new">本次要放入</span><span class="dup-chars">${esc(d.chars == null ? '—' : d.chars)} 字</span></div>
            <div class="dup-side-title">${esc(d.title || d.name || '（无标题）')}</div>
            <div class="dup-side-path">${esc(d.path || '')}</div>
            <pre class="dup-preview">${esc(((d.preview || '') + '').trim() || '（无预览）')}</pre>
          </section>
          <section class="dup-side dup-cand">
            <div class="dup-side-h"><span class="dup-side-tag cand">${candTag(cand)}</span><span class="dup-chars">${esc(cand.chars == null ? '—' : cand.chars)} 字</span></div>
            <div class="dup-side-title">${esc(cand.title || '（无标题）')}</div>
            <div class="dup-side-path">${esc(cand.path || '')}${cand.entry_id ? ` · 原文 #${esc(cand.entry_id)}` : ''}</div>
            <pre class="dup-preview">${esc(((cand.preview || '') + '').trim() || '（无预览）')}</pre>
          </section>
        </div>
        <div class="dup-decision">
          <span class="dup-dec-label">这条重复怎么办？</span>
          <label class="dup-choice skip"><input type="radio" name="dup-dec-${i}" value="skip" data-dec="${i}" checked><span><b>不保留</b><em>跳过这一篇，不入库；磁盘上的原文件保留</em></span></label>
          <label class="dup-choice keep"><input type="radio" name="dup-dec-${i}" value="keep" data-dec="${i}"><span><b>保留并入库</b><em>作为独立条目照常放进文本库</em></span></label>
        </div>
      </article>`;
    }).join('');

    const summaryHtml = `<div class="dup-summary">
        ${newCount > 0 ? `<span class="dup-chip new">✓ ${newCount} 个新文件 → 直接入库</span>` : `<span class="dup-chip">这次没有无重复的新文件</span>`}
        <span class="dup-chip dup">! ${dups.length} 个重复文件 → 等你选择</span>
        ${preSkipped ? `<span class="dup-chip">${preSkipped} 个未改动 → 跳过</span>` : ''}
        ${errors.length ? `<span class="dup-chip bad">${errors.length} 个读取失败</span>` : ''}
      </div>
      <div class="dup-fixed-note">这是<b>强制查重</b>：① 未重复的新文件会直接进入「未分类（待整理）」；② 重复文件<b>默认不保留（不入库）</b>，点「保留并入库」才会作为独立条目写进数据库；③ 选择只对本次导入生效，<b>磁盘上的原文件永远不会被删除</b>。</div>`;

    const errorsHtml = errors.length ? `<div class="dup-errors"><b>${errors.length} 个文件读取失败（不会入库）：</b>${errors.map(e => `<div class="dup-err-path">${esc(e.path || '')}${e.error ? ' — ' + esc(e.error) : ''}</div>`).join('')}</div>` : '';

    const bulkHtml = dups.length ? `<div class="dup-bulkbar">
        <span class="dup-tip">逐条选择，或：</span>
        <button class="btn btn-sm" type="button" data-dec-all="skip">重复项全部不保留</button>
        <button class="btn btn-sm" type="button" data-dec-all="keep">重复项全部保留并入库</button>
      </div>` : '';

    const mask = document.createElement('div');
    mask.className = 'modal-mask dup-review-mask';
    const subtitle = opts.subtitle ? opts.subtitle : '先看对比，再决定哪些重复内容真正进入数据库。';
    mask.innerHTML = `<div class="modal dup-review-modal" role="dialog" aria-modal="true" aria-labelledby="dupRevTitle" tabindex="-1">
      <div class="modal-head dup-review-head">
        <div>
          <h3 id="dupRevTitle">导入查重 · 发现 ${dups.length} 篇重复</h3>
          <div class="dup-review-sub">${esc(subtitle)}</div>
        </div>
        <button class="icon-btn" type="button" data-act="cancel" title="取消导入"><svg><use href="#i-x"/></svg></button>
      </div>
      <div class="modal-body dup-review-body">${summaryHtml}${errorsHtml}${bulkHtml}${cards}</div>
      <div class="dup-error-box" id="dupSubmitErr" hidden></div>
      <div class="modal-foot dup-review-foot">
        <div class="dup-foot-sum" id="dupFootSum"></div>
        <div class="dup-btns">
          <button class="btn" type="button" data-act="cancel">取消导入</button>
          <button class="btn btn-primary" type="button" data-act="confirm" id="dupConfirm">确认导入</button>
        </div>
      </div>
    </div>`;
    document.body.appendChild(mask);

    const dialog = mask.querySelector('.dup-review-modal');
    const errBox = mask.querySelector('#dupSubmitErr');

    function cleanup() {
      document.removeEventListener('keydown', onKey, true);
      mask.remove();
    }
    function settle(val) {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(val);
    }
    function onKey(e) {
      if (e.key !== 'Escape') return;
      e.preventDefault(); e.stopPropagation();
      if (!busy) settle(null);
    }
    document.addEventListener('keydown', onKey, true);

    function paintReview() {
      let keepN = 0;
      dups.forEach((d, i) => {
        const isKeep = decisions[d.path] === 'keep';
        if (isKeep) keepN++;
        const card = mask.querySelector(`.dup-card[data-card="${i}"]`);
        if (card) {
          card.classList.toggle('is-keep', isKeep);
          const st = card.querySelector('.dup-state');
          if (st) st.textContent = isKeep ? '✓ 保留 · 将入库' : '不保留 · 不入库';
        }
      });
      const skipN = dups.length - keepN;
      const total = newCount + keepN;
      const foot = mask.querySelector('#dupFootSum');
      if (foot) foot.innerHTML = `将入库 <b class="ok">${total}</b> 篇（新文件 ${newCount} + 保留的重复 ${keepN}）　·　不入库 <b class="warn">${skipN}</b> 篇重复`;
      const btn = mask.querySelector('#dupConfirm');
      if (btn) {
        btn.textContent = busy ? '正在入库…' : (total > 0 ? `确认导入 ${total} 篇` : '确认导入（不写入任何文件）');
        btn.disabled = busy;
      }
      mask.querySelectorAll('button').forEach(b => { if (b !== btn) b.disabled = busy; });
      mask.querySelectorAll('input[type="radio"]').forEach(inp => { inp.disabled = busy; });
    }

    mask.addEventListener('change', (e) => {
      const inp = e.target && e.target.closest ? e.target.closest('input[data-dec]') : null;
      if (!inp || busy) return;
      const i = +inp.dataset.dec;
      if (!dups[i]) return;
      decisions[dups[i].path] = inp.value === 'keep' ? 'keep' : 'skip';
      paintReview();
    });
    mask.addEventListener('click', (e) => {
      if (busy) return;
      if (e.target === mask) { settle(null); return; }
      const all = e.target.closest ? e.target.closest('[data-dec-all]') : null;
      if (all) {
        const val = all.dataset.decAll === 'keep' ? 'keep' : 'skip';
        dups.forEach((d, i) => {
          decisions[d.path] = val;
          const r = mask.querySelector(`input[name="dup-dec-${i}"][value="${val}"]`);
          if (r) r.checked = true;
        });
        paintReview();
        return;
      }
      const act = e.target.closest ? e.target.closest('[data-act]') : null;
      if (!act) return;
      if (act.dataset.act === 'cancel') { settle(null); return; }
      if (act.dataset.act === 'confirm') doConfirm();
    });

    async function doConfirm() {
      if (busy || settled) return;
      busy = true;
      if (errBox) { errBox.hidden = true; errBox.textContent = ''; }
      paintReview();
      try {
        const out = await confirmFn(Object.assign({}, decisions));
        busy = false;
        settle(out);
      } catch (e) {
        busy = false;
        if (errBox) {
          errBox.hidden = false;
          errBox.textContent = '入库失败：' + ((e && e.message) || e) + '。你的选择还在，可以重试或取消导入。';
        }
        paintReview();
      }
    }

    paintReview();
    try { if (dialog) dialog.focus({ preventScroll: true }); } catch (e) { }
  });
}
