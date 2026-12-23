#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多 Agent 协作标准（MAS-1.1）在本程序里的落地执行层。

设计取舍（与 SPEC 对齐）：
- 判据不重写：闸门 G0/G1/G2/G3/G4/G6 全部调用 mas_spec/tools/masctl.py 的参考实现，
  这样「标准」和「宿主」不会各说各话。
- 角色 = 一次第三方 OpenAI 兼容接口调用；闸门 = 机械校验；不过就打回重跑（最多 2 次）。
- 交接物落盘，子任务之间不共享上下文（只读文件），与「上下文隔离」原则一致。
"""
import datetime as dt
import json
import os
import re
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

import db  # noqa: E402
import llm  # noqa: E402

SPEC_DIR = os.path.join(APP_DIR, "mas_spec")
sys.path.insert(0, os.path.join(SPEC_DIR, "tools"))
import masctl  # noqa: E402  SCHEMA_DIR / PROFILE_DIR 由 masctl 按包位置自行推导

PROJECTS_DIR = os.path.join(db.DATA_DIR, "mas")
MAX_RETRY = 2          # 同一产物最多打回 2 次，第 3 次停手交回用户
MASTER_BLOCKS = masctl.MASTER_BLOCKS
FENCE = chr(96) * 3

STAGE_LABELS = [
    ("S0", "素材入库", "G1"),
    ("S1", "侦察（可选）", "-"),
    ("S2", "整形", "G2"),
    ("S3", "成稿", "G3"),
    ("S4", "拆分", "G4"),
    ("S5", "质检", "G5"),
    ("S6", "汇总", "-"),
]

_PLATFORM_BY_LABEL = {"小红书": "xiaohongshu", "抖音": "douyin", "哔哩哔哩": "other",
                      "b站": "other", "youtube": "youtube", "推特": "x",
                      "视频号": "shipinhao", "公众号": "other", "播客": "other"}


# ------------------------------------------------------------------ 文件读写
def _read(path, default=""):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return default


def _read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default if default is not None else {}


def _write(path, text):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text if text.endswith("\n") else text + "\n")


def _write_json(path, obj):
    _write(path, json.dumps(obj, ensure_ascii=False, indent=2))


def _now():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _chars(s):
    return len(re.sub(r"\s", "", s or ""))


def _safe_slug(s):
    s = re.sub(r"[^0-9a-zA-Z_\-\u4e00-\u9fff]+", "-", (s or "").strip())
    return s.strip("-")[:48] or "project"


def _strip_fence(text):
    text = (text or "").strip()
    if FENCE in text:
        text = text.replace(FENCE + "json", "").replace(FENCE + "markdown").replace(FENCE, "")
    return text.strip()


# ------------------------------------------------------------------ 项目管理
def _root(slug):
    if not slug or not re.fullmatch(r"[\w\-\u4e00-\u9fff]{1,80}", slug):
        raise ValueError("项目标识非法")
    root = os.path.join(PROJECTS_DIR, slug)
    if not os.path.isdir(root):
        raise ValueError("项目不存在：" + slug)
    return root


def contract():
    return masctl.load_contract()


def profile_of(domain):
    return masctl.load_profile(domain) or {}


def list_projects():
    if not os.path.isdir(PROJECTS_DIR):
        return []
    out = []
    for name in sorted(os.listdir(PROJECTS_DIR)):
        root = os.path.join(PROJECTS_DIR, name)
        if not os.path.isdir(root):
            continue
        st = _state(root, name)
        meta = _read_json(os.path.join(root, "_project.json"), {})
        out.append({
            "slug": name,
            "title": meta.get("title") or name,
            "domain": st["domain"],
            "domainLabel": st["domainLabel"],
            "created_at": meta.get("created_at", ""),
            "updated_at": meta.get("updated_at", ""),
            "stage": st["stage"],
            "stageLabel": st["stageLabel"],
            "materials": st["materialCount"],
            "masterChars": st["masterChars"],
            "platformsOk": st["platformsOk"],
            "platformsTotal": st["platformsTotal"],
            "gatesOk": st["gatesOk"],
        })
    out.sort(key=lambda x: x["updated_at"], reverse=True)
    return out


def create(title, domain):
    if domain not in ("ai", "beauty"):
        raise ValueError("板块必须是 ai 或 beauty（两个板块两套逻辑，不推断）")
    prof = masctl.load_profile(domain)
    if not prof:
        raise ValueError("找不到域档案 profiles/" + domain + ".profile.json")
    base = _safe_slug(title or domain)
    slug, i = base, 2
    while os.path.isdir(os.path.join(PROJECTS_DIR, slug)):
        slug = "%s-%d" % (base, i)
        i += 1
    root = os.path.join(PROJECTS_DIR, slug)
    for sub in ("00_素材", "01_简报", "02_母稿", "03_平台", "04_发布"):
        os.makedirs(os.path.join(root, sub), exist_ok=True)
    _write_json(os.path.join(root, "00_素材", "domain.json"), {
        "domain": domain, "declared_by": "user", "at": dt.date.today().isoformat(),
        "note": "板块声明：整条链路只加载 profiles/" + domain + ".profile.json",
    })
    _write_json(os.path.join(root, "00_素材", "materials.json"), {"account": domain, "items": []})
    _write_json(os.path.join(root, "01_简报", "brief.json"), {
        "account": domain, "angle": "", "hook": "", "audience": "", "evidence_ids": [],
        "proof_point": "", "structure": [], "template": prof.get("defaultTemplate", "A"),
        "real_detail": "", "risk_notes": "",
    })
    _write(os.path.join(root, "02_母稿", "master.md"),
           "# 母稿\n\n" + "".join("## " + b + "\n\n\n" for b in MASTER_BLOCKS))
    _write_json(os.path.join(root, "_project.json"),
                {"title": title or slug, "domain": domain, "created_at": _now(), "updated_at": _now()})
    return {"slug": slug, "root": root}


def delete(slug):
    import shutil
    root = _root(slug)
    shutil.rmtree(root)
    return {"ok": True}


def _touch(slug, root):
    p = os.path.join(root, "_project.json")
    meta = _read_json(p, {})
    meta["updated_at"] = _now()
    _write_json(p, meta)


# ------------------------------------------------------------------ 素材卡
def title_of(e):
    return (e.get("title") or "").strip() or "（无标题）"


def card_from_entry(e):
    platform = _PLATFORM_BY_LABEL.get((e.get("platform") or "").strip(), "other")
    text = (e.get("content") or "").strip()
    claim = (e.get("summary") or "").strip() or (text.split("。")[0][:60] if text else "")
    attr = (e.get("attribution") or "").strip()
    return {
        "id": "m-%s" % e.get("id"),
        "origin": "user",
        "platform": platform,
        "url": e.get("source_url") or "",
        "title": e.get("title") or "",
        "excerpt": text[:600] or title_of(e),
        "claim": claim[:120] or title_of(e)[:60],
        "evidence": attr[:200],
        "why": "用户自己收录的素材" + ("（说话人/归属：%s）" % attr if attr else ""),
        "trust": "high",
        "captured_at": _now(),
    }


def add_materials(slug, cards=None, entry_ids=None, conn=None):
    root = _root(slug)
    mp = os.path.join(root, "00_素材", "materials.json")
    domain = (_read_json(os.path.join(root, "00_素材", "domain.json"), {}) or {}).get("domain")
    data = _read_json(mp, {"account": domain, "items": []})
    items = data.get("items") or []
    have = {i.get("id") for i in items}
    added, skipped = 0, 0
    for cid in entry_ids or []:
        e = db.get_entry(conn, int(cid))
        if not e:
            skipped += 1
            continue
        card = card_from_entry(e)
        if card["id"] in have:
            continue
        # 素材卡有最小长度要求（摘录 >=8、主张 >=4），太短的一律不收，避免污染闸门
        if len(card["excerpt"]) < 8 or len(card["claim"]) < 4:
            skipped += 1
            continue
        items.append(card)
        have.add(card["id"])
        added += 1
    for c in cards or []:
        if not isinstance(c, dict):
            continue
        card = {
            "id": (c.get("id") or "m-%d" % (len(items) + 1)),
            "origin": c.get("origin") or "user",
            "platform": c.get("platform") if c.get("platform") in
            ("youtube", "x", "douyin", "xiaohongshu", "shipinhao", "other") else "other",
            "url": c.get("url") or "",
            "title": c.get("title") or "",
            "excerpt": (c.get("excerpt") or "").strip()[:600],
            "claim": (c.get("claim") or "").strip()[:120],
            "evidence": (c.get("evidence") or "").strip()[:200],
            "why": (c.get("why") or "").strip()[:200],
            "trust": c.get("trust") if c.get("trust") in ("high", "mid", "low") else "high",
            "captured_at": c.get("captured_at") or _now(),
        }
        if len(card["excerpt"]) < 8 or len(card["claim"]) < 4:
            skipped += 1
            continue
        if card["id"] in have:
            continue
        items.append(card)
        have.add(card["id"])
        added += 1
    data["account"] = domain
    data["items"] = items
    _write_json(mp, data)
    _touch(slug, root)
    return {"added": added, "skipped": skipped, "total": len(items)}


# ------------------------------------------------------------------ 状态 / 闸门
def _gates(root):
    g0, profile = masctl.gate_g0(root)
    g1 = masctl.gate_g1(root)
    g2 = masctl.gate_g2(root)
    g3, total = masctl.gate_g3(root)
    g4, status = masctl.gate_g4(root)
    g6 = masctl.gate_g6(root, profile)
    return {"G0": g0, "G1": g1, "G2": g2, "G3": g3, "G4": g4, "G6": g6,
            "masterChars": total, "platformStatus": status, "profile": profile}


def _state(root, slug):
    domain = (_read_json(os.path.join(root, "00_素材", "domain.json"), {}) or {}).get("domain", "")
    g = _gates(root)
    prof = g["profile"] or {}
    mp = _read_json(os.path.join(root, "00_素材", "materials.json"), {})
    brief = _read_json(os.path.join(root, "01_简报", "brief.json"), {})
    master = _read(os.path.join(root, "02_母稿", "master.md"), "")
    cards = []
    for p in contract()["platforms"]:
        text = _read(os.path.join(root, "03_平台", p["key"] + ".md"), "")
        cards.append({
            "key": p["key"], "label": p["label"], "speech": bool(p.get("speech")),
            "exists": bool(text.strip()), "chars": _chars(text),
            "status": (g["platformStatus"] or {}).get(p["key"], "missing"),
        })
    ok_plats = sum(1 for c in cards if c["status"].startswith("ok"))
    gate_ok = {k: not g[k] for k in ("G0", "G1", "G2", "G3", "G4", "G6")}
    gate_ok["G5"] = all(gate_ok[k] for k in ("G0", "G1", "G2", "G3", "G4", "G6"))
    stage, stageLabel = "S0", "素材入库"
    if gate_ok["G1"]:
        stage, stageLabel = "S1", "可进整形"
    if gate_ok["G2"]:
        stage, stageLabel = "S2", "整形完成"
    if gate_ok["G3"]:
        stage, stageLabel = "S3", "母稿完成"
    if gate_ok["G4"]:
        stage, stageLabel = "S4", "平台卡齐"
    if os.path.exists(os.path.join(root, "04_发布", "质检.md")):
        stage, stageLabel = "S5", "已质检"
    if os.path.exists(os.path.join(root, "04_发布", "发布清单.md")):
        stage, stageLabel = "S6", "已出发布清单"
    issues = []
    for k in ("G0", "G1", "G2", "G3", "G4", "G6"):
        for i in g[k]:
            issues.append({"gate": k, "text": i})
    return {
        "slug": slug,
        "title": _read_json(os.path.join(root, "_project.json"), {}).get("title") or slug,
        "domain": domain,
        "domainLabel": prof.get("label", domain),
        "profile": prof,
        "stage": stage,
        "stageLabel": stageLabel,
        "gates": [{"id": k, "ok": gate_ok[k], "issues": g.get(k, [])}
                  for k in ("G0", "G1", "G2", "G3", "G4", "G5", "G6")],
        "gatesOk": all(gate_ok.values()),
        "issues": issues,
        "materialCount": len(mp.get("items") or []),
        "materials": mp.get("items") or [],
        "brief": brief,
        "briefReady": gate_ok["G2"],
        "masterChars": g["masterChars"],
        "master": master,
        "masterReady": gate_ok["G3"],
        "platforms": cards,
        "platformsOk": ok_plats,
        "platformsTotal": len(cards),
        "release": _read(os.path.join(root, "04_发布", "发布清单.md"), ""),
        "critic": _read(os.path.join(root, "04_发布", "质检.md"), ""),
    }


def state(slug):
    return _state(_root(slug), slug)


def artifact(slug, rel):
    root = _root(slug)
    rel = (rel or "").replace("\\", "/").lstrip("/")
    if ".." in rel.split("/"):
        raise ValueError("路径非法")
    path = os.path.join(root, rel)
    if not os.path.isfile(path):
        raise ValueError("文件不存在：" + rel)
    return {"path": rel, "text": _read(path)}


def artifacts(slug):
    root = _root(slug)
    out = []
    for sub in ("00_素材", "01_简报", "02_母稿", "03_平台", "04_发布"):
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if name.startswith("_"):
                continue
            p = os.path.join(d, name)
            if os.path.isfile(p):
                out.append({"rel": sub + "/" + name, "size": os.path.getsize(p)})
    return out


# ------------------------------------------------------------------ 角色提示词
def _system(role, profile, extra=""):
    base = ("你在多 Agent 内容流水线里扮演【" + role + "】角色。规则：只输出本角色要交的东西，"
            "不复述过程，不解释思路，不加「好的」「以下是」这类开场。严格按指定格式输出。\n")
    prof = json.dumps(profile, ensure_ascii=False, indent=1)
    return base + "必须整段遵守的域档案（人设/语气/受众/禁忌的唯一来源）：\n" + prof + "\n" + extra


def _materials_digest(items, limit=16):
    lines = []
    for c in items[:limit]:
        lines.append("[%s] %s · %s · %s｜摘录：%s｜主张：%s｜可信度：%s｜来源：%s" % (
            c.get("id"), c.get("platform"), c.get("origin"), c.get("title") or "",
            (c.get("excerpt") or "")[:200], c.get("claim") or "",
            c.get("trust") or "", c.get("url") or "-"))
    return "\n".join(lines)


def _need_llm(cfg):
    if not llm.is_configured(cfg):
        raise ValueError("未配置 AI：请到「设置」填 base_url / model / api_key（任意 OpenAI 兼容接口）")


def _chat(cfg, system, user, max_tokens, temperature=0.6):
    out = llm.chat(cfg, [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
                   max_tokens=max_tokens, temperature=temperature)
    if not out:
        raise ValueError("AI 接口没有返回内容（检查 base_url / model / key 与网络）")
    return out


def _retry(cfg, root, gen, apply, gate, label):
    """生成 → 写盘 → 机械校验；不过就把闸门问题当作反馈重跑，最多 MAX_RETRY 次。"""
    issues = []
    for attempt in range(1, MAX_RETRY + 2):
        out = gen(issues)
        try:
            apply(out)
        except Exception as e:  # noqa: BLE001
            issues = ["写入失败：" + str(e)]
            continue
        issues = gate()
        if not issues:
            return {"ok": True, "attempts": attempt, "label": label}
    return {"ok": False, "attempts": MAX_RETRY + 1, "label": label, "issues": issues}


# ------------------------------------------------------------------ 各阶段
def run_shaper(cfg, slug):
    _need_llm(cfg)
    root = _root(slug)
    _touch(slug, root)
    domain = (_read_json(os.path.join(root, "00_素材", "domain.json"), {}) or {}).get("domain")
    prof = profile_of(domain)
    items = _read_json(os.path.join(root, "00_素材", "materials.json"), {}).get("items") or []
    if not items:
        raise ValueError("还没有素材卡：先添加素材（G1 要求至少 1 张一手素材）")
    sys_prompt = _system("shaper 整形", prof)
    tpl = prof.get("defaultTemplate", "A")

    def gen(issues):
        fix = ""
        if issues:
            fix = "\n上一版没过闸门 G2，逐条修正：\n- " + "\n- ".join(issues) + "\n"
        user = ("从下面的素材里挑一个最值得写的角度，产出一个选题包。\n"
                "只输出 JSON（可带代码块），字段必须齐全："
                "{\"account\":\"" + str(prof.get("id", "")) + "\","
                "\"angle\":\"角度一句话，至少 6 字\","
                "\"hook\":\"钩子，至少 6 字，结果前置或反常识\","
                "\"audience\":\"写给谁\","
                "\"evidence_ids\":[\"只能填下面真实出现的素材 id\"],"
                "\"proof_point\":\"支撑证据，至少 4 字\","
                "\"structure\":[\"分段一\",\"分段二\"],"
                "\"template\":\"" + tpl + "\","
                "\"real_detail\":\"真实细节，必须来自素材，不许编\","
                "\"risk_notes\":\"风险提示\"}\n"
                "禁止：装专家口吻、编造数据、虚构案例、跨板块串味。\n\n素材：\n" +
                _materials_digest(items) + fix)
        return _chat(cfg, sys_prompt, user, 1200, 0.5)

    def apply(raw):
        data = llm._extract_json(raw)
        if not isinstance(data, dict):
            raise ValueError("AI 返回的不是合法 JSON")
        data["account"] = prof.get("id", "")
        data.setdefault("template", tpl)
        for k in ("angle", "hook", "proof_point", "real_detail", "audience", "risk_notes"):
            data[k] = (data.get(k) or "").strip()
        data["evidence_ids"] = [e for e in (data.get("evidence_ids") or []) if isinstance(e, str)]
        if not data.get("structure"):
            data["structure"] = ["开场", "正文", "收尾"]
        _write_json(os.path.join(root, "01_简报", "brief.json"), data)

    def gate():
        return masctl.gate_g2(root)

    return _retry(cfg, root, gen, apply, gate, "S2 整形")


def run_writer(cfg, slug):
    _need_llm(cfg)
    root = _root(slug)
    _touch(slug, root)
    domain = (_read_json(os.path.join(root, "00_素材", "domain.json"), {}) or {}).get("domain")
    prof = profile_of(domain)
    brief = _read_json(os.path.join(root, "01_简报", "brief.json"), {})
    items = _read_json(os.path.join(root, "00_素材", "materials.json"), {}).get("items") or []
    sys_prompt = _system("writer 成稿", prof)
    blocks = "\n".join("## " + b + "\n（内容，至少 20 字）" for b in MASTER_BLOCKS)

    def gen(issues):
        fix = ""
        if issues:
            fix = "\n上一版没过 G3，必须修正：\n- " + "\n- ".join(issues) + "\n"
        user = ("按选题包写母稿。输出 Markdown，只要四个二级标题区块，标题一字不差：\n"
                + blocks +
                "\n要求：第一人称；结论先行；不装专家；证据只能用素材里有的；"
                "四块合计至少 600 字（硬门槛 400）。\n\n选题包：\n" +
                json.dumps(brief, ensure_ascii=False, indent=1) +
                "\n\n素材：\n" + _materials_digest(items) + fix)
        return _chat(cfg, sys_prompt, user, 3500, 0.7)

    def apply(raw):
        _write(os.path.join(root, "02_母稿", "master.md"),
               "# 母稿\n\n" + _strip_fence(raw))

    def gate():
        return masctl.gate_g3(root)[0]

    return _retry(cfg, root, gen, apply, gate, "S3 成稿")


def run_splitter(cfg, slug, only=None):
    _need_llm(cfg)
    root = _root(slug)
    _touch(slug, root)
    domain = (_read_json(os.path.join(root, "00_素材", "domain.json"), {}) or {}).get("domain")
    prof = profile_of(domain)
    master = _read(os.path.join(root, "02_母稿", "master.md"), "")
    if not master.strip():
        raise ValueError("先生成母稿（G3），再做平台拆分")
    plans = [p for p in contract()["platforms"] if not only or p["key"] in only]
    sys_prompt = _system("splitter 拆分", prof,
                         "口径：口播类正文字数必须与「时长 x 4.3 字/秒」相差不超过 30%。\n")
    results = []
    for p in plans:
        skeleton = ("# " + p["label"] + "卡\n\n" +
                    "\n".join("- " + m + ": " for m in p["meta"]) + "\n\n" +
                    "\n".join("## " + s for s in p["sections"]))

        def gen(issues, p=p, skeleton=skeleton):
            fix = ""
            if issues:
                fix = "\n上一版没过 G4，逐条修正：\n- " + "\n- ".join(issues) + "\n"
            user = ("把母稿拆成【" + p["label"] + "】卡。严格按下面骨架输出 Markdown，"
                    "不要增删标题，每个 ## 段落 >=40 字；meta 行必须填数字（时长用「60秒」这种写法）：\n"
                    + skeleton +
                    "\n要求：钩子重写不照抄母稿首句；结论与数据不许改；不加题外话。\n\n母稿：\n" +
                    master[:6000] + fix)
            return _chat(cfg, sys_prompt, user, 2200, 0.7)

        def apply(raw, key=p["key"]):
            _write(os.path.join(root, "03_平台", key + ".md"), _strip_fence(raw))

        def gate(p=p):
            issues, _ = masctl.gate_g4(root)
            return [i for i in issues if p["label"] in i or p["key"] in i]

        results.append(_retry(cfg, root, gen, apply, gate, "S4 " + p["label"]))
    return results


def run_critic(cfg, slug):
    _need_llm(cfg)
    root = _root(slug)
    _touch(slug, root)
    domain = (_read_json(os.path.join(root, "00_素材", "domain.json"), {}) or {}).get("domain")
    prof = profile_of(domain)
    master = _read(os.path.join(root, "02_母稿", "master.md"), "")
    cards = []
    for p in contract()["platforms"]:
        t = _read(os.path.join(root, "03_平台", p["key"] + ".md"), "")
        if t.strip():
            cards.append("【" + p["label"] + "】\n" + t[:1500])
    gates = masctl.run_gates(root, verbose=False)[0]
    sys_prompt = _system("critic 质检", prof, "你只诊断，不改写。")
    user = ("给这份稿子打分并挑毛病。评分口径：" + str(prof.get("scoring", "")) + "\n"
            "输出 Markdown：\n## 评分\nU=?? P=?? R=?? 总分=??（满分 100，>=70 才算可发）\n"
            "## 问题清单\n- 每条一句话，指出位置与改法（不要改写原文）\n"
            "## 降级与缺口\n- 未核验项、降级产出\n\n"
            "机械闸门未过项：\n" + ("\n".join(gates) if gates else "（全部通过）") +
            "\n\n母稿：\n" + master[:4000] + "\n\n平台卡：\n" + "\n".join(cards)[:6000])
    text = _chat(cfg, sys_prompt, user, 1500, 0.4)
    _write(os.path.join(root, "04_发布", "质检.md"), text)
    return {"ok": True, "text": text}


def run_release(slug, force=False):
    root = _root(slug)
    _touch(slug, root)
    issues = masctl.run_gates(root, verbose=False)[0]
    if issues and not force:
        return {"ok": False, "issues": issues}
    plats = contract()["platforms"]
    by_key = {p["key"]: p for p in plats}
    order = [(plats[0]["key"], "Day 0 主平台")]
    order += [(p["key"], "Day 1 派生") for p in plats[1:3]]
    order += [(p["key"], "Day 2 长尾") for p in plats[3:]]
    out = ["# 发布清单 · " + dt.date.today().isoformat(), ""]
    master = _read(os.path.join(root, "02_母稿", "master.md"), "")
    out += ["## 母稿核心观点", "", (masctl.section_body(master, "核心观点") or "（空）"), ""]
    out += ["## 排期", "", "| 平台 | 排期 | 形态 | 字数/时长 |", "|---|---|---|---|"]
    for key, when in order:
        p = by_key[key]
        path = os.path.join(root, "03_平台", key + ".md")
        if not os.path.exists(path):
            out.append("| " + p["label"] + " | " + when + " | - | 未产出 |")
            continue
        text = _read(path)
        shape = (masctl.meta_value(text, "形态") or masctl.meta_value(text, "形式")
                 or ("口播" if p.get("speech") else "图文"))
        size = masctl.meta_value(text, "时长") or masctl.meta_value(text, "目标字数") or ""
        out.append("| " + p["label"] + " | " + when + " | " + shape + " | " + size + " |")
    out.append("")
    for key, when in order:
        p = by_key[key]
        path = os.path.join(root, "03_平台", key + ".md")
        out += ["## " + p["label"] + "（" + when + "）", ""]
        if not os.path.exists(path):
            out += ["尚未产出。", ""]
            continue
        text = _read(path)
        for s in p["sections"]:
            out += ["### " + s, "", masctl.section_body(text, s) or "（空）", ""]
    _write(os.path.join(root, "04_发布", "发布清单.md"), "\n".join(out))
    return {"ok": True, "forced": bool(issues), "issues": issues}


def run_all(cfg, slug, only=None):
    log = []

    def step(name, fn):
        try:
            r = fn()
        except ValueError as e:
            log.append({"stage": name, "ok": False, "error": str(e)})
            return False
        ok = r.get("ok", True)
        log.append({"stage": name, "ok": ok, "detail": r})
        return ok

    if not step("S2 整形", lambda: run_shaper(cfg, slug)):
        return {"ok": False, "log": log, "stoppedAt": "S2", "state": state(slug)}
    if not step("S3 成稿", lambda: run_writer(cfg, slug)):
        return {"ok": False, "log": log, "stoppedAt": "S3", "state": state(slug)}
    parts = run_splitter(cfg, slug, only)
    bad = [p for p in parts if not p["ok"]]
    log.append({"stage": "S4 拆分", "ok": not bad, "detail": parts})
    if bad:
        return {"ok": False, "log": log, "stoppedAt": "S4", "state": state(slug)}
    step("S5 质检", lambda: run_critic(cfg, slug))
    rel = run_release(slug)
    log.append({"stage": "S6 汇总", "ok": rel.get("ok", False), "detail": rel})
    return {"ok": bool(rel.get("ok")), "log": log, "state": state(slug)}


def run_stage(cfg, slug, stage, only=None):
    if stage == "shaper":
        r = run_shaper(cfg, slug)
        return {"ok": r["ok"], "stage": stage, "detail": r, "state": state(slug)}
    if stage == "writer":
        r = run_writer(cfg, slug)
        return {"ok": r["ok"], "stage": stage, "detail": r, "state": state(slug)}
    if stage == "splitter":
        parts = run_splitter(cfg, slug, only)
        return {"ok": all(p["ok"] for p in parts), "parts": parts, "stage": stage, "state": state(slug)}
    if stage == "critic":
        return {"ok": True, "text": run_critic(cfg, slug)["text"], "state": state(slug)}
    if stage == "release":
        rel = run_release(slug)
        return {"ok": bool(rel.get("ok")), "release": rel, "state": state(slug)}
    if stage == "all":
        return run_all(cfg, slug, only)
    raise ValueError("未知阶段：" + str(stage))


# ------------------------------------------------------------------ 后台执行
_RUNS = {}
_RUN_LOCK = __import__("threading").Lock()


def start_run(cfg, slug, stage="all", only=None):
    """流水线要跑好几轮第三方接口调用，放后台线程，前端轮询进度。"""
    with _RUN_LOCK:
        cur = _RUNS.get(slug) or {}
        if cur.get("running"):
            raise ValueError("这个项目正在运行，等它结束再点")
        _RUNS[slug] = {"running": True, "stage": stage, "started": _now(),
                       "log": [], "ok": None, "error": "", "finished": ""}
    t = __import__("threading").Thread(target=_worker, args=(cfg, slug, stage, only), daemon=True)
    t.start()
    return {"started": True, "slug": slug}


def _worker(cfg, slug, stage, only):
    st = _RUNS[slug]
    try:
        if stage == "all":
            r = run_all(cfg, slug, only)
        else:
            r = run_stage(cfg, slug, stage, only)
        st["ok"] = bool(r.get("ok", True))
        st["log"] = r.get("log") or [{"stage": stage, "ok": st["ok"],
                                      "detail": r.get("detail") or {"ok": r.get("ok")}}]
    except ValueError as e:
        st["ok"] = False
        st["error"] = str(e)
    except Exception as e:  # noqa: BLE001
        st["ok"] = False
        st["error"] = "运行失败：%s" % e
    finally:
        st["running"] = False
        st["finished"] = _now()


def run_progress(slug):
    st = _RUNS.get(slug) or {}
    return {"running": bool(st.get("running")), "ok": st.get("ok"),
            "log": st.get("log") or [], "error": st.get("error", ""),
            "started": st.get("started", ""), "finished": st.get("finished", "")}
