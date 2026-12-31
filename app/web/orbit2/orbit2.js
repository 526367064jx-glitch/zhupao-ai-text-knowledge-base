/* 知识轮盘 v2 · 助跑AI 文本知识库
 * 领域总览 → 领域分支 → 分支知识点 → 知识点详情 → 主题脉络 / 原文高亮
 * 兼容旧版入口：window.__ktOpen(id) 仍可直接打开某个知识点。
 */
(function () {
  'use strict';

  // ------------------------------------------------------------ 基础工具
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var TAU = Math.PI * 2;
  var ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return ESC_MAP[c]; }); }
  function fmt(n) { return Number(n || 0).toLocaleString('en-US'); }
  function num(v, d) { var n = Number(v); return isFinite(n) ? n : d; }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function parseJSON(v, fb) {
    if (v == null) return fb;
    if (typeof v === 'object') return v;
    try { var p = JSON.parse(v); return p == null ? fb : p; } catch (e) { return fb; }
  }
  function asList(v) {
    if (Array.isArray(v)) return v;
    if (typeof v === 'string') {
      var p = parseJSON(v, null);
      if (Array.isArray(p)) return p;
      if (p === null && v.trim()) return [v];
      return [];
    }
    if (v && typeof v === 'object') return Object.keys(v).map(function (k) { return v[k]; });
    return [];
  }
  function qs(o) {
    return Object.keys(o).filter(function (k) { return o[k] != null && o[k] !== ''; })
      .map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(o[k]); }).join('&');
  }
  function api(path, opts) {
    opts = opts || {};
    var init = { method: opts.method || 'GET', headers: { 'Accept': 'application/json' } };
    if (opts.body != null) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    return fetch(path, init).then(function (r) {
      return r.text().then(function (t) {
        var j = null; try { j = JSON.parse(t); } catch (e) {}
        if (!r.ok) {
          var msg = (j && (j.error || j.message)) || ('请求失败（HTTP ' + r.status + '）');
          throw new Error(msg);
        }
        if (j && j.error && Object.keys(j).length <= 3) throw new Error(String(j.error));
        return j;
      });
    });
  }
  function normKey(s) { return String(s == null ? '' : s).replace(/\s+/g, ' ').trim(); }
  function hashStr(s) { var h = 0; for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return h; }
  function topicKey(d, t) { return d + '||' + t; }
  function nowText() { var d = new Date(); function p(n) { return (n < 10 ? '0' : '') + n; } return p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()); }

  function hexToRgb(hex) {
    var h = String(hex || '#6b5340').replace('#', '');
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var n = parseInt(h, 16);
    if (!isFinite(n)) return { r: 185, g: 138, b: 60 };
    return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
  }
  function rgba(hex, a) { var c = hexToRgb(hex); return 'rgba(' + c.r + ',' + c.g + ',' + c.b + ',' + a + ')'; }
  function mix(hex, other, f) {
    var a = hexToRgb(hex), b = hexToRgb(other);
    function c(x, y) { return Math.round(x + (y - x) * f); }
    return 'rgb(' + c(a.r, b.r) + ',' + c(a.g, b.g) + ',' + c(a.b, b.b) + ')';
  }
  function tint(hex, f) { return mix(hex, '#ffffff', f); }
  function shade(hex, f) { return mix(hex, '#000000', f); }

  // ------------------------------------------------------------ 颜色主题
  var DOMAIN_COLORS = {
    'AI应用': '#33465c', '内容创作': '#5a4459', '认知方法': '#35544a', '叙事写作': '#8a3a3a',
    '商业思维': '#7a5a2b', '商业增长': '#8a5a1f', '人际影响': '#8a4a3a', '工程实践': '#33543f',
    '习惯与执行': '#4a4566', '人生商业模式': '#6b3a50'
  };
  var FALLBACK_COLORS = ['#33465c', '#5a4459', '#35544a', '#8a3a3a', '#7a5a2b', '#8a5a1f', '#8a4a3a', '#33543f', '#4a4566', '#6b3a50', '#4a4f57', '#6b5340'];
  var BRANCH_COLORS = ['#6b5340', '#8a4a3a', '#7a5a2b', '#8a3a3a', '#6b3a50', '#5a4459', '#4a4566', '#4a4f57', '#33465c', '#35544a', '#33543f', '#5c5348', '#7a4438', '#4a5a63', '#8a6a3a', '#5a4a66'];
  var SWATCHES = ['#6b5340', '#8a4a3a', '#7a5a2b', '#8a3a3a', '#6b3a50', '#5a4459', '#4a4566', '#4a4f57', '#33465c', '#35544a', '#33543f', '#837e75'];

  // ------------------------------------------------------------ 状态
  var S = {
    data: null, dataError: '',
    level: 'overview', domain: null, topic: null, pointId: null,
    railTab: 'topics', selected: {},
    topicCache: {}, detailCache: {},
    rot: 0, zoom: 1, panX: 0, panY: 0,
    auto: true, speed: 35, dir: 1, spd: 0.18, spdTarget: 0.18, navT: 0, navNext: 2600,
    half: false, flow: 0, docCache: {},
    hover: null, hoverKey: '', railHover: null,
    mx: 0, my: 0, needDraw: true,
    drag: null, geom: null, layout: {},
    modalOpen: false, loading: 0, search: { q: '', rows: [], total: 0, busy: false, token: 0 }
  };

  function domainColor(dm, idx) {
    if (!dm) return '#6b5340';
    var i = idx != null ? idx : (S.data ? S.data.domains.indexOf(dm) : 0);
    return DOMAIN_COLORS[dm.domain] || FALLBACK_COLORS[((i < 0 ? 0 : i) % FALLBACK_COLORS.length)];
  }
  function branchColor(dm, b, i) {
    if (b && b.color) return b.color;
    if (b && b.custom) return '#6b5340';
    return BRANCH_COLORS[(i + 3) % BRANCH_COLORS.length];
  }
  function domainByName(name) {
    if (!S.data) return null;
    for (var i = 0; i < S.data.domains.length; i++) if (S.data.domains[i].domain === name) return S.data.domains[i];
    return null;
  }
  function branchOf(dm, topic) {
    if (!dm) return null;
    for (var i = 0; i < dm.branches.length; i++) if (dm.branches[i].topic === topic) return { b: dm.branches[i], i: i };
    return null;
  }
  function domainLink(a, b) {
    var ls = (S.data && S.data.domain_links) || [];
    for (var i = 0; i < ls.length; i++) {
      var l = ls[i];
      if ((l.a === a && l.b === b) || (l.a === b && l.b === a)) return l;
    }
    return null;
  }
  function getTopic(d, t) { var c = S.topicCache[topicKey(d, t)]; return c ? c.data : null; }
  function getDetail(pid) { var c = S.detailCache[pid]; return c ? c.data : null; }
  function dropTopic(d, t) { delete S.topicCache[topicKey(d, t)]; }

  // ------------------------------------------------------------ DOM 引用
  var stage = $('#stage'), cv = $('#wheel'), ctx = cv.getContext('2d');
  var rail = $('#rail'), crumbsEl = $('#crumbs'), statsEl = $('#statsBar');
  var tooltipEl = $('#tooltip'), stageLoading = $('#stageLoading'), stageLoadingText = $('#stageLoadingText');
  var emptyStage = $('#emptyStage'), modalRoot = $('#modalRoot'), toastEl = $('#toast');
  var zoomLabel = $('#zoomLabel'), btnAuto = $('#btnAuto'), autoIcon = $('#autoIcon'), autoLabel = $('#autoLabel');
  var btnDir = $('#btnDir'), speedRange = $('#speedRange');

  var W = 0, H = 0, DPR = 1;

  function resizeCanvas() {
    var r = stage.getBoundingClientRect();
    W = Math.max(1, Math.round(r.width)); H = Math.max(1, Math.round(r.height));
    DPR = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = Math.round(W * DPR); cv.height = Math.round(H * DPR);
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    S.needDraw = true;
  }
  function pushLoading(text) { S.loading++; stageLoadingText.textContent = text || '加载中…'; stageLoading.hidden = false; }
  function popLoading() { S.loading = Math.max(0, S.loading - 1); if (!S.loading) stageLoading.hidden = true; }

  var toastTimer = null;
  function toast(msg, isErr) {
    toastEl.textContent = msg; toastEl.className = 'toast' + (isErr ? ' err' : ''); toastEl.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.hidden = true; }, isErr ? 3200 : 2200);
  }

  // ------------------------------------------------------------ 画布几何
  function computeGeom() {
    if (S.half) {
      // 半圆模式：圆心贴左侧，只画右半圈；右侧留给正文面板
      var rh = Math.min(W * 0.86, H * 0.45) * S.zoom;
      return { cx: W * 0.19 + S.panX, cy: H / 2 - 2 + S.panY, R: Math.max(26, rh), w: W, h: H, half: true };
    }
    var R = Math.min(W, H) / 2 * 0.86 * S.zoom;
    return { cx: W / 2 + S.panX, cy: H / 2 - 2 + S.panY, R: Math.max(30, R), w: W, h: H, half: false };
  }
  function P(t, rf) { var g = S.geom; return { x: g.cx + g.R * rf * Math.sin(t), y: g.cy - g.R * rf * Math.cos(t) }; }
  function angleOf(x, y) { var g = S.geom; var t = Math.atan2(x - g.cx, -(y - g.cy)); return t < 0 ? t + TAU : t; }
  function normAngle(t) { t = t % TAU; return t < 0 ? t + TAU : t; }

  function drawHub(g, opt) {
    ctx.save();
    var rr = g.R * (opt.r || 0.16);
    ctx.beginPath(); ctx.arc(g.cx, g.cy, rr, 0, TAU); ctx.fillStyle = '#ffffff'; ctx.fill();
    ctx.lineWidth = 1; ctx.strokeStyle = opt.color ? rgba(opt.color, 0.34) : 'rgba(24,24,24,.18)'; ctx.stroke();
    ctx.beginPath(); ctx.arc(g.cx, g.cy, rr + 7, 0, TAU);
    ctx.strokeStyle = opt.color ? rgba(opt.color, 0.14) : 'rgba(24,24,24,.08)'; ctx.lineWidth = 1; ctx.stroke();
    ctx.restore();

    if (opt.plus) {
      ctx.save(); ctx.strokeStyle = 'rgba(24,24,24,.42)'; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.moveTo(g.cx - 5, g.cy); ctx.lineTo(g.cx + 5, g.cy); ctx.moveTo(g.cx, g.cy - 5); ctx.lineTo(g.cx, g.cy + 5); ctx.stroke(); ctx.restore();
      return;
    }
    var title = opt.title || ''; var lines = opt.lines || [];
    var maxW = rr * 1.62;
    var fs = clamp(g.R * 0.063, 11, 17);
    ctx.save(); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    var tlines = [];
    ctx.font = '700 ' + fs + 'px "Newsreader","Songti SC","STSong","SimSun",serif';
    var cur = '';
    for (var i = 0; i < title.length; i++) {
      var test = cur + title[i];
      if (cur && ctx.measureText(test).width > maxW) { tlines.push(cur); cur = title[i]; } else cur = test;
    }
    if (cur) tlines.push(cur);
    if (tlines.length > 3) { tlines = tlines.slice(0, 3); tlines[2] = tlines[2].slice(0, Math.max(1, tlines[2].length - 1)) + '…'; }
    var lfs = clamp(g.R * 0.046, 9.5, 11.5);
    var lh = fs * 1.3, lh2 = lfs * 1.5;
    var total = tlines.length * lh + (lines.length ? lines.length * lh2 + 4 : 0);
    var y = g.cy - total / 2 + lh / 2 - (opt.plusSlot ? rr * 0.17 : 0);
    ctx.fillStyle = '#181818';
    for (var k = 0; k < tlines.length; k++) { ctx.fillText(tlines[k], g.cx, y); y += lh; }
    if (lines.length) {
      y += 4 - lh / 2 + lh2 / 2;
      ctx.font = '500 ' + lfs + 'px "Inter","Microsoft YaHei",sans-serif';
      ctx.fillStyle = '#837e75';
      for (var j = 0; j < lines.length; j++) { ctx.fillText(lines[j], g.cx, y); y += lh2; }
    }
    ctx.restore();
  }

  // 中心 hub 底部的「＋」按钮位置（新建分支）
  function hubPlusPos(g, rFrac) {
    var rr = g.R * (rFrac || 0.17);
    return { x: g.cx, y: g.cy + rr * 0.86, r: clamp(rr * 0.34, 9, 13) };
  }
  function drawHubPlus(g, rFrac, color) {
    var hp = hubPlusPos(g, rFrac);
    var hot = S.hover && S.hover.type === 'plus';
    var cc = color || '#837e75';
    ctx.save();
    ctx.setLineDash([2.5, 3]); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.arc(hp.x, hp.y, hp.r + 2.5, 0, TAU);
    ctx.strokeStyle = rgba(cc, hot ? 0.9 : 0.45); ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath(); ctx.arc(hp.x, hp.y, hp.r, 0, TAU);
    ctx.fillStyle = hot ? rgba(cc, 0.95) : 'rgba(255,255,255,.96)'; ctx.fill();
    var s = hp.r * 0.46;
    ctx.beginPath();
    ctx.moveTo(hp.x - s, hp.y); ctx.lineTo(hp.x + s, hp.y);
    ctx.moveTo(hp.x, hp.y - s); ctx.lineTo(hp.x, hp.y + s);
    ctx.strokeStyle = hot ? '#ffffff' : shade(cc, 0.12);
    ctx.lineWidth = 1.5; ctx.lineCap = 'round'; ctx.stroke();
    ctx.restore();
  }

  function arcPath(g, t0, t1, r0, r1) {
    // t 以「正上方为 0、顺时针为正」计，换算到 canvas 角度需 -PI/2
    ctx.beginPath();
    ctx.arc(g.cx, g.cy, g.R * r1, t0 - Math.PI / 2, t1 - Math.PI / 2, false);
    ctx.arc(g.cx, g.cy, g.R * r0, t1 - Math.PI / 2, t0 - Math.PI / 2, true);
    ctx.closePath();
  }
  function fillBand(g, t0, t1, r0, r1, color, alpha, hover) {
    ctx.save();
    arcPath(g, t0, t1, r0, r1);
    ctx.fillStyle = rgba(color, (hover ? 0.34 : 0.2) * alpha); ctx.fill();
    ctx.beginPath();
    ctx.arc(g.cx, g.cy, g.R * r1, t0 - Math.PI / 2, t1 - Math.PI / 2, false);
    ctx.strokeStyle = rgba(color, hover ? 0.92 : 0.5);
    ctx.lineWidth = hover ? 1.6 : 1;
    ctx.stroke();
    ctx.restore();
  }

  function radialLabel(g, t, rpx, text, font, color) {
    var x = g.cx + Math.sin(t) * rpx, y = g.cy - Math.cos(t) * rpx;
    var s = Math.sin(t), c = Math.cos(t);
    ctx.save(); ctx.translate(x, y); ctx.font = font; ctx.fillStyle = color; ctx.textBaseline = 'middle';
    if (Math.abs(s) < 0.3) {
      ctx.textAlign = 'center';
      var dy = c > 0 ? -2 : 13;
      ctx.fillText(text, 0, dy);
    } else if (s > 0) {
      ctx.rotate(t); ctx.textAlign = 'left'; ctx.fillText(text, 4, 0);
    } else {
      ctx.rotate(t - Math.PI); ctx.textAlign = 'right'; ctx.fillText(text, -4, 0);
    }
    ctx.restore();
  }

  function curveBetween(p1, p2, pull, color, width, alpha, dash) {
    var g = S.geom;
    var mx = (p1.x + p2.x) / 2, my = (p1.y + p2.y) / 2;
    var vx = g.cx - mx, vy = g.cy - my, vl = Math.hypot(vx, vy) || 1;
    var cxp = mx + vx / vl * Math.hypot(p2.x - p1.x, p2.y - p1.y) * pull;
    var cyp = my + vy / vl * Math.hypot(p2.x - p1.x, p2.y - p1.y) * pull;
    ctx.save(); ctx.beginPath(); ctx.moveTo(p1.x, p1.y); ctx.quadraticCurveTo(cxp, cyp, p2.x, p2.y);
    ctx.strokeStyle = rgba(color, alpha); ctx.lineWidth = width; ctx.lineCap = 'round';
    if (dash) ctx.setLineDash(dash);
    ctx.stroke(); ctx.restore();
  }

  // 流动连线：底层淡线 + 沿线流动的虚线（lineDashOffset 随时间推进），选中项更快更亮
  function flowCurve(p1, p2, pull, color, width, alpha, dashSpeed, hot) {
    var g = S.geom;
    var mx = (p1.x + p2.x) / 2, my = (p1.y + p2.y) / 2;
    var vx = g.cx - mx, vy = g.cy - my, vl = Math.hypot(vx, vy) || 1;
    var len = Math.hypot(p2.x - p1.x, p2.y - p1.y);
    var cxp = mx + vx / vl * len * pull, cyp = my + vy / vl * len * pull;
    ctx.save();
    ctx.beginPath(); ctx.moveTo(p1.x, p1.y); ctx.quadraticCurveTo(cxp, cyp, p2.x, p2.y);
    ctx.strokeStyle = rgba(color, alpha * 0.32);
    ctx.lineWidth = Math.max(0.55, width * 0.8); ctx.lineCap = 'round'; ctx.stroke();
    var dash = hot ? 5 : 3.4, gap = hot ? 13 : 17;
    ctx.setLineDash([dash, gap]);
    ctx.lineDashOffset = -(S.flow * 34 * (dashSpeed || 1)) % (dash + gap);
    ctx.strokeStyle = rgba(color, Math.min(0.96, alpha + (hot ? 0.3 : 0.14)));
    ctx.lineWidth = width; ctx.stroke();
    ctx.restore();
  }

  // 知识点之间的串联：共享同一个标签即视为有关系（同一分支内），只取相邻对避免线团
  function topicPointLinks(lay) {
    var byTag = {}, out = [], seen = {};
    lay.forEach(function (l) {
      asList(l.p.tags).forEach(function (t) {
        t = String(t || '').trim();
        if (!t || t === l.p.topic) return;
        (byTag[t] = byTag[t] || []).push(l);
      });
    });
    Object.keys(byTag).forEach(function (t) {
      var arr = byTag[t];
      for (var i = 0; i < arr.length - 1 && out.length < 44; i++) {
        var a = arr[i], b = arr[i + 1];
        if (!a || !b || a === b) continue;
        var k = Math.min(a.p.id, b.p.id) + '-' + Math.max(a.p.id, b.p.id);
        if (seen[k]) { seen[k].w++; continue; }
        var rec = { a: a, b: b, w: 1, tag: t };
        seen[k] = rec; out.push(rec);
      }
    });
    return out;
  }

  function drawBackdrop(g) {
    // 同心参考圆 + 十字刻度
    ctx.save();
    if (g.half) {
      [[0.94, 'rgba(24,24,24,.09)', []], [0.68, 'rgba(24,24,24,.16)', [2, 7]], [0.34, 'rgba(24,24,24,.12)', [1, 8]]].forEach(function (rg) {
        ctx.beginPath(); ctx.arc(g.cx, g.cy, g.R * rg[0], -Math.PI / 2, Math.PI / 2, false);
        ctx.setLineDash(rg[2]); ctx.lineWidth = 1; ctx.strokeStyle = rg[1]; ctx.stroke();
      });
      ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo(g.cx, g.cy - g.R * 0.94); ctx.lineTo(g.cx, g.cy + g.R * 0.94);
      ctx.strokeStyle = 'rgba(24,24,24,.12)'; ctx.stroke();
      ctx.restore();
      return;
    }
    ctx.strokeStyle = 'rgba(24,24,24,.07)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.arc(g.cx, g.cy, g.R * 0.94, 0, TAU); ctx.stroke();
    // 外环刻度：每 5 度一短划，每 30 度一长划
    ctx.save();
    for (var ti = 0; ti < 72; ti++) {
      var ta = TAU * ti / 72, long = ti % 6 === 0;
      var r1i = g.R * 0.985, r0i = g.R * (long ? 0.952 : 0.968);
      ctx.beginPath();
      ctx.moveTo(g.cx + Math.sin(ta) * r0i, g.cy - Math.cos(ta) * r0i);
      ctx.lineTo(g.cx + Math.sin(ta) * r1i, g.cy - Math.cos(ta) * r1i);
      ctx.strokeStyle = long ? 'rgba(24,24,24,.18)' : 'rgba(24,24,24,.09)';
      ctx.lineWidth = 1; ctx.stroke();
    }
    ctx.restore();
    ctx.setLineDash([2, 7]); ctx.strokeStyle = 'rgba(24,24,24,.16)';
    ctx.beginPath(); ctx.arc(g.cx, g.cy, g.R * 0.68, 0, TAU); ctx.stroke();
    ctx.setLineDash([1, 8]); ctx.strokeStyle = 'rgba(24,24,24,.12)';
    ctx.beginPath(); ctx.arc(g.cx, g.cy, g.R * 0.34, 0, TAU); ctx.stroke();
    ctx.restore();
  }

  // ------------------------------------------------------------ 总览布局
  function computeOverviewLayout(g) {
    var doms = S.data.domains, n = doms.length, gap = n > 1 ? 0.045 : 0;
    var usable = TAU - gap * n, total = 0;
    var weights = doms.map(function (d) { return Math.max(1, d.point_count) + 26; });
    weights.forEach(function (w) { total += w; });
    var cursor = -Math.PI / 2 - Math.PI / 2; // 不使用：统一以 t=0（正上方）为起点
    cursor = 0;
    var out = [];
    for (var i = 0; i < n; i++) {
      var w = weights[i] / total * usable;
      var t0 = cursor + gap / 2, t1 = t0 + w;
      cursor = t1 + gap / 2;
      out.push({ dm: doms[i], i: i, t0: t0, t1: t1, mid: (t0 + t1) / 2, color: domainColor(doms[i], i) });
    }
    return out;
  }

  // ------------------------------------------------------------ 总览绘制
  function placeOverviewLabels(g, lay, hotDom) {
    var items = lay.map(function (l) {
      var s = Math.sin(l.mid);
      return { l: l, y0: g.cy - Math.cos(l.mid) * g.R * 0.655, side: s >= 0 ? 'right' : 'left' };
    });
    var out = [];
    var nf = '500 ' + clamp(g.R * 0.056, 11.5, 12.5) + 'px "Inter","Microsoft YaHei",sans-serif';
    var sf = '500 ' + clamp(g.R * 0.042, 9.2, 10.2) + 'px "Inter","Microsoft YaHei",sans-serif';
    ['right', 'left'].forEach(function (side) {
      var arr = items.filter(function (it) { return it.side === side; }).sort(function (a, b) { return a.y0 - b.y0; });
      if (!arr.length) return;
      var minY = 96, maxY = g.h - 62, gap = 25;
      var ys = arr.map(function (it) { return clamp(it.y0, minY, maxY); });
      var i;
      for (i = 0; i < ys.length; i++) ys[i] = Math.max(ys[i], i === 0 ? minY : ys[i - 1] + gap);
      if (ys[ys.length - 1] > maxY) {
        var shift = ys[ys.length - 1] - maxY;
        for (i = 0; i < ys.length; i++) ys[i] -= shift;
        for (i = 0; i < ys.length; i++) ys[i] = Math.max(ys[i], i === 0 ? minY : ys[i - 1] + gap);
      }
      var lx = g.cx + (side === 'right' ? 1 : -1) * Math.max(g.R * 0.735, 156);
      arr.forEach(function (it, idx) {
        ctx.save();
        ctx.font = nf; var nameW = ctx.measureText(it.l.dm.domain).width;
        ctx.font = sf; var subW = ctx.measureText(fmt(it.l.dm.point_count) + ' 知识点').width;
        ctx.restore();
        var gp = 7, totalW = nameW + gp + subW;
        out.push({
          l: it.l, side: side, x: side === 'right' ? lx : lx - totalW, ly: ys[idx],
          nameW: nameW, subW: subW, gapPx: gp, totalW: totalW, nameFont: nf, subFont: sf,
          anchor: P(it.l.mid, 0.66), color: it.l.color
        });
      });
    });
    return out;
  }

  function drawOverview(g) {
    var lay = computeOverviewLayout(g);
    var labels = placeOverviewLabels(g, lay, null);
    S.layout = { level: 'overview', domains: lay, pills: [], labels: labels };
    var hotDom = null;
    if (S.hover && S.hover.type === 'domain') hotDom = S.hover.domain;
    if (S.railHover && S.railHover.type === 'domain') hotDom = S.railHover.domain;

    // 外侧标注：均匀错开的两列标签 + 引线（领域都集中在左侧时也不会叠字）
    labels.forEach(function (it) {
      var l = it.l, active = hotDom === l.dm.domain;
      var ex = it.side === 'right' ? it.x - 6 : it.x + it.totalW + 6;
      var ey = it.ly;
      var mx = it.side === 'right' ? Math.min(it.anchor.x + 26, ex) : Math.max(it.anchor.x - 26, ex);
      ctx.save();
      ctx.beginPath(); ctx.moveTo(it.anchor.x, it.anchor.y);
      ctx.quadraticCurveTo(mx, ey, ex, ey);
      ctx.strokeStyle = rgba(active ? l.color : '#837e75', active ? 0.85 : 0.38);
      ctx.lineWidth = active ? 1.5 : 0.9; ctx.stroke();
      ctx.beginPath(); ctx.arc(it.anchor.x, it.anchor.y, active ? 2.6 : 1.8, 0, TAU);
      ctx.fillStyle = active ? l.color : 'rgba(131,126,117,.7)'; ctx.fill();
      // 标签底：极淡的纸色，保证压在参考线上也可读
      roundRect(it.x - 5, ey - 11, it.totalW + 10, 22, 6);
      ctx.fillStyle = active ? 'rgba(248,246,240,.97)' : 'rgba(248,246,240,.9)'; ctx.fill();
      ctx.restore();
      ctx.save();
      ctx.textBaseline = 'middle';
      var ny = ey;
      if (it.side === 'right') {
        ctx.textAlign = 'left';
        ctx.font = it.nameFont; ctx.fillStyle = active ? shade(l.color, 0.15) : '#181818'; ctx.fillText(l.dm.domain, it.x, ny);
        ctx.font = it.subFont; ctx.fillStyle = active ? '#5b5750' : '#837e75'; ctx.fillText(fmt(l.dm.point_count) + ' 知识点', it.x + it.nameW + it.gapPx, ny + 0.5);
      } else {
        ctx.font = it.subFont; ctx.textAlign = 'right'; ctx.fillStyle = active ? '#5b5750' : '#837e75'; ctx.fillText(fmt(l.dm.point_count) + ' 知识点', it.x + it.totalW, ny + 0.5);
        ctx.font = it.nameFont; ctx.textAlign = 'left'; ctx.fillStyle = active ? shade(l.color, 0.15) : '#181818'; ctx.fillText(l.dm.domain, it.x, ny);
      }
      ctx.restore();
    });

    // 跨领域连线（先算角度，再画在底层）
    var links = (S.data.domain_links || []).slice(0, 18);
    links.forEach(function (ln) {
      var la = lay.find(function (x) { return x.dm.domain === ln.a; });
      var lb = lay.find(function (x) { return x.dm.domain === ln.b; });
      if (!la || !lb) return;
      var active = hotDom && (ln.a === hotDom || ln.b === hotDom);
      var p1 = P(la.mid, 0.235), p2 = P(lb.mid, 0.235);
      var alpha = active ? 0.55 : (0.1 + Math.min(0.16, ln.w / 900));
      flowCurve(p1, p2, 0.22, active ? '#a51c30' : '#837e75', active ? 2.4 : (0.8 + Math.min(2, ln.w / 120)), alpha, active ? 2.2 : 1, active);
    });

    lay.forEach(function (l) {
      var d = l.dm, col = l.color, active = hotDom === d.domain;
      var a0 = l.t0, a1 = l.t1, w = a1 - a0;
      // 分支梳线
      var brs = d.branches.slice(0, 40);
      if (brs.length) {
        var bw = w / brs.length;
        ctx.save();
        for (var bi = 0; bi < brs.length; bi++) {
          var bm = a0 + bw * (bi + 0.5);
          var p0 = P(bm, 0.30), p1 = P(bm, active ? 0.53 : 0.50);
          ctx.beginPath(); ctx.moveTo(p0.x, p0.y); ctx.lineTo(p1.x, p1.y);
          ctx.strokeStyle = rgba(col, active ? 0.85 : 0.3);
          ctx.lineWidth = clamp(bw * g.R * 0.022, 0.7, 1.7); ctx.lineCap = 'butt'; ctx.stroke();
        }
        ctx.restore();
      }
      // 领域弧带
      var inner = 0.52, outer = active ? 0.64 : 0.615;
      fillBand(g, a0 + 0.004, a1 - 0.004, inner, outer, col, active ? 1 : 0.86, active);
      // 内节点 + 辐条
      var dot = P(l.mid, 0.235);
      var pIn = P(l.mid, 0.168);
      ctx.save();
      ctx.beginPath(); ctx.moveTo(pIn.x, pIn.y); ctx.lineTo(dot.x, dot.y);
      ctx.strokeStyle = rgba(col, active ? 0.75 : 0.45); ctx.lineWidth = active ? 2.2 : 1.4; ctx.stroke();
      ctx.beginPath(); ctx.arc(dot.x, dot.y, active ? 5 : 3.8, 0, TAU);
      ctx.fillStyle = col; ctx.fill(); ctx.lineWidth = 1.6; ctx.strokeStyle = '#ffffff'; ctx.stroke();
      ctx.restore();
    });

    drawHub(g, { r: 0.16, plus: true });
    // hub 下方小字
    ctx.save(); ctx.textAlign = 'center'; ctx.font = '500 ' + clamp(g.R * 0.042, 9, 10.5) + 'px "Inter","Microsoft YaHei",sans-serif';
    ctx.fillStyle = 'rgba(131,126,117,.78)'; ctx.fillText('点开一个领域', g.cx, g.cy + g.R * 0.16 + 30); ctx.restore();
  }

  // ------------------------------------------------------------ 领域（分支）布局
  function computeDomainLayout(g, dm) {
    var brs = dm.branches, n = brs.length;
    if (!n) return [];
    var gap = n > 60 ? 0.004 : n > 30 ? 0.008 : n > 14 ? 0.014 : 0.03;
    var usable = TAU - gap * n;
    var weights = brs.map(function (b) { return b.point_count > 0 ? b.point_count * 0.55 + 3 : 2.6; });
    var total = 0; weights.forEach(function (w) { total += w; });
    var cursor = 0, out = [];
    for (var i = 0; i < n; i++) {
      var w = weights[i] / total * usable;
      var t0 = cursor + gap / 2, t1 = t0 + w;
      cursor = t1 + gap / 2;
      out.push({ b: brs[i], i: i, t0: t0, t1: t1, mid: (t0 + t1) / 2, w: w, color: branchColor(dm, brs[i], i) });
    }
    return out;
  }

  function domainPillPositions(g) {
    var doms = S.data.domains, n = doms.length, out = [];
    for (var i = 0; i < n; i++) {
      var dm = doms[i];
      var t = TAU * i / n + 0.18;
      var p = P(t, 0.935);
      // 避开底部统计/控制条
      var pill = { dm: dm, i: i, t: t, x: p.x, y: p.y, color: domainColor(dm, i), hidden: p.y > g.h - 64 };
      out.push(pill);
    }
    return out;
  }

  function drawDomain(g, dm) {
    var idxD = S.data.domains.indexOf(dm);
    var dcol = domainColor(dm, idxD);
    var lay = computeDomainLayout(g, dm).map(function (l) {
      return { b: l.b, i: l.i, w: l.w, t0: l.t0 + S.rot, t1: l.t1 + S.rot, mid: l.mid + S.rot, color: l.color };
    });
    var pills = domainPillPositions(g);
    S.layout = { level: 'domain', branches: lay, pills: pills };
    var hotIdx = -1;
    if (S.hover && S.hover.type === 'branch') hotIdx = S.hover.idx;
    if (S.railHover && S.railHover.type === 'branch') hotIdx = S.railHover.idx;
    var hotPill = S.hover && S.hover.type === 'pill' ? S.hover.pill : null;

    // 跨域连线
    var curName = dm.domain;
    (S.data.domain_links || []).forEach(function (ln) {
      if (ln.a !== curName && ln.b !== curName) return;
      var other = ln.a === curName ? ln.b : ln.a;
      var pill = pills.find(function (p) { return p.dm.domain === other; });
      if (!pill || pill.hidden) return;
      var active = hotPill && hotPill.dm.domain === other;
      var p0 = P(normAngle(Math.atan2(pill.x - g.cx, -(pill.y - g.cy))), 0.2);
      flowCurve(p0, { x: pill.x, y: pill.y }, 0.14, active ? '#a51c30' : '#837e75', active ? 2.6 : (0.9 + Math.min(2.2, ln.w / 110)), active ? 0.6 : 0.2 + Math.min(0.14, ln.w / 900), active ? 2.4 : 1.1, active);
    });

    // 同域分支共现连线
    var blinks = dm.links || [];
    var byTopic = {};
    lay.forEach(function (l) { byTopic[l.b.topic] = l; });
    blinks.forEach(function (ln) {
      var a = byTopic[ln.a], b = byTopic[ln.b];
      if (!a || !b) return;
      var active = hotIdx >= 0 && (a.i === hotIdx || b.i === hotIdx);
      var p1 = P(a.mid, 0.325), p2 = P(b.mid, 0.325);
      flowCurve(p1, p2, 0.38, active ? a.color : '#837e75', active ? 2.6 : 0.7 + Math.min(1.6, ln.w / 60), active ? 0.7 : 0.16 + Math.min(0.12, ln.w / 360), active ? 2.2 : 1.2, active);
    });

    // 辐条与内节点
    lay.forEach(function (l) {
      var active = l.i === hotIdx;
      var dot = P(l.mid, 0.30), pin = P(l.mid, 0.18);
      ctx.save();
      ctx.beginPath(); ctx.moveTo(pin.x, pin.y); ctx.lineTo(dot.x, dot.y);
      ctx.strokeStyle = active ? l.color : 'rgba(24,24,24,.24)'; ctx.lineWidth = active ? 1.8 : 0.9; ctx.stroke();
      ctx.beginPath(); ctx.arc(dot.x, dot.y, active ? 4.2 : 2.8, 0, TAU);
      ctx.fillStyle = l.b.point_count > 0 ? l.color : 'rgba(131,126,117,.5)'; ctx.fill();
      ctx.restore();
    });

    // 分支扇段
    lay.forEach(function (l) {
      var active = l.i === hotIdx;
      var outer = active ? 0.585 : 0.56;
      var empty = !l.b.point_count;
      fillBand(g, l.t0 + 0.0015, l.t1 - 0.0015, 0.36, outer, l.color, empty ? 0.22 : (active ? 1 : 0.86), active);
      if (empty) {
        ctx.save(); arcPath(g, l.t0 + 0.002, l.t1 - 0.002, 0.36, outer);
        ctx.setLineDash([3, 3]); ctx.strokeStyle = rgba(l.color, 0.6); ctx.lineWidth = 1; ctx.stroke(); ctx.restore();
      }
    });

    // 标签（贪心排布：放得下才放）
    var labels = [];
    var f1 = '600 ' + clamp(g.R * 0.052, 10.5, 12) + 'px "Inter","Microsoft YaHei",sans-serif';
    var f2 = '500 9.5px "Inter","Microsoft YaHei",sans-serif';
    var lr = 0.635 * g.R;
    ctx.save(); ctx.font = f1;
    lay.slice().sort(function (a, b) { return b.w - a.w; }).forEach(function (l) {
      if (!l.b.topic) return;
      var txt = l.b.topic, tw = ctx.measureText(txt).width + 16;
      if (l.w * lr >= tw || l.i === hotIdx) labels.push({ l: l, tw: tw });
    });
    ctx.restore();
    labels.forEach(function (x) {
      var l = x.l, active = l.i === hotIdx;
      radialLabel(g, l.mid, lr, l.b.topic, f1, active ? shade(l.color, 0.18) : '#181818');
      if (active) radialLabel(g, l.mid, lr + 13, fmt(l.b.point_count) + ' 个知识点', f2, '#5b5750');
    });

    // 中心 hub
    drawHub(g, { r: 0.17, color: dcol, title: dm.domain, plusSlot: true, lines: [fmt(dm.point_count) + ' 知识点 · ' + fmt(dm.topic_count) + ' 分支'] });
    drawHubPlus(g, 0.17, dcol);

    // 外围领域切换胶囊
    pills.forEach(function (p) {
      if (p.hidden) return;
      var isCur = p.dm.domain === dm.domain;
      var hovered = hotPill === p;
      drawPill(g, p, isCur, hovered);
    });
  }

  function roundRect(x, y, w, h, r) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function drawPill(g, p, isCur, hovered) {
    var txt = p.dm.domain;
    ctx.save(); ctx.font = (isCur ? '700 ' : '500 ') + '10.5px "Inter","Microsoft YaHei",sans-serif';
    var tw = ctx.measureText(txt).width;
    var w = tw + (isCur ? 30 : 26), h = 20;
    ctx.translate(p.x, p.y);
    roundRect(-w / 2, -h / 2, w, h, 10);
    if (isCur) { ctx.fillStyle = rgba(p.color, 0.92); ctx.fill(); }
    else { ctx.fillStyle = hovered ? '#ffffff' : 'rgba(248,246,240,.92)'; ctx.fill(); ctx.strokeStyle = hovered ? rgba(p.color, 0.8) : 'rgba(24,24,24,.16)'; ctx.lineWidth = 1; ctx.stroke(); }
    ctx.beginPath(); ctx.arc(-w / 2 + 10, 0, 3, 0, TAU);
    ctx.fillStyle = isCur ? 'rgba(255,255,255,.95)' : p.color; ctx.fill();
    ctx.fillStyle = isCur ? '#ffffff' : '#181818'; ctx.textBaseline = 'middle'; ctx.textAlign = 'left';
    ctx.fillText(txt, -w / 2 + 16, 0.5);
    ctx.restore();
  }

  // ------------------------------------------------------------ 分支（知识点）布局与绘制
  function computeTopicLayout(g, td) {
    var pts = (td.points || []).slice(0, 160), n = pts.length, out = [];
    var rot = S.rot;
    if (g.half) {
      // 半圆：知识点沿右半圈从正上铺到正下，半径错落，避免挤成一条线
      var span = Math.PI * 0.9, a0 = Math.PI * 0.05;
      for (var j = 0; j < n; j++) {
        var pj = pts[j], ij = num(pj.importance, 3);
        var tj = a0 + span * (n > 1 ? j / (n - 1) : 0.5);
        var rf = 0.46 + 0.46 * ((j * 0.6180339887) % 1);
        var posj = P(tj, rf);
        out.push({ p: pj, i: j, t: tj, rf: rf, x: posj.x, y: posj.y, dotR: 2.4 + ij * 0.5 });
      }
      return out;
    }
    for (var i = 0; i < n; i++) {
      var p = pts[i], imp = num(p.importance, 3);
      var t = rot + TAU * i / n;
      var jitter = ((i * 0.6180339887) % 1);
      var rf = 0.47 + 0.36 * jitter;
      var pos = P(t, rf);
      out.push({ p: p, i: i, t: t, rf: rf, x: pos.x, y: pos.y, dotR: 2.4 + imp * 0.5 });
    }
    return out;
  }

  function drawTopic(g, dm, td) {
    var idxD = S.data.domains.indexOf(dm);
    var dcol = domainColor(dm, idxD);
    var br = branchOf(dm, S.topic);
    var bcol = br ? branchColor(dm, br.b, br.i) : dcol;
    // 半圆模式不画外围领域胶囊（左侧空间让给正文），导航用顶部面包屑
    var pills = g.half ? [] : domainPillPositions(g);
    var lay = computeTopicLayout(g, td);
    S.layout = { level: 'topic', points: lay, pills: pills, branches: [] };
    var hotIdx = -1;
    if (S.hover && S.hover.type === 'point') hotIdx = S.hover.idx;
    if (S.railHover && S.railHover.type === 'point') hotIdx = S.railHover.pid;
    var hotPill = S.hover && S.hover.type === 'pill' ? S.hover.pill : null;

    // 跨域连线（从 hub 到外围领域胶囊）
    (S.data.domain_links || []).forEach(function (ln) {
      if (ln.a !== dm.domain && ln.b !== dm.domain) return;
      var other = ln.a === dm.domain ? ln.b : ln.a;
      var pill = pills.find(function (p) { return p.dm.domain === other; });
      if (!pill || pill.hidden) return;
      var active = hotPill && hotPill.dm.domain === other;
      var a = normAngle(Math.atan2(pill.x - g.cx, -(pill.y - g.cy)));
      var p0 = P(a, 0.2);
      curveBetween(p0, { x: pill.x, y: pill.y }, 0.14, active ? '#a51c30' : '#837e75', active ? 2.6 : (0.8 + Math.min(2, ln.w / 120)), active ? 0.6 : 0.16 + Math.min(0.14, ln.w / 900), active ? null : [4, 6]);
    });

    // 知识点之间的串联（共享标签）——流动曲线，先画在底下
    topicPointLinks(lay).forEach(function (lk) {
      var hotL = (S.pointId != null && (Number(S.pointId) === Number(lk.a.p.id) || Number(S.pointId) === Number(lk.b.p.id)));
      flowCurve({ x: lk.a.x, y: lk.a.y }, { x: lk.b.x, y: lk.b.y }, 0.36,
        hotL ? bcol : '#837e75', hotL ? 1.5 : 0.7 + Math.min(0.9, lk.w * 0.25),
        hotL ? 0.6 : 0.14 + Math.min(0.16, lk.w * 0.08), 1.25, hotL);
    });

    // 辐条：从中心 hub 流向每个知识点
    lay.forEach(function (l) {
      var sel = (S.pointId != null && Number(S.pointId) === Number(l.p.id));
      var hotP = hotIdx === l.i || hotIdx === l.p.id;
      var hubP = P(l.t, g.half ? 0.21 : 0.30);
      if (g.half || sel || hotP) {
        flowCurve(hubP, { x: l.x, y: l.y }, 0.16, sel || hotP ? bcol : '#837e75',
          sel ? 1.7 : (hotP ? 1.25 : 0.65), sel ? 0.72 : (hotP ? 0.55 : 0.16), sel ? 1.8 : 1, sel || hotP);
        return;
      }
      ctx.save();
      ctx.beginPath(); ctx.moveTo(hubP.x, hubP.y); ctx.lineTo(l.x, l.y);
      ctx.strokeStyle = 'rgba(24,24,24,.15)';
      ctx.lineWidth = 0.7; ctx.stroke();
      ctx.restore();
    });

    // 圆点
    lay.forEach(function (l) {
      var imp = num(l.p.importance, 3);
      var sel = S.pointId != null && Number(S.pointId) === Number(l.p.id);
      var hot = hotIdx === l.i || hotIdx === l.p.id;
      var c = mix(bcol, '#6b5340', clamp((imp - 1) / 4, 0, 1) * 0.55);
      ctx.save();
      if (sel || hot) {
        ctx.beginPath(); ctx.arc(l.x, l.y, l.dotR + 5.5, 0, TAU); ctx.fillStyle = rgba(bcol, 0.16); ctx.fill();
        ctx.beginPath(); ctx.arc(l.x, l.y, l.dotR + 2.6, 0, TAU); ctx.strokeStyle = rgba(bcol, 0.75); ctx.lineWidth = 1.2; ctx.stroke();
      }
      ctx.beginPath(); ctx.arc(l.x, l.y, sel ? l.dotR + 1.4 : l.dotR, 0, TAU);
      ctx.fillStyle = c; ctx.fill(); ctx.lineWidth = 1.4; ctx.strokeStyle = 'rgba(255,255,255,.9)'; ctx.stroke();
      ctx.restore();
    });

    // 中心 hub
    drawHub(g, { r: 0.205, color: bcol, title: S.topic, plusSlot: true, lines: [fmt(td.points.length) + ' 知识点 · ' + fmt(td.sources.length) + ' 篇原文'] });
    drawHubPlus(g, 0.205, bcol);

    // 画布上只标注「当前选中 / 悬停」的知识点，其余靠圆点悬停浮签，避免 47 篇标题互相叠压
    ctx.save();
    ctx.font = '600 11px "Inter","Microsoft YaHei",sans-serif';
    lay.forEach(function (l) {
      var sel = S.pointId != null && Number(S.pointId) === Number(l.p.id);
      var hot = hotIdx === l.i || hotIdx === l.p.id;
      if (!sel && !hot) return;
      var txt = String(l.p.title || '');
      var short = txt.length > 18 ? txt.slice(0, 18) + '…' : txt;
      var tw = ctx.measureText(short).width;
      var right = l.x + 10 + tw <= g.w - 12;
      if (!right && l.x - 10 - tw < 12) right = l.x >= g.cx;
      var x = l.x + (right ? 10 : -10), y = l.y;
      // 纸底标签，压在辐条上也清晰
      var bx = right ? x - 4 : x - tw - 4;
      ctx.fillStyle = 'rgba(248,246,240,.92)';
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(bx, y - 10, tw + 8, 20, 5); else ctx.rect(bx, y - 10, tw + 8, 20);
      ctx.fill();
      ctx.textAlign = right ? 'left' : 'right'; ctx.textBaseline = 'middle';
      ctx.fillStyle = sel ? shade(bcol, 0.25) : '#181818';
      ctx.fillText(short, x, y + 0.5);
      if (sel) { ctx.strokeStyle = rgba(bcol, 0.55); ctx.lineWidth = 1.2; ctx.beginPath(); ctx.moveTo(bx + 5, y + 11); ctx.lineTo(bx + 5 + tw, y + 11); ctx.stroke(); }
    });
    ctx.restore();

    // 外围领域胶囊
    pills.forEach(function (p) {
      if (p.hidden) return;
      var isCur = p.dm.domain === dm.domain;
      drawPill(g, p, isCur, hotPill === p);
    });
  }

  // ------------------------------------------------------------ 主绘制
  function draw() {
    if (!W || !H) resizeCanvas();
    S.geom = computeGeom();
    var g = S.geom;
    ctx.clearRect(0, 0, W, H);
    drawBackdrop(g);
    if (!S.data) { S.layout = {}; return; }
    if (S.level === 'overview') { drawOverview(g); return; }
    var dm = domainByName(S.domain);
    if (!dm) { S.level = 'overview'; S.domain = null; S.topic = null; S.pointId = null; renderRail(); updateCrumbs(); S.needDraw = true; return; }
    if (S.level === 'domain') { drawDomain(g, dm); return; }
    var td = getTopic(dm.domain, S.topic);
    if (!td) {
      S.layout = { level: 'topic', points: [], pills: domainPillPositions(g), branches: [] };
      var br = branchOf(dm, S.topic);
      drawHub({ cx: g.cx, cy: g.cy, R: g.R }, { r: 0.205, color: br ? branchColor(dm, br.b, br.i) : domainColor(dm, 0), title: S.topic || '', lines: ['正在载入…'] });
      var pills0 = domainPillPositions(g);
      pills0.forEach(function (p) { if (!p.hidden) drawPill(g, p, p.dm.domain === dm.domain, false); });
      return;
    }
    drawTopic(g, dm, td);
  }

  // ------------------------------------------------------------ 命中测试与悬停提示
  function hitTest(x, y) {
    if (!S.data || !S.geom) return null;
    var g = S.geom, R = g.R, dx = x - g.cx, dy = y - g.cy, r = Math.hypot(dx, dy);
    var lay = S.layout;
    // 领域胶囊
    if (lay.pills && lay.pills.length) {
      for (var i = 0; i < lay.pills.length; i++) {
        var p = lay.pills[i];
        if (p.hidden) continue;
        if (Math.abs(p.x - x) <= 34 && Math.abs(p.y - y) <= 12) {
          if (p.dm.domain === S.domain && S.level !== 'overview') return { type: 'pill', pill: p, key: 'pill|' + p.dm.domain + '|' + S.level };
          if (S.level === 'overview') continue;
          return { type: 'pill', pill: p, key: 'pill|' + p.dm.domain + '|' + S.level };
        }
      }
    }
    if (S.level === 'overview') {
      var hp0 = hubPlusPos(g, 0.16);
      if (Math.hypot(x - hp0.x, y - hp0.y) <= hp0.r + 5) return { type: 'plus', key: 'plus' };
      if (lay.labels) {
        for (var li = 0; li < lay.labels.length; li++) {
          var lb = lay.labels[li];
          if (x >= lb.x - 7 && x <= lb.x + lb.totalW + 7 && Math.abs(y - lb.ly) <= 12) {
            return { type: 'domain', i: lb.l.i, domain: lb.l.dm.domain, key: 'domain|' + lb.l.dm.domain };
          }
        }
      }
      if (r < R * 0.17) return null;
      if (r > R * 0.67) return null;
      var t = angleOf(x, y);
      var arr = lay.domains || [];
      for (var j = 0; j < arr.length; j++) {
        var d = arr[j];
        if (t >= d.t0 && t <= d.t1) return { type: 'domain', i: j, domain: d.dm.domain, key: 'domain|' + d.dm.domain };
      }
      return null;
    }
    if (S.level === 'domain') {
      var brs = lay.branches || [];
      var hp = hubPlusPos(g, 0.17);
      if (Math.hypot(x - hp.x, y - hp.y) <= hp.r + 5) return { type: 'plus', key: 'plus' };
      if (r <= R * 0.19) return { type: 'hub', key: 'hub' };
      if (r >= R * 0.33 && r <= R * 0.61) {
        var tb = angleOf(x, y);
        for (var k = 0; k < brs.length; k++) {
          var l = brs[k];
          var span = l.t1 - l.t0;
          if (tb >= l.t0 - 0.004 && tb <= l.t1 + 0.004) {
            if (span * R * Math.max(r, 0.3 * R) * 0.8 >= 8 || r >= R * 0.33) return { type: 'branch', idx: l.i, b: l.b, key: 'branch|' + l.i };
          }
        }
      }
      for (var q = 0; q < brs.length; q++) {
        var dd = Math.hypot(x - (S.geom.cx + R * 0.30 * Math.sin(brs[q].mid)), y - (S.geom.cy - R * 0.30 * Math.cos(brs[q].mid)));
        if (dd < 12) return { type: 'branch', idx: brs[q].i, b: brs[q].b, key: 'branch|' + brs[q].i };
      }
      return null;
    }
    // topic
    var pts = lay.points || [];
    var best = null, bestD = 12;
    for (var m = 0; m < pts.length; m++) {
      var dist = Math.hypot(pts[m].x - x, pts[m].y - y);
      if (dist < bestD) { bestD = dist; best = pts[m]; }
    }
    if (best) return { type: 'point', idx: best.i, p: best.p, pos: best, key: 'point|' + best.p.id };
    var hpt = hubPlusPos(g, 0.205);
    if (Math.hypot(x - hpt.x, y - hpt.y) <= hpt.r + 5) return { type: 'plus', key: 'plus' };
    if (r < R * 0.22) return { type: 'hub', key: 'hub' };
    return null;
  }

  function setHover(h) {
    var k = h ? h.key : '';
    if (k === S.hoverKey) return;
    S.hoverKey = k; S.hover = h; S.needDraw = true;
    cv.style.cursor = h ? 'pointer' : (S.zoom > 1.01 ? 'grab' : 'default');
    renderTooltip();
  }

  function renderTooltip() {
    var h = S.hover;
    if (!h || S.drag || S.modalOpen) { tooltipEl.hidden = true; return; }
    var html = '';
    if (h.type === 'domain') {
      var d = domainByName(h.domain); if (!d) { tooltipEl.hidden = true; return; }
      html = '<div class="tt-top"><span class="tt-kind">领域</span></div><div class="tt-title">' + esc(d.domain) + '</div><div class="tt-sub">' + fmt(d.point_count) + ' 个知识点 · ' + fmt(d.topic_count) + ' 个分支</div><div class="tt-hint">点击展开 →</div>';
    } else if (h.type === 'branch') {
      var b = h.b;
      html = '<div class="tt-top"><span class="tt-kind">分支</span></div><div class="tt-title">' + esc(b.topic) + '</div><div class="tt-sub">' + fmt(b.point_count) + ' 个知识点' + (b.tags && b.tags.length ? ' · ' + esc(b.tags.slice(0, 4).join(' / ')) : '') + '</div><div class="tt-hint">点击查看知识点 →</div>';
    } else if (h.type === 'point') {
      var p = h.p;
      html = '<div class="tt-top"><span class="tt-kind">知识点</span></div><div class="tt-title">' + esc(p.title) + '</div><div class="tt-sub">重要度 ' + esc(p.importance) + ' · 来源 ' + fmt(p.source_count) + ' 篇</div>' + (p.thesis ? '<div class="tt-thesis">' + esc(p.thesis) + '</div>' : '') + '<div class="tt-hint">点击查看知识详情 →</div>';
    } else if (h.type === 'plus') {
      html = '<div class="tt-top"><span class="tt-kind">新建</span></div><div class="tt-title">在这建一个新分支</div><div class="tt-hint">点击输入分支名称、选颜色 ＋</div>';
    } else if (h.type === 'pill') {
      var pd = h.pill.dm;
      var ln = domainLink(pd.domain, S.domain);
      html = '<div class="tt-top"><span class="tt-kind">领域</span></div><div class="tt-title">' + esc(pd.domain) + '</div><div class="tt-sub">' + fmt(pd.point_count) + ' 个知识点 · ' + fmt(pd.topic_count) + ' 个分支' + (ln ? ' · 与「' + esc(S.domain) + '」关联强度 ' + ln.w : '') + '</div><div class="tt-hint">' + (pd.domain === S.domain ? '当前领域' : '点击切换领域 →') + '</div>';
    }
    if (!html) { tooltipEl.hidden = true; return; }
    tooltipEl.innerHTML = html; tooltipEl.hidden = false;
    var tw = tooltipEl.offsetWidth, th = tooltipEl.offsetHeight;
    var x = S.mx + 16, y = S.my + 16;
    if (x + tw > W - 8) x = S.mx - tw - 14;
    if (y + th > H - 8) y = S.my - th - 14;
    tooltipEl.style.left = Math.max(6, x) + 'px'; tooltipEl.style.top = Math.max(6, y) + 'px';
  }

  // ------------------------------------------------------------ 导航
  function resetView(keepRot) {
    S.zoom = 1; S.panX = 0; S.panY = 0; if (!keepRot) S.rot = 0;
    zoomLabel.textContent = '100%'; S.needDraw = true;
  }
  // 半圆模式：轮盘收到左侧，右侧放大成正文面板
  function setHalf(on) {
    on = !!on;
    if (S.half === on) return;
    S.half = on;
    var ws = document.querySelector('.workspace');
    if (ws) ws.classList.toggle('half', on);
    S.panX = 0; S.panY = 0; S.needDraw = true;
    setTimeout(function () { resizeCanvas(); S.needDraw = true; }, 460);
  }
  function updateCrumbs() {
    if (!S.data) { crumbsEl.innerHTML = ''; return; }
    var tag = S.level === 'overview' ? '总览' : S.level === 'domain' ? '领域' : (S.pointId && S.railTab === 'detail' ? '知识点' : '分支');
    var html = '<span class="level-tag">' + tag + '</span>';
    if (S.level === 'overview') { html += '<span class="cur">全部知识</span>'; }
    else {
      html += '<button type="button" data-crumb="overview">总览</button><span class="sep">›</span>';
      if (S.level === 'domain') html += '<span class="cur">' + esc(S.domain) + '</span>';
      else {
        html += '<button type="button" data-crumb="domain">' + esc(S.domain) + '</button><span class="sep">›</span>';
        if (S.pointId && S.railTab === 'detail') {
          var dd = getDetail(S.pointId);
      html += '<button type="button" data-crumb="topic">' + esc(S.topic) + '</button><span class="sep">›</span><span class="cur">' + esc(dd ? dd.title : '知识点详情') + '</span>';
        } else html += '<span class="cur">' + esc(S.topic) + '</span>';
      }
    }
    crumbsEl.innerHTML = html;
    crumbsEl.classList.toggle('show', true);
    if (btnBackEl) btnBackEl.style.visibility = S.level === 'overview' ? 'hidden' : 'visible';
    var intro = $('#introBlock');
    if (intro) intro.classList.toggle('faded', S.level !== 'overview');
  }
  function updateStatsBar() {
    if (!S.data) { statsEl.innerHTML = ''; return; }
    var st = S.data.stats || {};
    var docs = st.docs_done != null ? st.docs_done : (st.docs_total != null ? st.docs_total : (st.entries != null ? st.entries : null));
    var topics = st.topics != null ? st.topics : st.topic_count;
    var html = '<span>领域<b>' + (st.domains != null ? st.domains : S.data.domains.length) + '</b></span><span>分支<b>' + (topics != null ? fmt(topics) : '—') + '</b></span><span>知识点<b>' + (st.points != null ? fmt(st.points) : '—') + '</b></span>' + (docs != null ? '<span>原文<b>' + fmt(docs) + '</b>篇</span>' : '');
    statsEl.innerHTML = html;
  }
  function updateEmptyStage() {
    if (!S.data) { emptyStage.hidden = true; return; }
    if (S.level === 'overview') { emptyStage.hidden = true; return; }
    if (S.level === 'domain') {
      var dm = domainByName(S.domain);
      emptyStage.hidden = !(dm && dm.branches.length === 0);
      emptyStage.textContent = '这个领域还没有分支，点右侧「新建分支」或先为文档拆解知识点';
    } else {
      var td = getTopic(S.domain, S.topic);
      emptyStage.hidden = !(td && td.points.length === 0 && !branchOf(domainByName(S.domain), S.topic).b.custom);
      emptyStage.textContent = '这个分支还没有知识点';
    }
  }

  function openOverview() {
    S.level = 'overview'; S.domain = null; S.topic = null; S.pointId = null; S.railTab = 'topics';
    S.hover = null; S.hoverKey = ''; S.railHover = null; S.hoverKey = ''; tooltipEl.hidden = true;
    setHalf(false); resetView(false); renderRail(); updateCrumbs(); updateEmptyStage(); S.needDraw = true;
  }
  function enterDomain(name) {
    var dm = domainByName(name);
    if (!dm) { toast('领域「' + name + '」不存在', true); return; }
    S.level = 'domain'; S.domain = name; S.topic = null; S.pointId = null; S.railTab = 'branches';
    S.hover = null; S.hoverKey = ''; S.railHover = null; tooltipEl.hidden = true;
    setHalf(false); resetView(true); renderRail(); updateCrumbs(); updateEmptyStage(); S.needDraw = true;
  }
  function fetchTopic(domain, topic) {
    return api('/api/kt/topic?' + qs({ domain: domain, topic: topic })).then(function (data) {
      S.topicCache[topicKey(domain, topic)] = { data: data, ts: Date.now() };
      return data;
    });
  }
  function fetchDetail(pid) {
    return api('/api/kt/points/' + encodeURIComponent(pid)).then(function (data) {
      S.detailCache[String(pid)] = { data: data, ts: Date.now() };
      return data;
    });
  }
  function enterTopic(domain, topic) {
    S.level = 'topic'; S.domain = domain; S.topic = topic; S.pointId = null; S.railTab = 'points';
    S.selected = {}; S.hover = null; S.hoverKey = ''; S.railHover = null; tooltipEl.hidden = true;
    setHalf(true); resetView(true); updateCrumbs(); updateEmptyStage(); S.needDraw = true;
    if (getTopic(domain, topic)) { renderRail(); return Promise.resolve(); }
    pushLoading('正在展开分支「' + topic + '」…');
    return fetchTopic(domain, topic).catch(function (e) { toast('读取分支失败：' + e.message, true); }).then(function () {
      popLoading(); renderRail(); updateEmptyStage(); updateCrumbs(); S.needDraw = true;
    });
  }
  function selectPoint(domain, topic, pid) {
    pid = Number(pid);
    S.level = 'topic'; S.domain = domain; S.topic = topic; S.pointId = pid; S.railTab = 'detail';
    S.hover = null; S.hoverKey = ''; S.railHover = null; tooltipEl.hidden = true;
    setHalf(true); updateCrumbs(); S.needDraw = true;
    var jobs = [];
    if (!getTopic(domain, topic)) jobs.push(fetchTopic(domain, topic));
    if (!getDetail(pid)) jobs.push(fetchDetail(pid));
    if (!jobs.length) { renderRail(); updateEmptyStage(); return Promise.resolve(); }
    pushLoading('正在读取知识点…');
    return Promise.all(jobs).catch(function (e) { toast('读取知识点失败：' + e.message, true); }).then(function () {
      popLoading(); renderRail(); updateEmptyStage(); updateCrumbs(); S.needDraw = true;
    });
  }
  function backToPoints() {
    S.pointId = null; S.railTab = 'points'; updateCrumbs(); renderRail(); updateEmptyStage(); S.needDraw = true;
  }
  function goUp() {
    if (S.level === 'overview') return;
    if (S.level === 'domain') { openOverview(); return; }
    if (S.pointId || S.railTab === 'detail') { backToPoints(); return; }
    enterDomain(S.domain);
  }

  // ------------------------------------------------------------ 外观/开关
  function syncAutoUI() {
    btnAuto.classList.toggle('paused', !S.auto);
    btnAuto.setAttribute('aria-pressed', S.auto ? 'true' : 'false');
    autoIcon.textContent = S.auto ? '❚❚' : '▶';
    autoLabel.textContent = S.auto ? '自动旋转中' : '已暂停';
  }
  function setAuto(on) { S.auto = !!on; syncAutoUI(); S.needDraw = true; }
  function syncDirUI() { btnDir.textContent = S.dir > 0 ? '↻ 顺时针' : '↺ 逆时针'; }
  function zoomBy(f) {
    var nz = clamp(S.zoom * f, 0.7, 2.3);
    if (nz === S.zoom) return;
    S.zoom = nz; zoomLabel.textContent = Math.round(S.zoom * 100) + '%'; S.needDraw = true;
    if (!S.hover) cv.style.cursor = S.zoom > 1.01 ? 'grab' : 'default';
  }

  // ------------------------------------------------------------ 画布事件
  function localXY(e) { var r = cv.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; }
  cv.addEventListener('pointerdown', function (e) {
    if (e.button !== 0 && e.pointerType === 'mouse') return;
    var p = localXY(e); S.mx = p.x; S.my = p.y;
    S.drag = { x: p.x, y: p.y, panX: S.panX, panY: S.panY, moved: false, id: e.pointerId };
    try { cv.setPointerCapture(e.pointerId); } catch (err) {}
    cv.style.cursor = 'grabbing'; tooltipEl.hidden = true;
    e.preventDefault();
  });
  cv.addEventListener('pointermove', function (e) {
    var p = localXY(e); S.mx = p.x; S.my = p.y;
    if (S.drag && S.drag.id === e.pointerId) {
      var dx = p.x - S.drag.x, dy = p.y - S.drag.y;
      if (!S.drag.moved && Math.hypot(dx, dy) > 5) S.drag.moved = true;
      if (S.drag.moved) { S.panX = S.drag.panX + dx; S.panY = S.drag.panY + dy; S.needDraw = true; return; }
    }
    if (e.pointerType === 'mouse' && !S.modalOpen) setHover(hitTest(p.x, p.y));
    if (S.hover) renderTooltip();
  });
  function endDrag(e) {
    if (!S.drag || S.drag.id !== e.pointerId) return;
    var d = S.drag, p = localXY(e); S.drag = null;
    try { cv.releasePointerCapture(e.pointerId); } catch (err) {}
    cv.style.cursor = S.hover ? 'pointer' : (S.zoom > 1.01 ? 'grab' : 'default');
    if (d.moved) { S.needDraw = true; return; }
    if (S.modalOpen) return;
    var h = hitTest(p.x, p.y);
    handleHit(h);
  }
  cv.addEventListener('pointerup', endDrag);
  cv.addEventListener('pointercancel', function (e) { if (S.drag && S.drag.id === e.pointerId) { S.drag = null; cv.style.cursor = 'default'; } });
  cv.addEventListener('pointerleave', function () { if (!S.drag) { setHover(null); tooltipEl.hidden = true; } });
  cv.addEventListener('dblclick', function () { resetView(false); zoomLabel.textContent = '100%'; });
  cv.addEventListener('wheel', function (e) {
    e.preventDefault();
    var factor = Math.exp(-e.deltaY * 0.0013);
    zoomBy(factor);
  }, { passive: false });

  function handleHit(h) {
    if (!h) return;
    if (h.type === 'domain') { enterDomain(h.domain); return; }
    if (h.type === 'branch') { enterTopic(S.domain, h.b.topic); return; }
    if (h.type === 'point') { selectPoint(S.domain, S.topic, h.p.id); return; }
    if (h.type === 'pill') {
      if (S.level === 'overview') return;
      if (h.pill.dm.domain === S.domain) { if (S.level === 'topic') enterDomain(S.domain); return; }
      enterDomain(h.pill.dm.domain); return;
    }
    if (h.type === 'plus') { openBranchModal('new'); return; }
    if (h.type === 'hub') { goUp(); return; }
  }

  // ------------------------------------------------------------ 侧栏
  function swatchHTML(color, cls) { return '<span class="swatch ' + (cls || '') + '" style="background:' + esc(color) + '"></span>'; }
  function railShell(opt) {
    return '<div class="rail-inner">' +
      '<div class="rail-head">' +
      '<div class="rail-eyebrow">' + opt.eyebrow + '</div>' +
      '<h2 class="rail-title' + (opt.small ? ' small' : '') + '">' + esc(opt.title) + '</h2>' +
      (opt.sub ? '<p class="rail-sub">' + opt.sub + '</p>' : '') +
      (opt.actions ? '<div class="rail-actions">' + opt.actions + '</div>' : '') +
      '</div>' +
      (opt.tabs || '') +
      '<div class="rail-scroll" id="railScroll">' + opt.body + '</div>' +
      '</div>';
  }
  function tabHTML(level, key, label, count, active) {
    return '<button type="button" class="tab' + (active ? ' active' : '') + '" data-act="tab" data-tab="' + key + '">' + esc(label) + (count != null ? ' <span class="tab-n">' + fmt(count) + '</span>' : '') + '</button>';
  }
  function guideCardHTML() {
    return '<div class="guide-card"><div style="font-family:var(--serif);font-size:14px;font-weight:700;color:#3a2c1d;letter-spacing:.03em">从一个领域开始，一层层点进去</div>' +
      '<div class="steps">' +
      '<div class="step"><b>1</b><span>转动轮盘，悬停看概览，<em>点领域</em>展开分支</span></div>' +
      '<div class="step"><b>2</b><span>点分支扇区，<em>看这个分支下的知识点</em></span></div>' +
      '<div class="step"><b>3</b><span>点一个知识点，<em>看它的主张、证据与原句</em></span></div>' +
      '<div class="step"><b>4</b><span>在详情里看<em>主题整体脉络</em>与<em>原文范围</em>，再开原文看高亮</span></div>' +
      '</div></div>';
  }

  function railOverview() {
    var doms = S.data.domains, st = S.data.stats || {};
    var topics = st.topics != null ? st.topics : st.topic_count;
    var sub = fmt(doms.length) + ' 个领域 · ' + (topics != null ? fmt(topics) : '—') + ' 个分支 · ' + (st.points != null ? fmt(st.points) : '—') + ' 个知识点';
    var rows = doms.map(function (d, i) {
      var col = domainColor(d, i);
      var top = d.branches.filter(function (b) { return b.point_count > 0; }).slice(0, 2).map(function (b) { return b.topic; }).join(' / ');
      return '<button type="button" class="row" data-act="enter-domain" data-domain="' + esc(d.domain) + '" data-bidx="d:' + i + '">' +
        swatchHTML(col) +
        '<span class="row-main"><span class="row-name">' + esc(d.domain) + '</span><span class="row-sub">' + fmt(d.topic_count) + ' 个分支' + (top ? ' · ' + esc(top) : '') + '</span></span>' +
        '<span class="row-count">' + fmt(d.point_count) + '</span><span class="chev">›</span></button>';
    }).join('');
    var body = guideCardHTML() +
      '<div class="sec-title no-line">按领域浏览 <span class="n">按知识点数量排序</span></div>' +
      '<div class="row-list" data-hover-kind="domain">' + rows + '</div>' +
      '<div class="fineprint">领域弧带里的细梳线 = 该领域的分支。领域之间的虚线 = 跨领域关联（共享标签 / 同源文章共现，权重为启发式强度，不是因果结论）。点击弧带即可进入。</div>' +
      '<div class="rail-actions" style="margin-top:14px"><button type="button" class="btn sm ghost" data-act="refresh">↻ 刷新图谱</button><button type="button" class="btn sm ghost" data-act="search">搜索知识点（F）</button></div>';
    return railShell({ eyebrow: '<span class="dot" style="background:#a51c30"></span>知识总览', title: '全部知识', sub: sub, body: body });
  }

  function railDomain() {
    var dm = domainByName(S.domain);
    if (!dm) { return railShell({ eyebrow: '领域', title: '领域不存在', body: '<div class="rail-empty">请返回总览。</div>' }); }
    var col = domainColor(dm);
    var sub = fmt(dm.point_count) + ' 个知识点 · ' + fmt(dm.topic_count) + ' 个分支';
    var tabs = '<div class="tabs">' + tabHTML('domain', 'branches', '分支', dm.branches.length, S.railTab === 'branches') + tabHTML('domain', 'links', '领域关联', (dm.links || []).length, S.railTab === 'links') + '</div>';
    var body;
    if (S.railTab === 'links') {
      var dls = (S.data.domain_links || []).filter(function (l) { return l.a === dm.domain || l.b === dm.domain; }).sort(function (a, b) { return b.w - a.w; });
      body = '<div class="sec-title no-line">跨领域关联 <span class="n">' + dls.length + ' 条 · 按强度排序</span></div>';
      if (!dls.length) body += '<div class="rail-empty">这个领域暂时没有跨领域关联。</div>';
      else body += '<div class="link-list">' + dls.slice(0, 16).map(function (l) {
        var other = l.a === dm.domain ? l.b : l.a; var od = domainByName(other);
        return '<button type="button" class="link-row" data-act="enter-domain" data-domain="' + esc(other) + '"><span class="ldot" style="background:' + (od ? domainColor(od) : '#6b5340') + '"></span><span class="lm"><span class="lt">' + esc(other) + '</span><span class="ls">共享标签 ' + l.tag + ' · 同源文章 ' + l.doc + ' 篇' + (l.link ? ' · 显式关联 ' + l.link : '') + ' · 强度 ' + l.w + '</span></span><span class="go">›</span></button>';
      }).join('') + '</div>';
      var bl = (dm.links || []).slice().sort(function (a, b) { return b.w - a.w; }).slice(0, 12);
      body += '<div class="sec-title no-line">领域内分支共现 <span class="n">' + (dm.links || []).length + ' 对 · Top 12</span></div>';
      if (!bl.length) body += '<div class="rail-empty">暂无分支共现。</div>';
      else body += '<div class="link-list">' + bl.map(function (l) {
        return '<button type="button" class="link-row" data-act="enter-topic" data-topic="' + esc(l.a) + '"><span class="ldot" style="background:' + esc(col) + '"></span><span class="lm"><span class="lt">' + esc(l.a) + ' ↔ ' + esc(l.b) + '</span><span class="ls">共现强度 ' + l.w + ' · 点击进入左侧分支</span></span><span class="go">›</span></button>';
      }).join('') + '</div>';
      body += '<div class="fineprint">强度 = 共享标签（min 计数，单标签封顶 4）+ 同一篇原文两分支共现 ×2。用来启发选题组合，不代表语义等价或因果。</div>';
      return railShell({ eyebrow: swatchHTML(col) + esc(dm.domain), title: dm.domain, sub: sub, actions: '<button type="button" class="btn sm ghost" data-act="overview">← 返回总览</button>', tabs: tabs, body: body });
    }
    // 分支列表
    if (!dm.branches.length) body = '<div class="rail-empty"><div class="big">这个领域还没有分支</div>点上方「新建分支」创建第一个分支；<br>也可以从其他分支勾选知识点后移到这里。</div>';
    else {
      body = '<div class="row-list" data-hover-kind="branch">' + dm.branches.map(function (b, i) {
        var bc = branchColor(dm, b, i);
        var tags = (b.tags || []).filter(function (t) { return t && t !== b.topic; }).slice(0, 3).join(' · ');
        return '<button type="button" class="row" data-act="enter-topic" data-topic="' + esc(b.topic) + '" data-bidx="' + i + '">' +
          swatchHTML(bc) +
          '<span class="row-main"><span class="row-name">' + esc(b.topic) + (b.custom ? '<span class="mini-tag">自定义</span>' : '') + '</span><span class="row-sub">' + (tags ? esc(tags) : (b.point_count ? '点击查看知识点' : '空分支 · 可从其他分支移入')) + '</span></span>' +
          '<span class="row-count">' + fmt(b.point_count) + '</span><span class="chev">›</span></button>';
      }).join('') + '</div>' + '<div class="fineprint">颜色是分支在轮盘上的色带；点击任一行进入该分支的知识点列表与主题脉络。</div>';
    }
    var actions = '<button type="button" class="btn sm" data-act="new-branch"><span class="plus">＋</span>新建分支</button><button type="button" class="btn sm ghost" data-act="overview">← 总览</button>';
    return railShell({ eyebrow: swatchHTML(col) + esc(dm.domain), title: dm.domain, sub: sub, actions: actions, tabs: tabs, body: body });
  }

  function formatSynth(s) {
    if (s == null || s === '') return '';
    if (typeof s === 'string') {
      var p = parseJSON(s, null);
      if (p !== null && p !== s) return formatSynth(p);
      return s;
    }
    if (Array.isArray(s)) return s.map(function (x) { return typeof x === 'string' ? x : formatSynth(x); }).join('\n');
    if (typeof s === 'object') {
      var keys = ['overview', 'summary', 'thesis', 'core', 'consensus', 'kernel', 'main', 'text', 'content'];
      for (var i = 0; i < keys.length; i++) if (typeof s[keys[i]] === 'string' && s[keys[i]]) return s[keys[i]];
      return Object.keys(s).map(function (k) {
        var v = s[k];
        if (typeof v === 'string' || typeof v === 'number') return k + '：' + v;
        if (Array.isArray(v)) return k + '：\n' + v.map(function (x) { return '· ' + (typeof x === 'string' ? x : JSON.stringify(x)); }).join('\n');
        return k + '：' + JSON.stringify(v);
      }).join('\n\n');
    }
    return String(s);
  }

  function railTopic() {
    var dm = domainByName(S.domain);
    if (!dm) return railShell({ eyebrow: '分支', title: '领域不存在', body: '<div class="rail-empty">请返回总览。</div>' });
    var br = branchOf(dm, S.topic);
    var col = branchOf ? (br ? branchColor(dm, br.b, br.i) : '#6b5340') : '#6b5340';
    var td = getTopic(S.domain, S.topic);
    if (!td) {
      return railShell({ eyebrow: swatchHTML(col) + esc(S.domain), title: S.topic || '分支', sub: '正在读取…', actions: '<button type="button" class="btn sm ghost" data-act="domain">← 返回领域</button>', body: '<div class="rail-empty"><span class="spin" style="display:inline-block;vertical-align:middle;margin-right:6px"></span>正在载入这个分支的知识点…</div>' });
    }
    // 知识点详情
    if (S.pointId && S.railTab === 'detail') {
      var det = getDetail(S.pointId);
      if (!det) {
        return railShell({ eyebrow: swatchHTML(col) + esc(S.domain) + ' › ' + esc(S.topic), title: '读取中…', actions: '<button type="button" class="btn sm ghost" data-act="back-points">← 返回列表</button>', body: '<div class="rail-empty">正在读取知识点…</div>' });
      }
      return railPointDetail(dm, td, det, col);
    }
    var tabs = '<div class="tabs">' +
      tabHTML('topic', 'points', '知识点', td.points.length, S.railTab === 'points') +
      tabHTML('topic', 'synth', '主题脉络', null, S.railTab === 'synth') +
      tabHTML('topic', 'sources', '原文范围', td.sources.length, S.railTab === 'sources') + '</div>';
    var actions = '<button type="button" class="btn sm" data-act="new-branch"><span class="plus">＋</span>新建分支</button>' +
      '<button type="button" class="btn sm ghost" data-act="edit-branch">✎ 重命名 / 改色</button>' +
      '<button type="button" class="btn sm ghost" data-act="move-topic">⇄ 整支移动</button>';
    var sub = fmt(td.points.length) + ' 个知识点 · ' + fmt(td.sources.length) + ' 篇原文' + (td.synth_updated_at ? ' · 脉络更新 ' + esc(String(td.synth_updated_at).slice(0, 10)) : '');
    var body = '';
    if (S.railTab === 'synth') body = topicSynthHTML(dm, td, col);
    else if (S.railTab === 'sources') body = topicSourcesHTML(td, col);
    else body = topicPointsHTML(dm, td, br, col);
    return railShell({ eyebrow: swatchHTML(col) + esc(S.domain) + ' <span style="color:rgba(120,100,70,.45);letter-spacing:0">›</span> 分支', title: S.topic, sub: sub, actions: actions, tabs: tabs, body: body });
  }

  function topicPointsHTML(dm, td, br, col) {
    var pts = td.points || [];
    var syn = formatSynth(td.synthesis);
    var body = '';
    if (syn) body += '<details class="synth-card"><summary>这个分支的共同内核（主题脉络）</summary><div class="synth-x">' + esc(syn) + '</div><div style="margin-top:8px"><button type="button" class="btn sm" data-act="tab" data-tab="synth">看完整脉络与发散问题 →</button></div></details>';
    if (!pts.length) {
      body += '<div class="rail-empty"><div class="big">这个分支还没有知识点</div>' +
        (br && br.b.custom ? '空分支已建好：从其他分支勾选知识点，用「移动到…」把它放到这里；也可以重命名、改色或删除它。' : '回到领域里，从其他分支勾选后可以整组移动到这里。') + '</div>' +
        '<div class="rail-actions" style="justify-content:center"><button type="button" class="btn sm" data-act="edit-branch">✎ 重命名 / 改色</button>' + (br && br.b.custom ? '<button type="button" class="btn sm danger" data-act="delete-branch">删除空分支</button>' : '') + '</div>';
      return body;
    }
    var selCount = Object.keys(S.selected).length;
    body += '<div class="list-tools"><label class="chk-all"><input type="checkbox" id="chkAll"> 全选</label><span class="spacer"></span><span id="selCount" style="font-size:11.5px;color:var(--muted)">' + (selCount ? '已选 ' + selCount + ' 项' : '勾选知识点可移动') + '</span><button type="button" class="btn sm" id="btnMoveSel" data-act="move-selected"' + (selCount ? '' : ' disabled') + '>移动到…</button></div>';
    body += '<div class="row-list" id="pointList">' + pts.map(function (p) {
      var sel = !!S.selected[String(p.id)];
      var act = S.pointId != null && Number(S.pointId) === Number(p.id);
      var tags = asList(p.tags).filter(function (t) { return t && t !== p.topic; }).slice(0, 2);
      return '<div class="point-row' + (act ? ' active' : '') + '" data-pid="' + p.id + '" data-bidx="' + p.id + '">' +
        '<input type="checkbox" class="pt-check" data-pid="' + p.id + '"' + (sel ? ' checked' : '') + ' aria-label="选择知识点">' +
        '<button type="button" class="pt-main" data-act="select-point" data-domain="' + esc(dm.domain) + '" data-topic="' + esc(S.topic) + '" data-pid="' + p.id + '">' +
        '<span class="pt-title">' + esc(p.title) + '</span>' +
        '<span class="pt-sub">' + esc(p.thesis || '') + '</span>' +
        '<span class="pt-badges"><span>重要度 ' + esc(p.importance) + '</span><span>' + fmt(p.source_count) + ' 篇来源</span>' + tags.map(function (t) { return '<span>#' + esc(t) + '</span>'; }).join('') + '</span>' +
        '</button></div>';
    }).join('') + '</div>';
    body += '<div class="fineprint">点击知识点查看它的主张、证据和原文脉络；勾选后可以整组移动到其他分支或领域（包括新建的分支）。</div>';
    return body;
  }

  function topicSynthHTML(dm, td, col) {
    var syn = formatSynth(td.synthesis);
    var qlist = asList(td.synth_questions);
    var body = '';
    if (!syn) {
      body += '<div class="rail-empty"><div class="big">这个分支还没有主题脉络</div>主题脉络是在「知构」里由同一主题下的多条知识点综合出的共同内核与发散问题。<br>先看知识点列表，或在知构中为这个分支生成脉络后回来刷新。</div>';
    } else {
      body += '<div class="synth-card" style="background:linear-gradient(150deg,#fbf5e6,#f4ecd9);border-color:rgba(185,138,60,.28)"><div class="synth-t">共同内核 · 主题脉络</div><div class="synth-x" style="font-size:13px;line-height:1.9;color:var(--ink)">' + esc(syn) + '</div></div>';
      if (qlist.length) {
        body += '<div class="sec-title no-line">可继续发散的问题 <span class="n">' + qlist.length + ' 个 · 可拿去组合选题</span></div>';
        body += '<div style="display:flex;flex-direction:column;gap:6px">' + qlist.map(function (q, i) {
          return '<div class="evidence-card" style="margin-bottom:0;padding:8px 10px;font-size:12.5px;line-height:1.7"><span style="font-family:var(--serif);color:var(--crimson);font-weight:700;margin-right:6px">' + (i + 1) + '</span>' + esc(typeof q === 'string' ? q : JSON.stringify(q)) + '</div>';
        }).join('') + '</div>';
      }
    }
    body += '<div class="sec-title no-line">这个分支的覆盖范围</div>' +
      '<div class="target-preview">' + fmt(td.points.length) + ' 个知识点 · ' + fmt(td.sources.length) + ' 篇原文<br><span style="color:var(--muted);font-size:11.5px">主题脉络是把这些分散知识点融合后的整体理解；点开原文可以逐篇看到知识点的出处与整篇文章。</span></div>' +
      '<div class="rail-actions"><button type="button" class="btn sm" data-act="tab" data-tab="sources">查看原文范围（' + td.sources.length + '）→</button><button type="button" class="btn sm ghost" data-act="tab" data-tab="points">看知识点列表 →</button></div>' +
      (td.synth_updated_at ? '<div class="fineprint">脉络生成于 ' + esc(String(td.synth_updated_at).slice(0, 16).replace('T', ' ')) + '。生成器只读这个分支下的知识点；新增或移动知识点后建议重新生成。</div>' : '');
    return body;
  }

  function topicSourcesHTML(td, col) {
    if (!td.sources || !td.sources.length) return '<div class="rail-empty"><div class="big">还没有原文来源</div>这个分支下的知识点暂无来源文章。</div>';
    var html = '<div class="sec-title no-line">原文范围 <span class="n">' + td.sources.length + ' 篇 · 点击阅读全文</span></div><div class="link-list">';
    td.sources.forEach(function (s) {
      html += '<button type="button" class="link-row" data-act="open-original" data-eid="' + s.entry_id + '"><span class="ldot" style="background:' + esc(col) + '"></span><span class="lm"><span class="lt">' + esc(s.title) + '</span><span class="ls">' + esc(s.category_name || '未分类') + ' · ' + fmt(s.word_count) + ' 字</span></span><span class="go">阅读 →</span></button>';
    });
    html += '</div><div class="fineprint">这 ' + td.sources.length + ' 篇原文是这个分支所有知识点的来源。排序按原文编号，点击可在阅读层打开整篇原文。</div>';
    return html;
  }

  // ------------------------------------------------------------ 知识点详情
  var bodyHeadRe = /^[\s\d一二三四五六七八九十、.．)）:：]+$/;
  function bodyHTML(body) {
    if (!body) return '<div class="rail-empty" style="padding:10px 0">暂无展开论述。</div>';
    var paras = String(body).split(/\n\s*\n/).map(function (p) { return p.trim(); }).filter(Boolean);
    return paras.map(function (p) {
      var isHead = p.length <= 26 && !/[。！？!?；;，,]$/.test(p) && p.indexOf('\n') < 0;
      if (isHead) return '<div class="sec-title" style="margin:13px 0 4px;color:#7a5b33;font-family:var(--serif);font-size:13px;letter-spacing:.04em">' + esc(p) + '</div>';
      return '<p class="prose">' + esc(p) + '</p>';
    }).join('');
  }

  function railPointDetail(dm, td, det, col) {
    var p = det.point || det;
    var dcol = domainColor(dm);
    var tags = asList(p.tags);
    var related = asList(p.related);
    var siblings = asList(p.siblings);
    var docKnow = asList(p.doc_knowledge);
    var sources = asList(p.sources);
    var readings = asList(p.readings);
    var syn = formatSynth(p.topic_synthesis);
    var qs = asList(p.topic_questions);

    var body = '';
    // 1 主张 + 元信息
    body += '<p class="kp-thesis">' + esc(p.thesis || '') + '</p>';
    if (tags.length) body += '<div class="tags">' + tags.map(function (t) { return '<span class="tag">#' + esc(t) + '</span>'; }).join('') + '</div>';
    body += '<div class="kp-meta"><span class="pill">重要度 <b>' + esc(p.importance) + '</b></span><span class="pill">来源 <b>' + fmt(p.source_count) + '</b> 篇</span><span class="pill">本分支共 <b>' + fmt(p.topic_point_count || td.points.length) + '</b> 个知识点</span></div>';

    // 2 正文（这条知识点自己写出来的那段话，优先展示）
    var mainText = String(p.body || '').trim();
    if (!mainText && p.evidence) mainText = String(p.evidence).trim();
    if (!mainText) {
      var firstRead = readings.find(function (r) { return r && r.found; });
      if (firstRead) mainText = String(firstRead.hit || '').trim();
    }
    body += '<div class="sub-block"><h4>正文</h4>' + bodyHTML(mainText) + '</div>';

    // 3 证据与原文定位
    body += '<div class="sub-block"><h4>证据与原文片段 <span class="n">' + sources.length + ' 篇来源 · 定位到原句</span></h4>';
    if (!sources.length) {
      body += '<p class="fineprint">暂无来源文章。' + (p.evidence ? '证据摘录：' + esc(p.evidence) : '') + '</p>';
    } else {
      sources.forEach(function (s) {
        var rd = s.reading;
        var isFound = rd && rd.found;
        var excerpt = '';
        if (isFound) excerpt = '<div class="ev-read"><span class="ell">…' + esc(rd.before || '') + '</span><mark>' + esc(rd.hit || '') + '</mark><span class="ell">' + esc(rd.after || '') + '…</span></div>';
        body += '<div class="evidence-card">' +
          '<div class="ev-title"><span class="doc-ico">文</span><span>' + esc(s.title) + '</span></div>' +
          (s.quote ? '<div class="ev-quote">「' + esc(s.quote) + '」</div>' : '') +
          excerpt +
          '<div class="ev-foot">' +
          (isFound ? '<span class="match ' + (rd.method === 'fuzzy' ? 'fuzzy' : 'exact') + '">' + (rd.method === 'fuzzy' ? '原文近似命中 · ' + Math.round((rd.score || 0) * 100) + '%' : '原文精确命中') + '</span>' : '<span class="match none">' + (s.quote ? '偏离开头，打开原文可逐字查找' : '无引文') + '</span>') +
          '<button type="button" class="btn sm primary" data-act="open-original" data-eid="' + s.entry_id + '" data-quote="' + esc(s.quote || '') + '" data-found="' + (isFound ? '1' : '') + '">阅读原文并高亮 →</button>' +
          (s.quote ? '<button type="button" class="btn sm ghost" data-act="copy-quote" data-quote="' + esc(s.quote) + '">复制引文</button>' : '') +
          '</div></div>';
      });
      if (readings.length) body += '<button type="button" class="btn sm" data-act="open-first-reading">直接读原文第 1 处命中（' + readings.length + ' 篇命中）→</button>';
    }
    body += '</div>';

    // 3 主题脉络（默认收起，需要时再展开，不抢正文的位置）
    if (syn || qs.length) {
      body += '<details class="more synth-fold"><summary>主题脉络 · 这个分支的共同内核' + (qs.length ? ' ＋ ' + qs.length + ' 个发散问题' : '') + '</summary><div class="more-body">';
      if (syn) body += '<div class="synth-x" style="font-size:12.5px;line-height:1.85;color:var(--ink2)">' + esc(syn) + '</div>';
      if (qs.length) body += qs.map(function (q, i) {
        return '<div style="font-size:12.3px;line-height:1.75;color:var(--ink2);padding:5px 0;border-bottom:1px dashed rgba(120,95,60,.1)"><b style="color:var(--crimson);font-family:var(--serif);margin-right:5px">' + (i + 1) + '.</b>' + esc(typeof q === 'string' ? q : JSON.stringify(q)) + '</div>';
      }).join('');
      body += '</div></details>';
    }

    // 5 原文范围与出处
    body += '<div class="sub-block"><h4>原文范围 <span class="n">' + fmt(sources.length) + ' 篇 · 出自整篇</span></h4><div class="link-list">';
    sources.forEach(function (s) {
      body += '<button type="button" class="link-row" data-act="open-original" data-eid="' + s.entry_id + '" data-quote="' + esc(s.quote || '') + '" data-found="' + (s.reading && s.reading.found ? '1' : '') + '"><span class="ldot" style="background:' + esc(dcol) + '"></span><span class="lm"><span class="lt">' + esc(s.title) + '</span><span class="ls">' + esc(s.category_name || '未分类') + ' · ' + fmt(s.word_count) + ' 字 · 点击打开全文高亮</span></span><span class="go">阅读 →</span></button>';
    });
    body += '</div></div>';

    // 同分支其他知识点
    if (siblings.length) {
      body += '<div class="sub-block"><h4>同一分支的其他知识点 <span class="n">' + fmt((p.topic_point_count || td.points.length) - 1) + ' 个</span></h4><div class="link-list">' + siblings.slice(0, 10).map(function (s) {
        return '<button type="button" class="link-row" data-act="select-point" data-domain="' + esc(p.domain) + '" data-topic="' + esc(p.topic) + '" data-pid="' + s.id + '"><span class="ldot" style="background:' + esc(col) + '"></span><span class="lm"><span class="lt">' + esc(s.title) + '</span><span class="ls">' + esc((s.thesis || '').slice(0, 46)) + (s.thesis && s.thesis.length > 46 ? '…' : '') + '</span></span><span class="go">›</span></button>';
      }).join('') + '</div></div>';
    }

    // 6 跨分支 / 跨领域关联
    if (related.length) {
      body += '<div class="sub-block"><h4>知识串联 <span class="n">跨主题 / 跨领域 · ' + related.length + ' 条</span></h4><div class="link-list">';
      related.forEach(function (r) {
        var rd = domainByName(r.domain);
        var rc = rd ? domainColor(rd) : '#6b5340';
        var cross = r.domain !== p.domain ? ' cross' : '';
        var rel = r.relation ? String(r.relation) : '';
        body += '<button type="button" class="link-row" data-act="select-point" data-domain="' + esc(r.domain) + '" data-topic="' + esc(r.topic) + '" data-pid="' + r.id + '"><span class="ldot" style="background:' + esc(rc) + '"></span><span class="lm"><span class="lt">' + esc(r.title) + '</span><span class="ls"><span class="relation' + cross + '">' + esc(r.domain) + ' · ' + esc(r.topic) + '</span>' + (rel ? '<span class="relation">' + esc(rel) + '</span>' : '') + (r.cross_doc ? '<span class="relation cross">跨文档串联</span>' : '') + '</span></span><span class="go">›</span></button>';
      });
      body += '</div></div>';
    }
    if (docKnow.length) {
      body += '<details class="more"><summary>同一篇原文拆出的其他 ' + docKnow.length + ' 个知识点</summary><div class="more-body link-list">' + docKnow.slice(0, 14).map(function (k) {
        var rd = domainByName(k.domain);
        return '<button type="button" class="link-row" data-act="select-point" data-domain="' + esc(k.domain) + '" data-topic="' + esc(k.topic) + '" data-pid="' + k.id + '"><span class="ldot" style="background:' + esc(rd ? domainColor(rd) : '#6b5340') + '"></span><span class="lm"><span class="lt">' + esc(k.title) + '</span><span class="ls">' + esc(k.domain + ' · ' + k.topic) + '</span></span><span class="go">›</span></button>';
      }).join('') + '</div></details>';
    }
    body += '<div class="fineprint">这一页是知识点的「穿透」：上面是它自己的主张和论据，中间把它带回分支的整体脉络，下面给出它来自的原文、同源知识点和可串联的相关知识。右侧轮盘上高亮的圆点就是当前知识点。</div>';

    return railShell({
      eyebrow: swatchHTML(col) + esc(p.domain || S.domain) + ' <span style="color:rgba(120,100,70,.45);letter-spacing:0">›</span> ' + esc(p.topic || S.topic),
      title: p.title, small: true,
      actions: '<button type="button" class="btn sm ghost" data-act="back-points">← 返回知识点列表</button><button type="button" class="btn sm ghost" data-act="tab" data-tab="synth">主题脉络</button><button type="button" class="btn sm" data-act="tab" data-tab="sources">原文 ' + sources.length + ' 篇</button>',
      body: body
    });
  }

  // ------------------------------------------------------------ 侧栏渲染与事件
  function renderRail() {
    if (!S.data) return;
    var html;
    if (S.level === 'overview') html = railOverview();
    else if (S.level === 'domain') html = railDomain();
    else html = railTopic();
    rail.innerHTML = html;
    var sc = $('#railScroll'); if (sc) sc.scrollTop = 0;
  }

  rail.addEventListener('click', function (e) {
    var t = e.target.closest('[data-act]');
    if (!t) return;
    var act = t.dataset.act;
    if (act === 'enter-domain') { enterDomain(t.dataset.domain); }
    else if (act === 'enter-topic') { var tp = t.dataset.topic; if (tp === S.topic && S.level === 'topic') return; enterTopic(S.domain, tp); }
    else if (act === 'select-point') { selectPoint(t.dataset.domain || S.domain, t.dataset.topic || S.topic, t.dataset.pid); }
    else if (act === 'back-points') { backToPoints(); }
    else if (act === 'tab') {
      var tab = t.dataset.tab;
      if (S.level === 'topic' && tab === 'detail') { S.railTab = 'detail'; }
      else { S.railTab = tab; if (tab !== 'detail' && S.pointId && tab !== 'points') { /* 保留当前选中但在其他页签隐藏详情 */ } }
      renderRail(); updateCrumbs();
    }
    else if (act === 'overview') { openOverview(); }
    else if (act === 'domain') { enterDomain(S.domain); }
    else if (act === 'new-branch') { openBranchModal('create'); }
    else if (act === 'edit-branch') { openBranchModal('edit'); }
    else if (act === 'delete-branch') { deleteBranch(); }
    else if (act === 'move-topic') { openMoveTopicModal(); }
    else if (act === 'move-selected') { openMovePointsModal(); }
    else if (act === 'open-original') {
      var eid = t.dataset.eid, quote = t.dataset.quote || '';
      var reading = null;
      if (t.dataset.found) reading = findReadingFor(eid, quote);
      openOriginal(eid, quote, reading);
    }
    else if (act === 'open-first-reading') { var d = getDetail(S.pointId); var rs = d ? asList(d.readings) : []; if (rs.length) openOriginal(rs[0].entry_id, rs[0].quote || '', rs[0]); }
    else if (act === 'copy-quote') { copyText(t.dataset.quote || ''); }
    else if (act === 'refresh') { refreshData(true); }
    else if (act === 'retry') { init(); }
    else if (act === 'search') { openSearchModal(); }
  });
  rail.addEventListener('change', function (e) {
    var cb = e.target;
    if (cb.id === 'chkAll') {
      var td = getTopic(S.domain, S.topic);
      var pts = td ? td.points : [];
      if (cb.checked) pts.forEach(function (p) { S.selected[String(p.id)] = true; });
      else S.selected = {};
      renderRail();
      return;
    }
    if (cb.classList && cb.classList.contains('pt-check')) {
      if (cb.checked) S.selected[String(cb.dataset.pid)] = true; else delete S.selected[String(cb.dataset.pid)];
      updateSelectionUI();
    }
  });
  function updateSelectionUI() {
    var count = Object.keys(S.selected).length;
    var el = $('#selCount'); if (el) el.textContent = count ? '已选 ' + count + ' 项' : '勾选知识点可移动';
    var btn = $('#btnMoveSel'); if (btn) btn.disabled = !count;
    var all = $('#chkAll'); var td = getTopic(S.domain, S.topic);
    if (all && td) {
      var total = td.points.length;
      all.checked = total > 0 && count >= total;
      all.indeterminate = count > 0 && count < total;
    }
  }
  rail.addEventListener('mouseover', function (e) {
    var r = e.target.closest('[data-bidx]'); if (!r) return;
    var v = r.dataset.bidx || '';
    if (v.indexOf('d:') === 0) { var doms = S.data ? S.data.domains : []; var di = Number(v.slice(2)); if (doms[di]) { S.railHover = { type: 'domain', domain: doms[di].domain }; S.needDraw = true; } }
    else if (S.level === 'domain' && v !== '') { S.railHover = { type: 'branch', idx: Number(v) }; S.needDraw = true; }
    else if (S.level === 'topic') { S.railHover = { type: 'point', pid: Number(v) }; S.needDraw = true; }
  });
  rail.addEventListener('mouseout', function (e) {
    var r = e.target.closest('[data-bidx]'); if (!r) return;
    if (r.contains(e.relatedTarget)) return;
    S.railHover = null; S.needDraw = true;
  });

  function findReadingFor(eid, quote) {
    var det = getDetail(S.pointId); if (!det) return null;
    var rs = asList(det.readings);
    for (var i = 0; i < rs.length; i++) {
      if (String(rs[i].entry_id) === String(eid)) return rs[i];
    }
    return null;
  }

  crumbsEl.addEventListener('click', function (e) {
    var b = e.target.closest('button[data-crumb]'); if (!b) return;
    var c = b.dataset.crumb;
    if (c === 'overview') openOverview();
    else if (c === 'domain') enterDomain(S.domain);
    else if (c === 'topic') backToPoints();
  });

  // ------------------------------------------------------------ 弹窗通用
  function showModal(opt) {
    modalRoot.innerHTML = '<div class="modal-backdrop"><div class="modal ' + (opt.wide ? 'wide ' : '') + (opt.cls || '') + '" role="dialog" aria-modal="true">' +
      '<div class="modal-head"><div class="mh-text"><h3 id="modalTitle">' + esc(opt.title) + '</h3>' + (opt.sub ? '<p id="modalSub">' + esc(opt.sub) + '</p>' : '<p id="modalSub" hidden></p>') + '</div><button type="button" class="modal-x" data-close title="关闭">×</button></div>' +
      '<div class="modal-body" id="modalBody">' + opt.body + '</div>' +
      (opt.foot ? '<div class="modal-foot">' + opt.foot + '</div>' : '') +
      '</div></div>';
    S.modalOpen = true; S.needDraw = true; tooltipEl.hidden = true;
  }
  function closeModal() { modalRoot.innerHTML = ''; S.modalOpen = false; S.needDraw = true; S.hover = null; S.hoverKey = ''; }
  modalRoot.addEventListener('mousedown', function (e) {
    if (e.target.classList && e.target.classList.contains('modal-backdrop')) closeModal();
  });
  modalRoot.addEventListener('click', function (e) {
    if (e.target.closest('[data-close]')) { closeModal(); }
  });

  function domainOptions(selected) {
    return (S.data.domains || []).map(function (d) {
      return '<option value="' + esc(d.domain) + '"' + (d.domain === selected ? ' selected' : '') + '>' + esc(d.domain) + '（' + fmt(d.point_count) + '）</option>';
    }).join('');
  }
  function branchOptions(domainName, selectedTopic) {
    var dm = domainByName(domainName);
    var arr = dm ? dm.branches : [];
    return arr.map(function (b) {
      return '<option value="' + esc(b.topic) + '"' + (b.topic === selectedTopic ? ' selected' : '') + '>' + esc(b.topic) + '（' + fmt(b.point_count) + '）</option>';
    }).join('') + '<option value="__new__">＋ 新建分支…</option>';
  }
  function swatchesHTML(sel) {
    return '<div class="swatches" id="swatchSet">' + SWATCHES.map(function (c) {
      return '<button type="button" class="swatch-btn' + (c.toLowerCase() === String(sel).toLowerCase() ? ' sel' : '') + '" data-color="' + c + '" style="background:' + c + '" title="' + c + '"></button>';
    }).join('') + '<input type="color" class="color-pick" id="colorPick" value="' + esc(sel) + '" title="自定义颜色"></div>';
  }
  function bindSwatches(root) {
    var current = (root.querySelector('.swatch-btn.sel') || {}).dataset ? root.querySelector('.swatch-btn.sel').dataset.color : (root.querySelector('#colorPick') ? root.querySelector('#colorPick').value : '#6b5340');
    root.addEventListener('click', function (e) {
      var b = e.target.closest('.swatch-btn'); if (!b || !root.contains(b)) return;
      current = b.dataset.color;
      $$('.swatch-btn', root).forEach(function (x) { x.classList.toggle('sel', x === b); });
      var cp = $('#colorPick', root); if (cp) cp.value = current;
    });
    var cp = $('#colorPick', root);
    if (cp) cp.addEventListener('input', function () { current = cp.value; $$('.swatch-btn', root).forEach(function (x) { x.classList.toggle('sel', false); }); });
    return { get: function () { return current; } };
  }

  // ------------------------------------------------------------ 新建/编辑分支
  function openBranchModal(mode) {
    if (!S.data) return;
    var isEdit = mode === 'edit';
    var editDomain = S.domain, editTopic = S.topic;
    var br = isEdit ? branchOf(domainByName(editDomain), editTopic) : null;
    var dm = domainByName(editDomain);
    var curColor = br ? branchColor(dm, br.b, br.i) : '#6b5340';
    var defDomain = S.domain || (S.data.domains[0] && S.data.domains[0].domain) || '';
    var body = (isEdit ? '<div class="target-preview">正在编辑：<b>' + esc(editDomain) + ' · ' + esc(editTopic) + '</b>（' + fmt(br ? br.b.point_count : 0) + ' 个知识点）</div>' : '') +
      '<div class="field" id="fDomainWrap"><label>所属领域</label>' + (isEdit ? '<input type="text" value="' + esc(editDomain) + '" disabled>' : '<select id="fDomain">' + domainOptions(defDomain) + '</select>') + '</div>' +
      '<div class="field"><label>分支名称（最多 24 个字）</label><input type="text" id="fTopic" maxlength="24" placeholder="例如：钩子设计、选题方法、情绪节奏…" value="' + esc(isEdit ? editTopic : '') + '"></div>' +
      '<div class="field"><label>分支颜色（在轮盘上的色带）</label>' + swatchesHTML(curColor) + '</div>' +
      '<div class="form-note">' + (isEdit ? '改名：如果目标领域里已有同名分支，知识点会并入那个分支；颜色只影响轮盘显示。' : '新建的分支先是空的（轮盘上显示为虚线扇区）。建好后，到其他分支勾选知识点，用「移动到…」放进来。') + '</div>' +
      '<div class="form-err" id="fErr"></div>';
    var foot = '<button type="button" class="btn ghost" data-close>取消</button><button type="button" class="btn primary" id="mSubmit">' + (isEdit ? '保存修改' : '创建分支') + '</button>';
    showModal({ title: isEdit ? '编辑分支' : '新建分支', sub: isEdit ? '重命名、改色；空分支可以删除' : '可以在任何领域下建空分支，再把知识点移进来', body: body, foot: foot });
    var sw = bindSwatches($('#modalBody'));
    var submit = $('#mSubmit');
    var errEl = $('#fErr');
    function fail(msg) { errEl.textContent = msg; errEl.classList.add('show'); submit.disabled = false; }
    submit.addEventListener('click', function () {
      errEl.classList.remove('show');
      var topic = ($('#fTopic').value || '').replace(/\s+/g, ' ').trim();
      if (!topic) return fail('请填写分支名称');
      if (topic.length > 24) return fail('分支名称最多 24 个字');
      var color = sw.get();
      var payload, url;
      if (isEdit) { payload = { domain: editDomain, topic: editTopic, new_topic: topic, color: color }; url = '/api/kt/branch/update'; }
      else { var dom = $('#fDomain').value; if (!dom) return fail('请选择领域'); payload = { domain: dom, topic: topic, color: color }; url = '/api/kt/branch/create'; }
      submit.disabled = true;
      var fromTopic = S.level === 'topic';
      api(url, { method: 'POST', body: payload }).then(function () {
        return refreshData(false).then(function () {
          closeModal();
          if (isEdit) {
            dropTopic(editDomain, editTopic);
            if (topic !== editTopic) dropTopic(editDomain, topic);
            if (fromTopic) { enterTopic(editDomain, topic).then(function () { toast('分支已更新'); }); }
            else { renderRail(); }
          } else {
            toast('已创建分支「' + topic + '」');
            // 建完分支直接进入它所在的领域，新分支立刻可见、可移入知识点
            if (S.level === 'domain' && S.domain === payload.domain) { renderRail(); S.needDraw = true; }
            else { enterDomain(payload.domain); }
          }
        });
      }).catch(function (e) { fail(e.message || '操作失败'); });
    });
    var inp = $('#fTopic'); if (inp) setTimeout(function () { inp.focus(); }, 60);
  }

  function deleteBranch() {
    var dm = domainByName(S.domain); var br = branchOf(dm, S.topic); if (!br) return;
    if (br.b.point_count > 0) { toast('只能删除空分支；请先把里面的知识点移走', true); return; }
    showModal({
      title: '删除空分支？', sub: '只能删除没有知识点的分支',
      body: '<div class="target-preview">将删除：<b>' + esc(S.domain) + ' · ' + esc(S.topic) + '</b><br>这个分支现在没有知识点，删除不会影响任何知识内容。</div><div class="form-err show" id="fErr" style="display:none"></div>',
      foot: '<button type="button" class="btn ghost" data-close>先不删</button><button type="button" class="btn danger" id="mSubmit">确认删除</button>'
    });
    $('#mSubmit').addEventListener('click', function () {
      var btn = this; btn.disabled = true;
      api('/api/kt/branch/delete', { method: 'POST', body: { domain: S.domain, topic: S.topic } }).then(function () {
        var dname = S.domain;
        return refreshData(false).then(function () { closeModal(); dropTopic(dname, S.topic); toast('已删除空分支'); enterDomain(dname); });
      }).catch(function (e) { var el = $('#fErr'); if (el) { el.textContent = e.message; el.style.display = 'block'; } btn.disabled = false; });
    });
  }

  // ------------------------------------------------------------ 移动知识点 / 整支
  function openMovePointsModal() {
    var ids = Object.keys(S.selected).map(Number);
    if (!ids.length) return;
    var td = getTopic(S.domain, S.topic);
    var titles = td ? td.points.filter(function (p) { return ids.indexOf(Number(p.id)) >= 0; }).slice(0, 4).map(function (p) { return '「' + p.title + '」'; }).join('、') : '';
    var defDom = S.domain, defTopic = '__keep__';
    var body = '<div class="target-preview">已选 <b>' + ids.length + '</b> 个知识点' + (titles ? '：' + esc(titles) + (ids.length > 4 ? ' 等' : '') : '') + '</div>' +
      '<div class="field-row"><div class="field"><label>目标领域</label><select id="tDomain">' + domainOptions(defDom) + '</select></div>' +
      '<div class="field"><label>目标分支</label><select id="tTopic">' + branchOptions(defDom, defDom === S.domain ? S.topic : '') + '</select></div></div>' +
      '<div class="new-branch-fields" id="newFields"><div class="field"><label>新分支名称（最多 24 字）</label><input type="text" id="nTopic" maxlength="24" placeholder="给新分支起个名字"></div><div class="field" style="margin-bottom:0"><label>新分支颜色</label>' + swatchesHTML('#6b5340') + '</div></div>' +
      '<div class="form-note">移动会改变知识点的归属：原分支 / 原领域的计数会减少，目标分支增加。主题脉络在归属变化后需要重新生成。</div><div class="form-err" id="fErr"></div>';
    var foot = '<span class="foot-info">当前：' + esc(S.domain) + ' · ' + esc(S.topic) + '</span><button type="button" class="btn ghost" data-close>取消</button><button type="button" class="btn primary" id="mSubmit">移动 ' + ids.length + ' 个知识点</button>';
    showModal({ title: '移动知识点', sub: '把勾选的知识点挂到另一个分支或领域；目标不存在时会自动新建', body: body, foot: foot });
    var sw = bindSwatches($('#newFields'));
    var tDom = $('#tDomain'), tTop = $('#tTopic'), nf = $('#newFields');
    function syncBranches() {
      var d = tDom.value;
      tTop.innerHTML = branchOptions(d, d === S.domain ? S.topic : '');
      nf.classList.toggle('show', tTop.value === '__new__');
    }
    tDom.addEventListener('change', syncBranches);
    tTop.addEventListener('change', function () { nf.classList.toggle('show', tTop.value === '__new__'); });
    nf.classList.toggle('show', tTop.value === '__new__');
    var submit = $('#mSubmit'), errEl = $('#fErr');
    function fail(msg) { errEl.textContent = msg; errEl.classList.add('show'); submit.disabled = false; }
    submit.addEventListener('click', function () {
      errEl.classList.remove('show');
      var td0 = tDom.value, tt0 = tTop.value;
      if (!td0 || !tt0) return fail('请选择目标领域和分支');
      if (td0 === S.domain && tt0 === S.topic) return fail('目标分支和当前分支相同，请选择其他分支');
      var targetTopic = tt0;
      submit.disabled = true;
      var chain = Promise.resolve();
      if (tt0 === '__new__') {
        var nt = ($('#nTopic').value || '').replace(/\s+/g, ' ').trim();
        if (!nt) return fail('请填写新分支名称');
        targetTopic = nt;
        chain = api('/api/kt/branch/create', { method: 'POST', body: { domain: td0, topic: nt, color: sw.get() } });
      }
      var srcDom = S.domain, srcTop = S.topic;
      chain.then(function () {
        return api('/api/kt/point/move', { method: 'POST', body: { ids: ids, target_domain: td0, target_topic: targetTopic } });
      }).then(function () {
        return refreshData(false).then(function () {
          closeModal();
          dropTopic(srcDom, srcTop); dropTopic(td0, targetTopic);
          ids.forEach(function (id) { delete S.detailCache[String(id)]; });
          S.selected = {};
          toast('已移动 ' + ids.length + ' 个知识点到「' + td0 + ' · ' + targetTopic + '」');
          enterTopic(srcDom, srcTop);
        });
      }).catch(function (e) { fail(e.message || '移动失败'); });
    });
  }

  function openMoveTopicModal() {
    var dm = domainByName(S.domain); var br = branchOf(dm, S.topic); if (!br) return;
    var defDom = S.domain;
    var others = (S.data.domains || []).map(function (d) { return d.domain; });
    var defTop = (dm.branches.find(function (b) { return b.topic !== S.topic; }) || {}).topic || '__new__';
    var body = '<div class="target-preview">整支移动：<b>' + esc(S.domain) + ' · ' + esc(S.topic) + '</b><br>' + fmt(br.b.point_count) + ' 个知识点会一起移动。</div>' +
      '<div class="field-row"><div class="field"><label>目标领域</label><select id="tDomain">' + domainOptions(defDom) + '</select></div>' +
      '<div class="field"><label>目标分支</label><select id="tTopic">' + branchOptions(defDom, defTop) + '</select></div></div>' +
      '<div class="new-branch-fields" id="newFields"><div class="field"><label>新分支名称（最多 24 字）</label><input type="text" id="nTopic" maxlength="24" placeholder="给新分支起个名字"></div><div class="field" style="margin-bottom:0"><label>新分支颜色</label>' + swatchesHTML('#6b5340') + '</div></div>' +
      '<div class="form-note">整支移动会把原分支重命名并搬到目标领域；如果目标分支已有同名分支则会合并，合并后目标分支的主题脉络被清除，需要重新生成。原分支会消失。</div><div class="form-err" id="fErr"></div>';
    var foot = '<span class="foot-info">当前：' + esc(S.domain) + ' · ' + esc(S.topic) + '</span><button type="button" class="btn ghost" data-close>取消</button><button type="button" class="btn primary" id="mSubmit">移动整支</button>';
    showModal({ title: '整支移动', sub: '把整个分支连同它的知识点搬到另一个领域或合并到其他分支', body: body, foot: foot });
    var sw = bindSwatches($('#newFields'));
    var tDom = $('#tDomain'), tTop = $('#tTopic'), nf = $('#newFields');
    function syncBranches() {
      var d = tDom.value;
      // 目标领域下的分支（排除当前分支自己）
      var dm2 = domainByName(d);
      var arr = dm2 ? dm2.branches.filter(function (b) { return !(d === S.domain && b.topic === S.topic); }) : [];
      tTop.innerHTML = arr.map(function (b) { return '<option value="' + esc(b.topic) + '">' + esc(b.topic) + '（' + fmt(b.point_count) + '）</option>'; }).join('') + '<option value="__new__">＋ 新建分支…</option>';
      // 不同领域默认合并到当前同名的空/现有分支也可，但默认选新建以免误合并
      if (d !== S.domain) tTop.value = '__new__';
      nf.classList.toggle('show', tTop.value === '__new__');
    }
    tDom.addEventListener('change', syncBranches);
    tTop.addEventListener('change', function () { nf.classList.toggle('show', tTop.value === '__new__'); });
    nf.classList.toggle('show', tTop.value === '__new__');
    var submit = $('#mSubmit'), errEl = $('#fErr');
    function fail(msg) { errEl.textContent = msg; errEl.classList.add('show'); submit.disabled = false; }
    submit.addEventListener('click', function () {
      errEl.classList.remove('show');
      var td0 = tDom.value, tt0 = tTop.value;
      if (!td0 || !tt0) return fail('请选择目标领域和分支');
      var srcDom = S.domain, srcTop = S.topic;
      if (td0 === srcDom && tt0 === srcTop) return fail('目标分支和当前分支相同，请选择其他分支');
      submit.disabled = true;
      var targetTopic = tt0;
      var chain = Promise.resolve();
      if (tt0 === '__new__') {
        var nt = ($('#nTopic').value || '').replace(/\s+/g, ' ').trim();
        if (!nt) return fail('请填写新分支名称');
        targetTopic = nt;
        chain = api('/api/kt/branch/create', { method: 'POST', body: { domain: td0, topic: nt, color: sw.get() } });
      }
      chain.then(function () {
        return api('/api/kt/topic/move', { method: 'POST', body: { domain: srcDom, topic: srcTop, target_domain: td0, target_topic: targetTopic } });
      }).then(function (res) {
        return refreshData(false).then(function () {
          closeModal();
          dropTopic(srcDom, srcTop); dropTopic(td0, targetTopic);
          Object.keys(S.detailCache).forEach(function (k) { delete S.detailCache[k]; });
          toast('已移动整支到「' + td0 + ' · ' + targetTopic + '」');
          if (domainByName(td0)) enterTopic(td0, targetTopic); else openOverview();
        });
      }).catch(function (e) { fail(e.message || '移动失败'); });
    });
  }

  // ------------------------------------------------------------ 搜索
  function hotSuggestions() {
    var count = {};
    (S.data.domains || []).forEach(function (d) {
      (d.branches || []).forEach(function (b) { (b.tags || []).forEach(function (t) { t = String(t); if (t.length >= 2 && t.length <= 8) count[t] = (count[t] || 0) + 1; }); });
    });
    return Object.keys(count).sort(function (a, b) { return count[b] - count[a]; }).slice(0, 12);
  }
  function highlightHTML(text, q) {
    var s = String(text == null ? '' : text);
    if (!q) return esc(s);
    var low = s.toLowerCase(), ql = q.toLowerCase();
    if (low.indexOf(ql) < 0) return esc(s);
    var out = '', i = 0;
    while (true) {
      var idx = low.indexOf(ql, i); if (idx < 0) { out += esc(s.slice(i)); break; }
      out += esc(s.slice(i, idx)) + '<mark>' + esc(s.slice(idx, idx + q.length)) + '</mark>';
      i = idx + q.length;
    }
    return out;
  }
  function openSearchModal() {
    var body = '<div class="search-top"><input id="searchInput" class="search-input" type="search" placeholder="输入关键词，如：共情 / 分镜 / 钩子 / 选题…" autocomplete="off"><button type="button" class="btn primary" id="searchGo">搜索</button></div>' +
      '<div class="search-meta" id="searchMeta"></div><div class="search-results" id="searchResults"><div class="search-empty">输入一个关键词，搜索全部 ' + fmt(S.data.stats && S.data.stats.points) + ' 个知识点的标题、主张与论述。</div></div>' +
      '<div class="search-suggest" id="searchSuggest"></div>';
    showModal({ title: '搜索知识点', sub: '在全部领域 · 分支 · 知识点里查找；点击结果直接跳到轮盘上对应的知识点', body: body, cls: 'search-modal' });
    var inp = $('#searchInput'), meta = $('#searchMeta'), results = $('#searchResults'), suggest = $('#searchSuggest');
    suggest.innerHTML = '<span>试试：</span>' + hotSuggestions().map(function (t) { return '<button type="button" data-q="' + esc(t) + '">' + esc(t) + '</button>'; }).join('');
    suggest.addEventListener('click', function (e) { var b = e.target.closest('button[data-q]'); if (!b) return; inp.value = b.dataset.q; doSearch(b.dataset.q, 0); });
    var deb = null;
    inp.addEventListener('input', function () { if (deb) clearTimeout(deb); deb = setTimeout(function () { doSearch(inp.value.trim(), 0); }, 260); });
    inp.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); if (deb) clearTimeout(deb); doSearch(inp.value.trim(), 0); } });
    $('#searchGo').addEventListener('click', function () { doSearch(inp.value.trim(), 0); });
    results.addEventListener('click', function (e) {
      var b = e.target.closest('[data-pid]'); if (!b) return;
      closeModal();
      selectPoint(b.dataset.domain, b.dataset.topic, b.dataset.pid);
    });
    meta.addEventListener('click', function (e) {
      var b = e.target.closest('[data-more]'); if (!b) return;
      doSearch(S.search.q, S.search.rows.length, true);
    });
    setTimeout(function () { inp.focus(); }, 50);
  }
  function doSearch(q, offset, append) {
    var meta = $('#searchMeta'), results = $('#searchResults'); if (!meta || !results) return;
    offset = offset || 0;
    if (!q) { S.search = { q: '', rows: [], total: 0, busy: false, token: S.search.token + 1 }; $('.search-results', modalRoot).innerHTML = '<div class="search-empty">输入一个关键词，搜索全部知识点的标题、主张与论述。</div>'; meta.innerHTML = ''; return; }
    var token = ++S.search.token;
    S.search.q = q; S.search.busy = true;
    meta.innerHTML = '<span class="spin" style="display:inline-block;vertical-align:middle"></span> 正在检索「' + esc(q) + '」…';
    if (!append) results.innerHTML = '';
    var limit = 24;
    api('/api/kt/search?' + qs({ q: q, limit: limit, offset: offset })).then(function (res) {
      if (token !== S.search.token) return;
      var rows = res.points || [];
      S.search.rows = append ? S.search.rows.concat(rows) : rows;
      S.search.total = res.total != null ? res.total : rows.length; S.search.busy = false;
      var html = '';
      // 结果变化时完全重绘，避免重复
      html = rows.map(function (p) {
        var dm = domainByName(p.domain); var col = dm ? domainColor(dm) : '#6b5340';
        return '<button type="button" class="res-row" data-pid="' + p.id + '" data-domain="' + esc(p.domain) + '" data-topic="' + esc(p.topic) + '">' +
          '<span class="rt">' + highlightHTML(p.title, q) + '</span>' +
          '<span class="rs">' + highlightHTML(p.thesis || '', q) + '</span>' +
          '<span class="rp"><span class="rdot" style="background:' + col + '"></span>' + esc(p.domain) + ' · ' + esc(p.topic) + ' · 重要度 ' + esc(p.importance) + (p.source_count ? ' · ' + fmt(p.source_count) + ' 篇来源' : '') + '</span>' +
          '</button>';
      }).join('');
      if (!append) results.innerHTML = html || '<div class="search-empty">没有找到包含「' + esc(q) + '」的知识点。<br>试试更短的关键词，或换成同义说法。</div>';
      else if (html) results.insertAdjacentHTML('beforeend', html);
      var shown = S.search.rows.length;
      var more = shown < S.search.total ? '<button type="button" class="btn sm ghost" data-more="1">加载更多（还有 ' + (S.search.total - shown) + ' 条）</button>' : '';
      meta.innerHTML = '找到 <b>' + fmt(S.search.total) + '</b> 个相关知识点' + (S.search.total ? '，按相关度排序（已显示 ' + shown + ' 条）' : '') + ' ' + more;
      if (!S.search.total) meta.innerHTML = '没有匹配「' + esc(q) + '」的结果';
    }).catch(function (e) {
      if (token !== S.search.token) return;
      S.search.busy = false; meta.textContent = ''; results.innerHTML = '<div class="search-empty">检索失败：' + esc(e.message) + '<br>请确认本地服务在运行后重试。</div>';
    });
  }

  // ------------------------------------------------------------ 原文阅读层
  function normText(s) {
    var out = [], map = [];
    for (var i = 0; i < s.length; i++) {
      var ch = s[i];
      if (/[\p{L}\p{N}]/u.test(ch)) { out.push(ch.toLowerCase()); map.push(i); }
    }
    return { t: out.join(''), map: map };
  }
  function clientLocate(content, quote) {
    var q = normText(quote || '').t; if (q.length < 4) return null;
    var c = normText(content); var idx = c.t.indexOf(q);
    if (idx >= 0) return { start: c.map[idx], end: c.map[idx + q.length - 1] + 1, method: 'exact', score: 1 };
    // 头部近似（ASR 错字场景）
    var head = q.slice(0, Math.min(24, Math.floor(q.length * 0.6)));
    if (head.length >= 6) {
      var hi = c.t.indexOf(head);
      if (hi >= 0) {
        var endIdx = Math.min(c.t.length - 1, hi + q.length + 12);
        return { start: c.map[hi], end: c.map[endIdx] + 1, method: 'partial', score: 0 };
      }
    }
    return null;
  }
  function openOriginal(entryId, quote, reading) {
    var body = '<div class="orig-meta" id="origMeta"><span class="spin" style="display:inline-block;vertical-align:middle"></span> 正在打开原文…</div><div class="orig-text" id="origText"></div>';
    showModal({ title: '阅读原文', sub: '完整原文 · 知识点引文会在文中高亮', wide: true, cls: 'orig-modal', body: body });
    api('/api/entries/' + encodeURIComponent(entryId)).then(function (e) {
      if (!e) throw new Error('原文不存在');
      var titleEl = $('#modalTitle'), subEl = $('#modalSub'), metaEl = $('#origMeta'), textEl = $('#origText');
      if (!titleEl) return;
      titleEl.textContent = e.title || '阅读原文';
      subEl.hidden = false; subEl.textContent = (e.word_count ? fmt(e.word_count) + ' 字 · ' : '') + '原文编号 ' + (e.id || entryId) + (e.author ? ' · ' + e.author : '') + (e.created_at ? ' · ' + String(e.created_at).slice(0, 10) : '');
      var content = String(e.content || '');
      var span = null;
      if (reading && reading.found) span = { start: reading.start, end: reading.end, method: reading.method === 'fuzzy' ? 'fuzzy' : 'exact', score: reading.score };
      if (!span && quote) span = clientLocate(content, quote);
      var metaHTML = '';
      var html;
      if (span && span.start >= 0 && span.end <= content.length && span.end > span.start) {
        var badge = span.method === 'exact' ? '<span class="match exact">原文定位 · 精确命中</span>' : (span.method === 'fuzzy' ? '<span class="match fuzzy">原文定位 · 近似命中 ' + Math.round((span.score || 0) * 100) + '%</span>' : '<span class="match fuzzy">原文定位 · 按开头近似定位</span>');
        metaHTML = badge + '<span>高亮即本知识点的证据原句</span><button type="button" class="btn sm ghost" id="origCopy">复制引文</button>';
        html = esc(content.slice(0, span.start)) + '<mark>' + esc(content.slice(span.start, span.end)) + '</mark>' + esc(content.slice(span.end));
      } else {
        metaHTML = '<span class="match none">' + (quote ? '未能在这篇原文中定位引文，已展示整篇全文' : '整篇原文') + '</span>' + (quote ? '<button type="button" class="btn sm ghost" id="origCopy">复制引文</button>' : '');
        html = esc(content);
      }
      metaEl.innerHTML = metaHTML;
      textEl.innerHTML = html;
      var cp = $('#origCopy'); if (cp) cp.addEventListener('click', function () { copyText(quote || (textEl.querySelector('mark') ? textEl.querySelector('mark').textContent : '')); });
      if (span && span.start >= 0) {
        var mk = textEl.querySelector('mark');
        if (mk) {
          // 找到 mark 相对容器的位置并滚到视野上三分之一处
          var top = mk.offsetTop;
          textEl.scrollTop = Math.max(0, top - Math.round(textEl.clientHeight * 0.28));
        }
      }
    }).catch(function (err) {
      var metaEl = $('#origMeta'); if (metaEl) { metaEl.className = 'orig-meta'; metaEl.innerHTML = '<span class="match none">原文读取失败：' + esc(err.message || '未知错误') + '</span>'; }
    });
  }
  function copyText(text) {
    if (!text) return;
    function ok() { toast('已复制引文'); }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(ok).catch(function () { fallbackCopy(text) ? ok() : toast('复制失败，请手动选择原文', true); });
    } else if (fallbackCopy(text)) ok(); else toast('复制失败，请手动选择原文', true);
  }
  function fallbackCopy(text) {
    try { var ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.appendChild(ta); ta.select(); var ok = document.execCommand('copy'); document.body.removeChild(ta); return ok; } catch (e) { return false; }
  }

  // ------------------------------------------------------------ 数据加载
  function refreshData(showLoader) {
    if (showLoader) pushLoading('正在刷新知识图谱…');
    return api('/api/kt/orbit').then(function (d) {
      S.data = d; S.dataError = '';
      if (S.level !== 'overview') {
        var dm = domainByName(S.domain);
        if (!dm) { S.level = 'overview'; S.domain = null; S.topic = null; S.pointId = null; S.railTab = 'topics'; }
        else if (S.level === 'topic') {
          var br = branchOf(dm, S.topic);
          if (!br) { S.level = 'domain'; S.topic = null; S.pointId = null; S.railTab = 'branches'; }
        }
      }
      updateStatsBar(); updateCrumbs(); renderRail(); updateEmptyStage(); S.needDraw = true;
      if (showLoader) popLoading();
      return d;
    }).catch(function (e) {
      S.dataError = e.message || '无法读取知识图谱';
      if (showLoader) popLoading();
      throw e;
    });
  }
  function init() {
    resizeCanvas(); syncAutoUI(); updateCrumbs(); updateStatsBar();
    rail.innerHTML = '<div class="rail-inner"><div class="rail-head"><div class="rail-eyebrow">知识总览</div><h2 class="rail-title">全部知识</h2></div><div class="rail-scroll"><div class="rail-empty"><span class="spin" style="display:inline-block;vertical-align:middle;margin-right:7px"></span>正在载入知识图谱…</div></div></div>';
    pushLoading('正在载入知识图谱…');
    refreshData(false).then(function () { popLoading(); draw(); }).catch(function (e) {
      popLoading();
      rail.innerHTML = '<div class="rail-inner"><div class="rail-head"><div class="rail-eyebrow">知识总览</div><h2 class="rail-title">知识图谱没读出来</h2></div><div class="rail-scroll"><div class="rail-empty"><div class="big">无法连接本地知识库</div>' + esc(e.message || '') + '<br>请确认文本知识库正在运行（默认 http://127.0.0.1:8765），然后重试。</div><div class="rail-actions" style="justify-content:center"><button type="button" class="btn primary sm" data-act="retry">重试</button></div></div></div>';
      draw();
    });
  }

  // ------------------------------------------------------------ 动画循环
  var lastT = 0;
  function frame(t) {
    var dt = lastT ? Math.min(64, t - lastT) : 16; lastT = t;
    var need = S.needDraw; S.needDraw = false;
    var live = S.data && S.level !== 'overview' && !S.modalOpen;
    // 连线流动：lineDashOffset 随 S.flow 推进，静止时也在缓慢流动
    if (live) { S.flow += dt / 1000; if (!S.drag) need = true; }
    if (S.auto && live && !S.hover && !S.drag && !S.loading) {
      // 随机变速：每隔 2~5 秒换一个目标角速度，再平滑逼近；偶尔自动换转向
      S.navT += dt;
      if (S.navT > S.navNext) {
        S.navT = 0; S.navNext = 1900 + Math.random() * 3100;
        S.spdTarget = 0.05 + Math.random() * 0.40;
        if (Math.random() < 0.24) { S.dir = -S.dir; syncDirUI(); }
      }
      S.spd += (S.spdTarget - S.spd) * (1 - Math.exp(-dt / 430));
      var base = 0.35 + 1.15 * (S.speed / 100);
      S.rot = (S.rot + S.dir * S.spd * base * dt / 1000) % TAU;
      need = true;
    }
    if (need) { draw(); renderTooltip(); }
    requestAnimationFrame(frame);
  }

  // ------------------------------------------------------------ 控件绑定
  $('#btnZoomIn').addEventListener('click', function () { zoomBy(1.18); });
  $('#btnZoomOut').addEventListener('click', function () { zoomBy(1 / 1.18); });
  $('#btnZoomReset').addEventListener('click', function () { resetView(true); zoomLabel.textContent = '100%'; });
  btnAuto.addEventListener('click', function () { setAuto(!S.auto); });
  speedRange.addEventListener('input', function () { S.speed = Number(speedRange.value); });
  btnDir.addEventListener('click', function () { S.dir = -S.dir; btnDir.textContent = S.dir > 0 ? '↻ 顺时针' : '↺ 逆时针'; });
  $('#btnSearch').addEventListener('click', openSearchModal);
  var btnBackEl = $('#btnBack');
  if (btnBackEl) btnBackEl.addEventListener('click', function () { goUp(); });

  document.addEventListener('keydown', function (e) {
    var tag = (e.target && e.target.tagName) || '';
    var typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
    if (e.key === 'Escape') {
      if (S.modalOpen) { closeModal(); e.preventDefault(); return; }
      if (!typing) { goUp(); e.preventDefault(); }
      return;
    }
    if (typing) return;
    if (S.modalOpen) return;
    if (e.key === 'f' || e.key === 'F') { e.preventDefault(); openSearchModal(); }
    else if (e.key === '+' || e.key === '=') { e.preventDefault(); zoomBy(1.15); }
    else if (e.key === '-' || e.key === '_') { e.preventDefault(); zoomBy(1 / 1.15); }
    else if (e.key === '0') { resetView(true); }
    else if (e.key === 'ArrowLeft') { if (S.level !== 'overview') { S.rot -= 0.06; S.needDraw = true; } }
    else if (e.key === 'ArrowRight') { if (S.level !== 'overview') { S.rot += 0.06; S.needDraw = true; } }
  });

  if (window.ResizeObserver) { new ResizeObserver(function () { resizeCanvas(); }).observe(stage); }
  window.addEventListener('resize', resizeCanvas);

  // ------------------------------------------------------------ 兼容入口与调试
  window.__ktOpen = function (id) {
    return api('/api/kt/points/' + encodeURIComponent(id)).then(function (d) {
      var p = d.point || d;
      return selectPoint(p.domain, p.topic, p.id);
    });
  };
  window.__orbit = S;

  requestAnimationFrame(frame);
  init();
})();
