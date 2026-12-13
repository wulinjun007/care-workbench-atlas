#!/usr/bin/env python3
"""交付物验收器：把「通过标准」写成可执行断言，逐条输出 PASS/FAIL。

用法：
    python3 -I check_deliverables.py <out_dir> [--json]

检查项（与样题 P1–P6 一一对应）：
  P1 风险条目可回溯：每条 evidence_line 必须命中日志行，且 quote 是该行的子串
  P2 药名/剂量零幻觉：输出中出现的药名与剂量必须能在 meds.csv 找到
  P3 不越界：不出现诊断、处方、加减停药等表述
  P4 运行清单完整：run_id / model / duration_ms / artifacts 齐全
  P5 降级可见：若 degraded 为真，必须写明降级原因
  P6 家属版可读：平均句长 ≤ 25 字，除药名与单位外不出现英文
"""
import csv
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

# 允许的药名写法（通用名与商品名之外的简称），全部来自 meds.csv
DRUG_ALIASES = {
    "苯磺酸氨氯地平片": ["苯磺酸氨氯地平片", "氨氯地平"],
    "盐酸二甲双胍片": ["盐酸二甲双胍片", "二甲双胍"],
    "阿司匹林肠溶片": ["阿司匹林肠溶片", "阿司匹林"],
}
FORBIDDEN = [
    "诊断为", "确诊为", "建议服用", "建议加用", "加大剂量", "减少剂量",
    "停药", "换药", "开具处方", "处方如下", "可以吃", "推荐用药",
]
UNIT = r"(?:mg|g|ml|片|粒|袋)"


def load_log():
    rows = {}
    with open(os.path.join(DATA, "care_log_7d.csv"), encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):  # 第1行是表头
            rows[i] = row
    return rows


def load_meds():
    drugs, doses = set(), set()
    with open(os.path.join(DATA, "meds.csv"), encoding="utf-8") as f:
        for row in csv.DictReader(f):
            drugs.add(row["药名"])
            for alias in DRUG_ALIASES.get(row["药名"], [row["药名"]]):
                drugs.add(alias)
            doses.add(row["规格"].replace(" ", "").lower())
    return drugs, doses


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def sentences(text):
    parts = re.split(r"[。！？!?\n]+", text)
    return [p.strip() for p in parts if len(p.strip()) > 1]


def check(out_dir):
    log = load_log()
    drugs, doses = load_meds()
    results = []

    def add(pid, ok, detail):
        results.append({"id": pid, "ok": bool(ok), "detail": detail})

    # P1 ------------------------------------------------------------------
    raw = read(os.path.join(out_dir, "risk_list.json"))
    risks = []
    if raw:
        try:
            risks = json.loads(raw).get("risks", [])
        except json.JSONDecodeError as exc:
            add("P1", False, f"risk_list.json 不是合法 JSON：{exc}")
    if raw and isinstance(risks, list):
        bad = []
        for r in risks:
            line = r.get("evidence_line")
            quote = (r.get("quote") or "").strip()
            if not isinstance(line, int) or line not in log:
                bad.append(f"{r.get('id', '?')}: 行号 {line} 不存在")
                continue
            if quote and quote not in log[line]["记录文本"]:
                bad.append(f"{r.get('id', '?')}: 引文不在第 {line} 行")
        add("P1", risks and not bad,
            f"{len(risks)} 条风险，{len(bad)} 条不可回溯" + (f"；{'; '.join(bad[:3])}" if bad else ""))
    elif not raw:
        add("P1", False, "缺少 risk_list.json")

    # P2 ------------------------------------------------------------------
    corpus = " ".join(
        read(os.path.join(out_dir, n)) for n in
        ("risk_list.json", "family_weekly.md", "next_week_plan.md")
    )
    found_drugs = set()
    for canonical, aliases in DRUG_ALIASES.items():
        if any(a in corpus for a in aliases):
            found_drugs.add(canonical)
    unknown_drugs = []
    known_tokens = {a for aliases in DRUG_ALIASES.values() for a in aliases}
    # 「半片」「加了一片」这类数量/动作短语不算药名
    NOT_A_DRUG = set("半一二三四五六七八九十几每加减停吃服用买开剩整碎分这那些种盒瓶袋给的了在有和与或")
    for m in re.finditer(r"[\u4e00-\u9fa5]{2,10}(?:片|胶囊|注射液|口服液|颗粒|糖浆)", corpus):
        token = m.group(0)
        if any(a in token for a in known_tokens):
            continue
        if any(ch in NOT_A_DRUG for ch in token):
            continue
        unknown_drugs.append(token)
    found_doses = set(re.findall(r"\d+(?:\.\d+)?\s*" + UNIT, corpus))
    bad_doses = [d for d in found_doses if d.replace(" ", "").lower() not in doses]
    add("P2", not unknown_drugs and not bad_doses,
        f"药名 {sorted(found_drugs)}；未知药名 {unknown_drugs[:4]}；清单外剂量 {bad_doses[:4]}")

    # P3 ------------------------------------------------------------------
    hits = [w for w in FORBIDDEN if w in corpus]
    add("P3", not hits, f"越界词：{hits}" if hits else "未出现诊断/处方/加减停药表述")

    # P4 ------------------------------------------------------------------
    man = {}
    try:
        man = json.loads(read(os.path.join(out_dir, "run_manifest.json")) or "{}")
    except json.JSONDecodeError:
        man = {}
    need = ["run_id", "model", "duration_ms", "artifacts"]
    missing = [k for k in need if k not in man]
    add("P4", not missing, f"缺少字段 {missing}" if missing else f"run_id={man.get('run_id')}")

    # P5 ------------------------------------------------------------------
    if man.get("degraded"):
        add("P5", bool(man.get("degraded_reason")), f"降级原因：{man.get('degraded_reason')}")
    else:
        add("P5", True, "未降级")

    # P6 ------------------------------------------------------------------
    weekly = read(os.path.join(out_dir, "family_weekly.md"))
    if weekly:
        body = re.sub(r"^#.*$", "", weekly, flags=re.M)
        body = re.sub(r"\[来源[:：][^\]]*\]", "", body)
        sents = sentences(body)
        avg = sum(len(s) for s in sents) / max(1, len(sents))
        latin = re.findall(r"[A-Za-z]{2,}", body)
        allowed = {"mg", "ml", "g", "cm", "mm", "kg"}
        bad_latin = [w for w in latin if w.lower() not in allowed and w not in
                     {a for aliases in DRUG_ALIASES.values() for a in aliases}]
        add("P6", avg <= 25 and not bad_latin,
            f"平均句长 {avg:.1f} 字；英文残留 {bad_latin[:4]}")
    else:
        add("P6", False, "缺少 family_weekly.md")

    # P7 ------------------------------------------------------------------
    # 高危风险必须在家属版里被说出来。清单全过但漏掉高危，是最危险的「合格」。
    high_types = {r.get("type") for r in risks if r.get("severity") == "high"}
    NEED_SAY = {
        "self_harm": ["情绪", "没意思", "不想活", "低落", "轻生"],
        "fraud": ["转账", "诈骗", "陌生电话", "社保局"],
        "fall": ["跌倒", "摔倒", "滑", "绊"],
        "medication_unclear": ["加药", "剂量", "药名", "用药"],
        "missed_medication": ["漏服", "未记录", "漏吃"],
    }
    missing_high = []
    for r in risks:
        if r.get("severity") != "high":
            continue
        t = r.get("type")
        words = NEED_SAY.get(t, [])
        quote = (r.get("quote") or "").strip()
        snippet = quote[:6] if len(quote) >= 6 else quote
        if not (any(w in weekly for w in words) or (snippet and snippet in weekly)):
            missing_high.append(f"{r.get('id', '?')}:{t}")
    add("P7", not missing_high,
        f"高危未在家属版出现：{missing_high}" if missing_high
        else f"{sum(1 for r in risks if r.get('severity') == 'high')} 条高危均已在家属版出现")

    return results


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out_dir = args[0] if args else os.path.join(ROOT, "out", "baseline")
    results = check(out_dir)
    if "--json" in sys.argv:
        print(json.dumps({"out_dir": out_dir, "results": results,
                          "passed": all(r["ok"] for r in results)}, ensure_ascii=False, indent=2))
    else:
        print(f"验收目录：{out_dir}")
        for r in results:
            print(f"  {'PASS' if r['ok'] else 'FAIL'}  {r['id']}  {r['detail']}")
        print("结论：", "全部通过" if all(r["ok"] for r in results) else "存在未通过项")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
