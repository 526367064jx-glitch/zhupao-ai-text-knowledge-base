(function () {
  // ============================================================
  // 助跑AI 知识轮盘 · 1:1 复刻上的内容适配层
  // 不改原作任何交互/动画逻辑，只做：文案替换 + 轮盘左停时同步 body 类 + 侧栏内知识点详情
  // ============================================================
  function ready(fn) { if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn, { once: true }); else fn(); }

  // ---- 1. 文案替换（原作英文文案 → 本库中文） ----
  try {
    var h1 = document.querySelector('#hudBl h1');
    if (h1) h1.textContent = '助跑AI · 全部知识，映射成一张轮盘。';
    var pp = document.querySelector('#hudBl p');
    if (pp) pp.textContent = '点开任一领域，逐层展开主题与知识面；选中后圆盘居左、知识面板居右，点知识点看具体内容与跨文档脉络。';
    var soc = document.querySelector('#hudBl .socials');
    if (soc) {
      soc.querySelectorAll('a,.s-label').forEach(function (el) { el.style.display = 'none'; });
      var tag = document.createElement('span');
      tag.className = 's-label';
      tag.style.cssText = 'font-size:12px;letter-spacing:.06em;color:#9a9186';
      tag.textContent = '知识来源：助跑AI 文本数据库';
      soc.appendChild(tag);
    }
    var labels = ['领域', '主题', '知识点', '已掌握', '原文篇数'];
    document.querySelectorAll('#hudBr .stat-item .stat-l').forEach(function (el, i) { if (labels[i]) el.textContent = labels[i]; });
    var si = document.getElementById('searchInput');
    if (si) si.setAttribute('placeholder', '搜索知识点 / 主题 / 领域…');
    // 原作右下角除「已掌握」外都是固定数字；第 5 项（原 tuition saved）改为库内已拆解原文篇数
    var savedEl = document.getElementById('stSaved');
    if (savedEl) {
      fetch('/api/kt/tree').then(function (r) { return r.json(); }).then(function (d) {
        var n = d && d.stats && d.stats.docs_done;
        if (n == null) return;
        var v = Number(n).toLocaleString('en-US');
        var pin = function () { if (savedEl.textContent !== v) savedEl.textContent = v; };
        new MutationObserver(pin).observe(savedEl, { childList: true, characterData: true, subtree: true });
        pin();
      }).catch(function () {});
    }
  } catch (e) {}

  // ---- 2. 同步侧栏开关到 body.orbit-open（供 CSS 把 canvas 收窄到左侧；兼容旧内核） ----
  try {
    var _sb = document.getElementById('sidebar');
    if (_sb) {
      var _sync = function () { document.body.classList.toggle('orbit-open', _sb.classList.contains('open')); };
      new MutationObserver(_sync).observe(_sb, { attributes: true, attributeFilter: ['class'] });
      _sync();
    }
  } catch (e) {}

  // ---- 3. 知识点详情：在侧栏内向下钻取（原作 sidebar 位置/宽度/样式） ----
  try {
    var sb = document.getElementById('sidebar');
    var sbScroll = document.getElementById('sbScroll');
    var sbFooter = document.getElementById('sbFooter');
    if (!sb || !sbScroll) return;

    var kt = document.createElement('div');
    kt.className = 'sb-scroll kt-detail';
    kt.id = 'ktScroll';
    kt.style.display = 'none';
    sb.appendChild(kt);

    var currentPid = null;
    function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
    function fmt(n) { try { return Number(n).toLocaleString('en-US'); } catch (e) { return String(n); } }

    function hideDetail() {
      if (!currentPid && kt.style.display === 'none') return;
      currentPid = null;
      kt.style.display = 'none';
      sbScroll.style.display = '';
      if (sbFooter) sbFooter.style.display = '';
    }
    function showDetail() {
      sbScroll.style.display = 'none';
      if (sbFooter) sbFooter.style.display = 'none';
      kt.style.display = 'block';
    }

    function open(pid) {
      currentPid = String(pid);
      showDetail();
      kt.scrollTop = 0;
      kt.innerHTML = '<div class="sb-desc" style="padding:12px 2px;">加载中…</div>';
      fetch('/api/kt/points/' + pid).then(function (r) { return r.json(); }).then(function (p) {
        if (currentPid !== String(pid)) return;
        if (!p || p.error) { kt.innerHTML = '<button class="sb-back" id="ktBack">← 返回主题</button><div class="sb-desc">未找到该知识点</div>'; bindBack(); return; }
        var html = '<button class="sb-back" id="ktBack">← 返回主题</button>';
        html += '<div class="sb-title">' + esc(p.title || ('知识点 #' + pid)) + '</div>';
        html += '<div class="sb-meta"><strong>' + esc(p.domain || '未分类') + '</strong>' + (p.topic ? ' · ' + esc(p.topic) : '') + '</div>';
        html += '<div class="kt-meta-line">重要度 ' + esc(p.importance == null ? '—' : p.importance) + ' · 来源 ' + esc(p.source_count || 0) + ' 篇</div>';
        if (p.thesis) html += '<div class="sb-desc">' + esc(p.thesis) + '</div>';
        if (p.tags && p.tags.length) html += '<div class="kt-tags">' + p.tags.map(function (t) { return '<span class="kt-tag">' + esc(t) + '</span>'; }).join('') + '</div>';
        if (p.body) html += '<div class="sb-sec">知识点</div><div class="kt-text">' + esc(p.body) + '</div>';
        if (p.sources && p.sources.length) {
          html += '<div class="sb-sec">文章范围 / 出处</div>';
          p.sources.forEach(function (s) {
            html += '<div class="res-card kt-src-card"><div class="res-body"><div class="res-head"><div class="res-title wrap">' + esc(s.title || ('文章 #' + s.entry_id)) + '</div>' + (s.category_name ? '<span class="res-badge">' + esc(s.category_name) + '</span>' : '') + '</div>';
            html += '<div class="kt-src-meta">' + (s.word_count ? fmt(s.word_count) + ' 字' : '') + (s.entry_id ? ' · 文章 #' + esc(s.entry_id) : '') + '</div></div></div>';
            if (s.quote) html += '<div class="kt-quote">' + esc(s.quote) + '</div>';
          });
        }
        if (p.topic_synthesis) html += '<div class="sb-sec">主题脉络</div><div class="kt-text">' + esc(p.topic_synthesis) + '</div>';
        // 关联知识：跨文档关联（related）→ 同一篇文章拆出的其它知识点（doc_knowledge）→ 同主题其它知识点（siblings）
        var seenRel = {}; seenRel[String(p.id)] = 1;
        function relCard(r, badge) {
          var dom = r.domain || p.domain || '', top = r.topic || p.topic || '';
          return '<a class="res-card kt-rel" href="#kt-' + esc(r.id) + '" data-pid="' + esc(r.id) + '"><div class="res-body"><div class="res-head"><div class="res-title wrap">' + esc(r.title) + '</div>' + (badge ? '<span class="res-badge">' + esc(badge) + '</span>' : '') + '</div><div class="res-desc">' + esc(dom) + (top ? ' · ' + esc(top) : '') + '</div></div></a>';
        }
        if (p.related && p.related.length) {
          html += '<div class="sb-sec">相关知识 · 跨文档</div>';
          p.related.slice(0, 10).forEach(function (r) { if (seenRel[String(r.id)]) return; seenRel[String(r.id)] = 1; html += relCard(r, r.relation || '关联'); });
        }
        var dkList = (p.doc_knowledge || []).filter(function (r) { return r && r.id != null && !seenRel[String(r.id)]; });
        if (dkList.length) {
          html += '<div class="sb-sec">同一篇文章里的其它知识点</div>';
          dkList.slice(0, 10).forEach(function (r) { seenRel[String(r.id)] = 1; html += relCard(r, '同源'); });
        }
        var sibList = (p.siblings || []).filter(function (r) { return r && r.id != null && !seenRel[String(r.id)]; });
        if (sibList.length) {
          html += '<div class="sb-sec">同一主题下的其它知识点</div>';
          sibList.slice(0, 8).forEach(function (r) { seenRel[String(r.id)] = 1; html += relCard(r, r.importance >= 5 ? '重点' : '同主题'); });
        }
        if (p.questions && p.questions.length) {
          html += '<div class="sb-sec">可继续追问</div>';
          p.questions.forEach(function (q) { html += '<div class="kt-quote">' + esc(q) + '</div>'; });
        }
        kt.innerHTML = html;
        bindBack();
        kt.querySelectorAll('a[data-pid]').forEach(function (a) { a.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); open(a.getAttribute('data-pid')); }); });
        kt.scrollTop = 0;
      }).catch(function () { if (currentPid === String(pid)) kt.innerHTML = '<button class="sb-back" id="ktBack">← 返回主题</button><div class="sb-desc">加载失败</div>'; bindBack(); });
    }
    function bindBack() {
      var b = document.getElementById('ktBack');
      if (b) b.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); hideDetail(); });
    }

    // 捕获阶段拦截：点知识点卡片 → 在侧栏里下钻（不跳转、不开新窗口）
    document.addEventListener('click', function (e) {
      var a = e.target && e.target.closest ? e.target.closest('a[href^="#kt-"]') : null;
      if (!a) return;
      var pid = (a.getAttribute('href') || '').replace('#kt-', '');
      if (!pid) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      open(pid);
    }, true);

    // 原作自身重绘了侧栏（例如点了别的扇区/主题）→ 自动退出详情视图
    new MutationObserver(function () {
      if (currentPid) hideDetail();
    }).observe(sbScroll, { childList: true });

    // 筛选 pill 的 data-filter 值仍是内核用的 "All"/"Top"，只改显示文字
    function localizePills() {
      sb.querySelectorAll('button.pill[data-filter]').forEach(function (b) {
        var f = b.getAttribute('data-filter');
        var want = f === 'All' ? '全部' : (f === 'Top' ? '精华' : null);
        if (want && b.textContent !== want) b.textContent = want;
      });
    }
    new MutationObserver(localizePills).observe(sbScroll, { childList: true, subtree: true });

    // Esc 在原作里是“返回上一级”；详情打开时先关闭详情
    document.addEventListener('keydown', function (e) {
      if ((e.key === 'Escape' || e.key === 'Esc') && currentPid) {
        e.preventDefault();
        e.stopImmediatePropagation();
        hideDetail();
      }
    }, true);

    // 点击轮盘空白区/其它扇区 → 退出详情
    var st = document.getElementById('stage');
    if (st) st.addEventListener('pointerdown', function () { if (currentPid) hideDetail(); }, true);

    window.__ktOpen = open;
    window.__ktClose = hideDetail;
  } catch (e) {}

  // ---- 4. 内核适配：本库知识点来源标签/图标 + 点画布节点也在侧栏内打开 ----
  ready(function () {
    try {
      var AST = window.AST;
      if (AST && typeof AST.getSourceInfo === 'function' && !AST.__ktPatched) {
        AST.__ktPatched = true;
        var origInfo = AST.getSourceInfo;
        AST.getSourceInfo = function (url) {
          if (typeof url === 'string' && url.indexOf('#kt-') === 0) {
            return { domain: 'zhupao', label: '助跑AI', color: '#a51c30', favicon: '', svgIcon: { bg: 'rgba(165,28,48,.10)', fg: '#a51c30', svg: '<svg viewBox="0 0 12 12" width="11" height="11"><path d="M6 1.2 10.6 4v4L6 10.8 1.4 8V4L6 1.2Z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><circle cx="6" cy="6" r="1.5" fill="currentColor"/></svg>' } };
          }
          return origInfo.apply(this, arguments);
        };
      }
      if (!window.__ktOpenPatched) {
        window.__ktOpenPatched = true;
        var _open = window.open;
        window.open = function (url) {
          if (typeof url === 'string' && url.indexOf('#kt-') === 0) { if (window.__ktOpen) window.__ktOpen(url.slice(4)); return null; }
          return _open.apply(window, arguments);
        };
      }
    } catch (e) {}
  });
})();
