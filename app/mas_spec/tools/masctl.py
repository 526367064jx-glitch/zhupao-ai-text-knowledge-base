#!/usr/bin/env python3
"""masctl - 多 Agent 协作标准 v1.0 的便携参考实现（仅标准库）

子命令:
  init     --root DIR [--account ai|beauty|generic]   建目录与交接物骨架（不覆盖）
  validate --root DIR                                 按 SPEC 的 G1-G4 闸门校验，未过退出码 1
  collect  --root DIR [--force]                       校验通过后合成 04_发布/发布清单.md
  bundle   --out FILE                                 SPEC+提示词+schema 打成单文件

这个脚本是标准的参考实现，不是标准本身。宿主可以重写它，只要闸门判据一致。
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCHEMA_DIR = os.path.join(PKG, "schemas")
PROFILE_DIR = os.path.join(PKG, "profiles")

MASTER_BLOCKS = ["核心观点", "证据", "可抄作业", "真实细节"]


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write_text(path, text):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def chars(s):
    return len(re.sub(r"\s", "", s or ""))


# ------------------------------------------------------- json schema (subset)
def validate_schema(inst, schema, root=None, path="$"):
    """支持 type/required/properties/items/enum/minLength/minItems/$ref/allOf/if-then"""
    root = root if root is not None else schema
    errs = []

    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/"):
            return [path + ": 不支持的 $ref " + ref]
        target = root
        for part in ref[2:].split("/"):
            target = target[part]
        return validate_schema(inst, target, root, path)

    t = schema.get("type")
    if t == "object" and not isinstance(inst, dict):
        return [path + ": 应为 object"]
    if t == "array" and not isinstance(inst, list):
        return [path + ": 应为 array"]
    if t == "string" and not isinstance(inst, str):
        return [path + ": 应为 string"]

    if "enum" in schema and inst not in schema["enum"]:
        errs.append(path + ": 值不在枚举 " + repr(schema["enum"]))
    if isinstance(inst, str) and "minLength" in schema and len(inst) < schema["minLength"]:
        errs.append(path + ": 长度 " + str(len(inst)) + " < " + str(schema["minLength"]))
    if isinstance(inst, list) and "minItems" in schema and len(inst) < schema["minItems"]:
        errs.append(path + ": 元素数 " + str(len(inst)) + " < " + str(schema["minItems"]))

    if isinstance(inst, dict):
        for req in schema.get("required", []):
            if req not in inst or inst[req] in ("", None):
                errs.append(path + "." + req + ": 必填缺失")
        for key, sub in (schema.get("properties") or {}).items():
            if key in inst and inst[key] not in (None, ""):
                errs += validate_schema(inst[key], sub, root, path + "." + key)

    if isinstance(inst, list) and "items" in schema:
        for i, item in enumerate(inst):
            errs += validate_schema(item, schema["items"], root, path + "[" + str(i) + "]")

    for sub in schema.get("allOf", []) or []:
        if "if" in sub:
            cond = sub["if"]
            ok = True
            if "required" in cond:
                ok = all(k in inst for k in cond["required"]) if isinstance(inst, dict) else False
            if ok and "properties" in cond and isinstance(inst, dict):
                for k, v in cond["properties"].items():
                    if "const" in v and inst.get(k) != v["const"]:
                        ok = False
            if ok and "then" in sub:
                errs += validate_schema(inst, sub["then"], root, path)
        else:
            errs += validate_schema(inst, sub, root, path)
    return errs


# ------------------------------------------------------------------ helpers
def load_contract():
    return load_json(os.path.join(SCHEMA_DIR, "platforms.contract.json"))


def section_body(text, name):
    m = re.search(r"^##\s*" + re.escape(name) + r"\s*$(.*?)(?=^##\s|\Z)", text, re.S | re.M)
    return m.group(1).strip() if m else None


def meta_value(text, key):
    m = re.search(r"^-\s*" + re.escape(key) + r"\s*[:：]\s*(.+)$", text, re.M)
    return m.group(1).strip() if m else ""


def load_profile(domain):
    path = os.path.join(PROFILE_DIR, domain + ".profile.json")
    if not os.path.exists(path):
        return None
    return load_json(path)


# -------------------------------------------------------------------- gates
def gate_g0(root):
    """域门：项目必须绑定一个域，且所有交接物认这个域。"""
    path = os.path.join(root, "00_素材/domain.json")
    if not os.path.exists(path):
        return ["G0: 缺少 00_素材/domain.json（未声明板块，先问用户是美发还是 AI）"], None
    try:
        decl = load_json(path)
    except json.JSONDecodeError as e:
        return ["G0: domain.json 非法 JSON: " + str(e)], None
    issues = ["G0: " + e for e in validate_schema(decl, load_json(os.path.join(SCHEMA_DIR, "domain.schema.json")))]
    domain = decl.get("domain")
    profile = load_profile(domain) if domain else None
    if not profile:
        issues.append("G0: 找不到域档案 profiles/" + str(domain) + ".profile.json")

    mp = os.path.join(root, "00_素材/materials.json")
    if os.path.exists(mp):
        try:
            acc = load_json(mp).get("account")
            if acc and acc != domain:
                issues.append("G0: materials.account=" + str(acc) + " 与域 " + str(domain) + " 不一致（串板块）")
        except json.JSONDecodeError:
            pass
    bp = os.path.join(root, "01_简报/brief.json")
    if os.path.exists(bp):
        try:
            acc = load_json(bp).get("account")
            if acc and acc != domain:
                issues.append("G0: brief.account=" + str(acc) + " 与域 " + str(domain) + " 不一致（串板块）")
        except json.JSONDecodeError:
            pass
    return issues, profile


def collect_texts(root):
    texts = {}
    master = os.path.join(root, "02_母稿/master.md")
    if os.path.exists(master):
        texts["母稿"] = read(master)
    folder = os.path.join(root, "03_平台")
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".md"):
                texts[name] = read(os.path.join(folder, name))
    return texts


def gate_g6(root, profile):
    """污染门：本域产物里出现对方域高频词，说明串味。"""
    if not profile:
        return []
    terms = profile.get("foreignTerms") or []
    if not terms:
        return []
    issues, warns = [], []
    for name, text in collect_texts(root).items():
        hits = [(t, text.count(t)) for t in terms if t in text]
        total = sum(n for _, n in hits)
        if total >= 3:
            issues.append("G6: " + name + " 疑似串板块（" + profile["label"] + "不该出现 " +
                          "、".join(t + "x" + str(n) for t, n in hits) + "）")
        elif total > 0:
            warns.append("  ! G6 警告: " + name + " 出现他域词 " + "、".join(t + "x" + str(n) for t, n in hits))
    for w in warns:
        print(w)
    return issues


def gate_g1(root):
    path = os.path.join(root, "00_素材/materials.json")
    if not os.path.exists(path):
        return ["G1: 缺少 00_素材/materials.json"]
    try:
        data = load_json(path)
    except json.JSONDecodeError as e:
        return ["G1: materials.json 非法 JSON: " + str(e)]
    issues = ["G1: " + e for e in validate_schema(data, load_json(os.path.join(SCHEMA_DIR, "materials.schema.json")))]
    items = data.get("items") or []
    if not items:
        issues.append("G1: 素材卡为 0 张")
    elif not any(i.get("trust") == "high" or i.get("origin") == "user" for i in items):
        issues.append("G1: 没有一手素材（origin=user 或 trust=high）")
    return issues


def gate_g2(root):
    path = os.path.join(root, "01_简报/brief.json")
    if not os.path.exists(path):
        return ["G2: 缺少 01_简报/brief.json"]
    try:
        data = load_json(path)
    except json.JSONDecodeError as e:
        return ["G2: brief.json 非法 JSON: " + str(e)]
    issues = ["G2: " + e for e in validate_schema(data, load_json(os.path.join(SCHEMA_DIR, "brief.schema.json")))]
    mp = os.path.join(root, "00_素材/materials.json")
    if os.path.exists(mp):
        try:
            ids = {i.get("id") for i in (load_json(mp).get("items") or [])}
            missing = [e for e in (data.get("evidence_ids") or []) if e not in ids]
            if missing:
                issues.append("G2: evidence_ids 指向不存在的素材卡: " + ", ".join(missing))
        except json.JSONDecodeError:
            pass
    return issues


def gate_g3(root):
    path = os.path.join(root, "02_母稿/master.md")
    if not os.path.exists(path):
        return ["G3: 缺少 02_母稿/master.md"], 0
    text = read(path)
    issues, total = [], 0
    for b in MASTER_BLOCKS:
        body = section_body(text, b)
        if body is None:
            issues.append("G3: 母稿缺块 ## " + b)
        elif chars(body) < 20:
            issues.append("G3: 母稿块过空（<20 字） ## " + b)
        else:
            total += chars(body)
    if total < 400:
        issues.append("G3: 母稿总字数 " + str(total) + " < 400，不允许派生")
    return issues, total


def gate_g4(root):
    contract = load_contract()
    issues, status = [], {}
    for p in contract["platforms"]:
        path = os.path.join(root, "03_平台/" + p["key"] + ".md")
        if not os.path.exists(path):
            issues.append("G4: 缺少平台卡 " + p["key"] + ".md")
            status[p["key"]] = "missing"
            continue
        text = read(path)
        bad = [s for s in p["sections"] if chars(section_body(text, s)) < 5]
        bad += [m for m in p["meta"] if not meta_value(text, m)]
        if bad:
            issues.append("G4: " + p["label"] + "卡未完成 -> " + "、".join(bad))
            status[p["key"]] = "incomplete"
            continue
        warn = []
        if p.get("speech") and p.get("speechSection"):
            actual = chars(section_body(text, p["speechSection"]))
            target = meta_value(text, "目标字数")
            dur = meta_value(text, "时长")
            mt = re.search(r"\d+", target)
            if mt:
                want = int(mt.group())
                if abs(actual - want) > max(30, want * 0.25):
                    warn.append("实际 " + str(actual) + " 字 vs 目标 " + str(want) + " 字")
            md = re.search(r"(\d+)\s*秒", dur)
            if md:
                ideal = int(int(md.group(1)) * contract["charsPerSecond"])
                if abs(actual - ideal) > ideal * 0.3:
                    warn.append("按 " + md.group(1) + "s x " + str(contract["charsPerSecond"]) + " 字/秒 应约 " + str(ideal) + " 字，实际 " + str(actual))
        status[p["key"]] = "ok" if not warn else "ok(warn)"
        for w in warn:
            print("  ! " + p["label"] + ": " + w)
    return issues, status


def run_gates(root, verbose=True):
    g0, profile = gate_g0(root)
    g1 = gate_g1(root)
    g2 = gate_g2(root)
    g3, total = gate_g3(root)
    g4, status = gate_g4(root)
    g6 = gate_g6(root, profile)
    issues = g0 + g1 + g2 + g3 + g4 + g6
    if verbose:
        if profile:
            print("板块: " + profile["label"] + " (" + profile["id"] + ")")
        print("母稿字数: " + str(total))
        if status:
            print("平台状态: " + " ".join(k + "=" + v for k, v in status.items()))
        if total and total < 800:
            print("  ! 母稿偏短（" + str(total) + " 字），建议 800-1500 字")
    return issues, total, status


# ----------------------------------------------------------------- commands
def cmd_validate(args):
    issues, _, _ = run_gates(args.root)
    if issues:
        print("未就绪：")
        for i in issues:
            print("  - " + i)
        return 1
    print("全部闸门通过（G0-G4、G6）。")
    return 0


def cmd_collect(args):
    issues, _, _ = run_gates(args.root)
    if issues and not args.force:
        print("闸门未过，拒绝出清单（--force 可强制）。", file=sys.stderr)
        for i in issues:
            print("  - " + i, file=sys.stderr)
        return 1
    contract = load_contract()
    plats = contract["platforms"]
    by_key = {p["key"]: p for p in plats}
    order = [(plats[0]["key"], "Day 0 主平台")]
    order += [(p["key"], "Day 1 派生") for p in plats[1:3]]
    order += [(p["key"], "Day 2 长尾") for p in plats[3:]]

    out = ["# 发布清单 · " + dt.date.today().isoformat(), ""]
    master = os.path.join(args.root, "02_母稿/master.md")
    if os.path.exists(master):
        out += ["## 母稿核心观点", "", section_body(read(master), "核心观点") or "（空）", ""]
    out += ["## 排期", "", "| 平台 | 排期 | 形态 | 字数/时长 |", "|---|---|---|---|"]
    for key, when in order:
        p = by_key[key]
        path = os.path.join(args.root, "03_平台/" + key + ".md")
        if not os.path.exists(path):
            out.append("| " + p["label"] + " | " + when + " | - | 未产出 |")
            continue
        text = read(path)
        shape = meta_value(text, "形态") or meta_value(text, "形式") or ("口播" if p.get("speech") else "图文")
        size = meta_value(text, "时长") or meta_value(text, "目标字数") or ""
        out.append("| " + p["label"] + " | " + when + " | " + shape + " | " + size + " |")
    out.append("")
    for key, when in order:
        p = by_key[key]
        path = os.path.join(args.root, "03_平台/" + key + ".md")
        out += ["## " + p["label"] + "（" + when + "）", ""]
        if not os.path.exists(path):
            out += ["尚未产出。", ""]
            continue
        text = read(path)
        for s in p["sections"]:
            out += ["### " + s, "", section_body(text, s) or "（空）", ""]
    dst = os.path.join(args.root, "04_发布", "发布清单.md")
    write_text(dst, "\n".join(out))
    print("已生成 " + dst)
    return 0


def card_template(p):
    lines = ["# " + p["label"] + "卡", ""]
    lines += ["- " + m + ": " for m in p["meta"]]
    lines.append("")
    for s in p["sections"]:
        lines += ["## " + s, "", ""]
    lines += ["## 自检", "- [ ] 钩子已重写，未照抄母稿首句", "- [ ] 结论与数据未改动", ""]
    return "\n".join(lines)


def cmd_init(args):
    contract = load_contract()
    domain = args.domain
    profile = load_profile(domain)
    template = (profile or {}).get("defaultTemplate", "A")
    for sub in ("00_素材", "01_简报", "02_母稿", "03_平台", "04_发布"):
        os.makedirs(os.path.join(args.root, sub), exist_ok=True)
    files = {
        "00_素材/domain.json": json.dumps({
            "domain": domain, "declared_by": "user", "at": dt.date.today().isoformat(),
            "note": "板块声明：整条链路只加载 profiles/" + domain + ".profile.json",
        }, ensure_ascii=False, indent=2) + "\n",
        "00_素材/materials.json": json.dumps({"account": domain, "items": []}, ensure_ascii=False, indent=2) + "\n",
        "01_简报/brief.json": json.dumps({
            "account": domain, "angle": "", "hook": "", "audience": "", "evidence_ids": [],
            "proof_point": "", "structure": [], "template": template, "real_detail": "", "risk_notes": "",
        }, ensure_ascii=False, indent=2) + "\n",
        "02_母稿/master.md": "# 母稿\n\n" + "".join("## " + b + "\n\n\n" for b in MASTER_BLOCKS),
    }
    for p in contract["platforms"]:
        files["03_平台/" + p["key"] + ".md"] = card_template(p)
    made, kept = [], []
    for rel, body in files.items():
        path = os.path.join(args.root, rel)
        if os.path.exists(path):
            kept.append(rel)
            continue
        write_text(path, body)
        made.append(rel)
    print("created " + str(len(made)) + (": " + ", ".join(made) if made else ""))
    if kept:
        print("kept " + str(len(kept)) + ": " + ", ".join(kept))
    return 0


def cmd_bundle(args):
    parts = ["# 多 Agent 协作标准 v1.0（单文件包）", "",
             "> 由 masctl bundle 生成。整包可直接粘贴进任意宿主程序。", ""]
    for name, title in (("SPEC.md", "第一部分 · 标准正文"), ("system-prompt.md", "第二部分 · 主控提示词")):
        path = os.path.join(PKG, name)
        if os.path.exists(path):
            parts += ["# " + title, "", read(path).rstrip(), ""]
    parts += ["# 第三部分 · 机器可读契约", ""]
    for name in ("manifest.json", "schemas/domain.schema.json", "schemas/materials.schema.json",
                 "schemas/brief.schema.json", "schemas/platforms.contract.json",
                 "profiles/ai.profile.json", "profiles/beauty.profile.json"):
        path = os.path.join(PKG, name)
        if os.path.exists(path):
            parts += ["## " + name, "", "@@FENCE@@json", read(path).rstrip(), "@@FENCE@@", ""]
    text = "\n".join(parts).replace("@@FENCE@@", "@@FENCE@@")
    write_text(args.out, text)
    print("已生成 " + args.out + "（" + str(chars(text)) + " 字）")
    return 0


def cmd_profiles(args):
    if not os.path.isdir(PROFILE_DIR):
        print("没有 profiles 目录")
        return 1
    rows = []
    for name in sorted(os.listdir(PROFILE_DIR)):
        if name.endswith(".profile.json"):
            prof = load_json(os.path.join(PROFILE_DIR, name))
            rows.append((prof.get("id"), prof.get("label"), (prof.get("persona") or "")[:36]))
    if args.json:
        print(json.dumps([{"id": a, "label": b, "persona": c} for a, b, c in rows], ensure_ascii=False, indent=2))
    else:
        for a, b, c in rows:
            print(a + "\t" + str(b) + "\t" + str(c))
    return 0


def main():
    ap = argparse.ArgumentParser(description="多 Agent 协作标准 v1.1 参考实现")
    sp = ap.add_subparsers(dest="cmd", required=True)
    i = sp.add_parser("init")
    i.add_argument("--root", required=True)
    i.add_argument("--domain", "--account", dest="domain", default="generic",
                   choices=["ai", "beauty", "generic"], help="板块：ai / beauty / generic")
    i.set_defaults(func=cmd_init)
    pr = sp.add_parser("profiles")
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(func=cmd_profiles)
    v = sp.add_parser("validate")
    v.add_argument("--root", required=True)
    v.set_defaults(func=cmd_validate)
    c = sp.add_parser("collect")
    c.add_argument("--root", required=True)
    c.add_argument("--force", action="store_true")
    c.set_defaults(func=cmd_collect)
    b = sp.add_parser("bundle")
    b.add_argument("--out", required=True)
    b.set_defaults(func=cmd_bundle)
    a = ap.parse_args()
    sys.exit(a.func(a))


if __name__ == "__main__":
    main()
