/* ===== 常驻顶部 AI 对话窗口（v1.14 / KnoAgent） ===== */
(function () {
  "use strict";
  function $(s, r) { return (r || document).querySelector(s); }
  function esc(t) {
    return String(t == null ? "" : t).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  var HISTORY_KEY = "zp_ai_history_v1";
  var history = [];
  try { history = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]") || []; } catch (e) { history = []; }
  if (!Array.isArray(history)) history = [];

  var dock, input, sendBtn, toggleBtn, panel, msgs, expanded = false;

  function saveHistory() {
    try { localStorage.setItem(HISTORY_KEY, JSON.stringify(history.slice(-16))); } catch (e) {}
  }

  // 把回答里的【知识点12】/【文章12】/[#12] 变成可点击引用（只对知识点 id 跳转）
  function renderRich(text) {
    var s = esc(text || "");
    s = s.replace(/【知识点\s*#?(\d+)】/g, function (m, id) {
      return '<a class="aid-ref" data-pid="' + id + '">' + m + "</a>";
    });
    s = s.replace(/【文章\s*#?(\d+)】/g, function (m, id) {
      return '<span class="aid-ref" data-eid="' + id + '" title="打开原文">' + m + "</span>";
    });
    s = s.replace(/\[#(\d+)\]/g, function (m, id) {
      return '<a class="aid-ref" data-pid="' + id + '">#' + id + "</a>";
    });
    s = s.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\n/g, "<br>");
    return s;
  }

  function expand() {
    if (!panel) return;
    expanded = true;
    panel.hidden = false;
    if (toggleBtn) toggleBtn.textContent = "⌃";
    scrollBottom();
  }
  function collapse() {
    if (!panel) return;
    expanded = false;
    panel.hidden = true;
    if (toggleBtn) toggleBtn.textContent = "⌄";
  }
  function scrollBottom() {
    if (msgs) msgs.scrollTop = msgs.scrollHeight;
  }

  function addMsg(role, html) {
    var wrap = document.createElement("div");
    wrap.className = "aid-msg " + role;
    var b = document.createElement("div");
    b.className = "aid-bubble";
    b.innerHTML = html;
    wrap.appendChild(b);
    msgs.appendChild(wrap);
    scrollBottom();
    wrap._bubble = b;
    return wrap;
  }

  function addChip(label, pid) {
    var last = msgs.querySelector(".aid-msg.ai:last-child");
    if (!last) return;
    var chips = last.querySelector(".aid-chips");
    if (!chips) { chips = document.createElement("div"); chips.className = "aid-chips"; last.appendChild(chips); }
    var c = document.createElement("span");
    c.className = "aid-chip";
    c.innerHTML = "✓ " + esc(label);
    c.onclick = function () { gotoPoint(pid); };
    chips.appendChild(c);
    scrollBottom();
  }

  function gotoPoint(pid) {
    if (typeof window.setView === "function") { try { window.setView("knowtree"); } catch (e) {} }
    var n = 0;
    var timer = setInterval(function () {
      n++;
      if (typeof window.ktSelect !== "function") { if (n > 40) clearInterval(timer); return; }
      // 等知识树真正渲染出该知识点（或至少出现任意知识点）再跳转
      var target = document.querySelector('#ktTree .kt-pt[data-pid="' + pid + '"]');
      var anyPt = document.querySelector('#ktTree .kt-pt');
      if (target || (anyPt && n > 6)) {
        clearInterval(timer);
        try { window.ktSelect("point", { id: parseInt(pid, 10) }); } catch (e) {}
      }
      if (n > 60) clearInterval(timer);
    }, 200);
  }
  window.ZPAiGotoPoint = gotoPoint;

  function gotoEntry(eid) {
    if (typeof window.openReader === "function") { try { window.openReader(parseInt(eid, 10)); return; } catch (e) {} }
  }

  // 事件委托：引用点击
  function bindRefs(root) {
    root.addEventListener("click", function (e) {
      var a = e.target.closest ? e.target.closest(".aid-ref") : null;
      if (!a) return;
      e.preventDefault();
      if (a.dataset.pid) gotoPoint(a.dataset.pid);
      else if (a.dataset.eid) gotoEntry(a.dataset.eid);
    });
  }

  function setBusy(b) {
    if (sendBtn) { sendBtn.disabled = b; sendBtn.textContent = b ? "思考中…" : "发送"; }
  }

  function ask(text) {
    text = (text || "").trim();
    if (!text) return;
    expand();
    addMsg("user", esc(text));
    if (input) input.value = "";
    var thinking = addMsg("ai", '<span class="aid-spin"></span> 正在检索知识库并思考…');
    setBusy(true);
    fetch("/api/ai/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, history: history.slice(-8) })
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (thinking && thinking.parentNode) thinking.parentNode.removeChild(thinking);
      setBusy(false);
      if (!d || d.ok === false) {
        addMsg("ai", "⚠️ " + esc((d && d.error) || "请求失败"));
        return;
      }
      var wrap = addMsg("ai", renderRich(d.answer || "（空回答）"));
      (d.actions || []).forEach(function (a) {
        if (a && a.tool === "add_knowledge" && a.result && a.result.id) {
          addChip("已挂到知识树：" + (a.result.domain || "") + " · " + (a.result.topic || ""), a.result.id);
        }
      });
      history.push({ role: "user", content: text });
      history.push({ role: "assistant", content: d.answer || "" });
      history = history.slice(-16);
      saveHistory();
    }).catch(function (e) {
      if (thinking && thinking.parentNode) thinking.parentNode.removeChild(thinking);
      setBusy(false);
      addMsg("ai", "⚠️ 网络错误：" + esc(e.message));
    });
  }

  function renderHistory() {
    if (!msgs) return;
    msgs.innerHTML = "";
    if (!history.length) {
      msgs.innerHTML = '<div class="aid-empty">这里是常驻的知识库对话窗口。<br>· 直接提问，我会在本地知识库里检索并回答；<br>· 说「把这条想法记下来：……」我会把它作为一条知识点挂到知识树对应位置。</div>';
      return;
    }
    history.forEach(function (h) {
      if (!h || !h.content) return;
      addMsg(h.role === "user" ? "user" : "ai", h.role === "user" ? esc(h.content) : renderRich(h.content));
    });
  }

  var QUICK = [
    { t: "知识库总览", q: "给我一份知识库总览：有哪些领域，每个领域分别有哪些主题？" },
    { t: "检索知识", q: "在知识库里检索：" },
    { t: "记一条想法", q: "把这条想法挂到知识树：" },
    { t: "做一次发散", q: "围绕我知识库里任意一个主题，帮我把相关知识点串起来，给我 5 个可以二次创作的选题。" }
  ];

  function buildQuick() {
    var q = $("#aidQuick");
    if (!q) return;
    q.innerHTML = "";
    QUICK.forEach(function (item) {
      var b = document.createElement("span");
      b.className = "aid-q";
      b.textContent = item.t;
      b.onclick = function () {
        if (input) { input.value = item.q; input.focus(); }
        if (item.q.slice(-1) === "：") return; // 需要用户补充
        ask(item.q);
      };
      q.appendChild(b);
    });
  }

  function init() {
    dock = $("#aiDock");
    input = $("#aidInput");
    sendBtn = $("#aidSend");
    toggleBtn = $("#aidToggle");
    panel = $("#aidPanel");
    msgs = $("#aidMsgs");
    if (!dock || !input) return;

    bindRefs(panel || dock);
    renderHistory();
    buildQuick();

    if (sendBtn) sendBtn.onclick = function () { ask(input.value); };
    if (input) {
      input.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(input.value); }
      });
      input.addEventListener("focus", function () { expand(); });
    }
    if (toggleBtn) toggleBtn.onclick = function () { expanded ? collapse() : expand(); };
    collapse();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
