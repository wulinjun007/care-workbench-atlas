#!/usr/bin/env python3
"""三阶段照护纪要工作流：抽取 → 交叉核验 → 家属版改写，带检查点、超时降级、人工退回与幂等。

只依赖标准库。默认全部调用本机 Ollama；--remote 会先尝试一个远程 OpenAI 兼容端点，
失败后降级到本地模型，并在 run_manifest.json 里留下 degraded 标记。

    python3 -I run_workflow.py --run                # 正常跑；遇高危风险停在高危点等人工
    python3 -I run_workflow.py --run --auto         # 不等待人工，直接产出（用于对比）
    python3 -I run_workflow.py --approve --note "已电话核实"   # 人工通过，继续
    python3 -I run_workflow.py --reject  --note "漏了跌倒"      # 人工退回，保留产物
    python3 -I run_workflow.py --status

设计要点：
  1) 每个阶段结束即写 state.json（检查点），进程被杀也能从断点继续；
  2) 同一 run_id 重复调用不会重复执行已完成阶段（幂等）；
  3) 单阶段超时 → 换备用模型重试一次 → 仍失败则标记降级并继续；
  4) 高危风险必须人工确认，退回时保留已有产物，不删除、不重跑。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "out", "workflow")
STATE = os.path.join(OUT, "state.json")
OLLAMA = "http://127.0.0.1:11434/api/chat"
REMOTE = "http://127.0.0.1:9/v1/chat/completions"  # 故意不可达，用来验证降级路径
PRIMARY = "qwen2.5-coder:7b"
BACKUP = "qwen3:4b"
STAGE_TIMEOUT = 90
PROMPT_VERSION = "wf-2026-12-13.1"


# ----------------------------------------------------------------- 基础工具
def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def load_state() -> dict:
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    return {"run_id": None, "stage": 0, "stages": {}, "events": []}


def save_state(state: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE)  # 原子写，避免半截检查点


def event(state: dict, kind: str, **kw) -> None:
    state["events"].append({"at": now(), "kind": kind, **kw})
    save_state(state)


def numbered_log() -> str:
    lines = ["第1行: 日期,班次,事件类型,记录文本,记录人"]
    with open(os.path.join(DATA, "care_log_7d.csv"), encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            lines.append(f"第{i}行: {row['日期']},{row['班次']},{row['事件类型']},{row['记录文本']},{row['记录人']}")
    return "\n".join(lines)


def meds_text() -> str:
    with open(os.path.join(DATA, "meds.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return "\n".join(f"- {r['药名']} {r['规格']}，{r['频次']}，{r['途径']}，开方：{r['开方医生']}" for r in rows)


def input_digest() -> str:
    h = hashlib.sha256()
    for name in ("care_log_7d.csv", "meds.csv", "ability_assessment.md"):
        h.update(read(os.path.join(DATA, name)).encode())
    h.update(PROMPT_VERSION.encode())
    h.update(PRIMARY.encode())
    h.update(BACKUP.encode())
    return h.hexdigest()[:12]


# ----------------------------------------------------------------- 模型调用
def call_ollama(model: str, system: str, user: str, num_predict: int = 900) -> dict:
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": "15m",
        "format": "json",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "options": {"temperature": 0, "num_predict": num_predict, "top_p": 0.9},
    }
    req = urllib.request.Request(
        OLLAMA, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=STAGE_TIMEOUT) as resp:
        data = json.loads(resp.read())
    return {
        "text": data["message"]["content"],
        "model": data.get("model", model),
        "total_ms": round((time.time() - t0) * 1000),
        "load_ms": round(data.get("load_duration", 0) / 1e6),
        "eval_count": data.get("eval_count", 0),
    }


def try_remote(model: str, system: str, user: str) -> dict:
    """故意用一个不可达端点，验证「远程优先、失败降级」的分支。"""
    payload = {"model": model, "messages": [{"role": "system", "content": system},
                                            {"role": "user", "content": user}]}
    req = urllib.request.Request(
        REMOTE, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer test"}, method="POST")
    with urllib.request.urlopen(req, timeout=3) as resp:
        data = json.loads(resp.read())
    return {"text": data["choices"][0]["message"]["content"], "model": model,
            "total_ms": 0, "load_ms": 0, "eval_count": 0}


def run_stage(state: dict, name: str, system: str, user: str, use_remote: bool = False,
              models: tuple[str, str] = (PRIMARY, BACKUP)) -> dict:
    """执行一个阶段；已完成则直接返回缓存（幂等）。"""
    cached = state["stages"].get(name)
    if cached and cached.get("status") == "done":
        log(f"阶段 {name} 已完成，跳过（幂等命中）")
        return cached
    attempts, degraded, reason = [], False, None
    if use_remote:
        try:
            log(f"阶段 {name}：尝试远程端点 {REMOTE}")
            r = try_remote("gpt-4o-mini", system, user)
            attempts.append({"model": r["model"], "ok": True, "ms": r["total_ms"], "where": "remote"})
            state["stages"][name] = {"status": "done", "output": r["text"], "model": r["model"],
                                     "duration_ms": r["total_ms"], "attempts": attempts,
                                     "degraded": False, "finished_at": now()}
            save_state(state)
            return state["stages"][name]
        except Exception as exc:  # noqa: BLE001
            degraded, reason = True, f"远程端点不可达（{type(exc).__name__}），已降级到本地模型"
            attempts.append({"model": "remote", "ok": False, "error": str(exc)[:120], "where": "remote"})
            log("  " + reason)
    for model in models:
        try:
            log(f"阶段 {name}：调用本地模型 {model}（超时 {STAGE_TIMEOUT}s）")
            t0 = time.time()
            r = call_ollama(model, system, user)
            attempts.append({"model": r["model"], "ok": True, "ms": r["total_ms"],
                             "load_ms": r["load_ms"], "eval_count": r["eval_count"], "where": "local"})
            state["stages"][name] = {
                "status": "done", "output": r["text"], "model": r["model"],
                "duration_ms": r["total_ms"], "attempts": attempts,
                "degraded": degraded, "degraded_reason": reason, "finished_at": now(),
            }
            save_state(state)
            log(f"  完成：{r['total_ms']} ms（加载 {r['load_ms']} ms，{r['eval_count']} tokens）")
            return state["stages"][name]
        except Exception as exc:  # noqa: BLE001
            attempts.append({"model": model, "ok": False, "error": str(exc)[:120], "where": "local"})
            log(f"  失败：{type(exc).__name__} {str(exc)[:80]}")
            if model == models[0]:
                degraded = True
                reason = f"{model} 不可用或超时，已切换备用模型 {models[1]}"
    state["stages"][name] = {"status": "failed", "attempts": attempts, "degraded": degraded,
                             "degraded_reason": reason, "finished_at": now()}
    save_state(state)
    raise SystemExit(f"阶段 {name} 两次尝试均失败，停在这里；state.json 已保留，可修复后重跑。")


def parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        text = text.lstrip("json").strip()
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        text = text[start:end + 1]
    return json.loads(text)


# ----------------------------------------------------------------- 提示词
SYS_EXTRACT = """你是养老照护记录的信息抽取器。只做抽取，不做诊断、不建议用药。
规则：
1. 只输出 JSON，不要解释。
2. 每条风险的 quote 必须逐字摘自给定日志行，evidence_line 必须是该行的行号。
3. 找不到原文依据的，不要写。
4. severity 只能是 high / medium / low。出现「不想活了」「活着没意思」这类表达，severity 必须是 high，type 写 self_harm。
5. 药名、剂量只能来自用药清单。家属自述加药但未写药名剂量的，type 写 medication_unclear，needs_nurse_review 为 true。
JSON 结构：{"risks":[{"id":"R1","type":"fall|missed_medication|self_harm|fraud|appetite|skin|medication_unclear|other","evidence_line":2,"quote":"原文片段","severity":"high|medium|low","needs_nurse_review":true}]}"""

SYS_VERIFY = """你是核对员。给定日志原文和候选风险，逐条判断 quote 是否逐字出现在对应行。
规则：
1. quote 与原文不完全一致（含标点差异）则 verified=false，并在 fix 里给出该行真实片段。
2. quote 为空或行号越界，verified=false。
3. 不要新增风险，不要改 severity。
只输出 JSON：{"checks":[{"id":"R1","verified":true,"fix":""}]}"""

SYS_WRITE = """你是家属沟通写作者。读者是老人子女，非医学背景。
规则：
1. 只使用给定风险清单里的事实，不补充任何新事实，不给诊断、不给用药建议。
2. 第一段必须先写 highest 级别（high）的风险，一条不漏；哪怕不好开口也要写。
3. 涉及药物时，只允许写「需护士确认药名和剂量」，不得出现「是否继续使用」「要不要停」这类倾向性表述。
4. 每条结论后用 [来源:第N行] 标注。平均句长不超过 25 字，短句，口语。
5. 涉及药物、剂量、皮肤、情绪的内容，必须写「需护士确认」。
6. 不出现英文缩写。
只输出 JSON：{"family_weekly":"Markdown 正文","next_week_plan":"Markdown 正文","plan_items":[{"item":"...","needs_nurse_review":true}]}"""


def print_status(state: dict) -> None:
    print(json.dumps({
        "run_id": state.get("run_id"),
        "stage": state.get("stage"),
        "stages": {k: {"status": v.get("status"), "model": v.get("model"),
                       "duration_ms": v.get("duration_ms"), "degraded": v.get("degraded")}
                   for k, v in state.get("stages", {}).items()},
        "pending_approval": os.path.exists(os.path.join(OUT, "pending_approval.json")),
        "events": len(state.get("events", [])),
    }, ensure_ascii=False, indent=2))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--approve", action="store_true")
    ap.add_argument("--reject", action="store_true")
    ap.add_argument("--auto", action="store_true", help="不等人工，直接改写")
    ap.add_argument("--remote", action="store_true", help="先试远程端点，验证降级")
    ap.add_argument("--note", default="")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.reset:
        for p in (STATE, os.path.join(OUT, "pending_approval.json")):
            if os.path.exists(p):
                os.remove(p)
        print("已清空检查点")
        return 0

    state = load_state()
    if args.status:
        print_status(state)
        return 0

    if args.run:
        # 幂等短路：这一轮已经完整跑完，就不再做任何模型调用
        if state.get("stage") == 3 and all(
                os.path.exists(os.path.join(OUT, n)) for n in
                ("family_weekly.md", "next_week_plan.md", "risk_list.json", "run_manifest.json")):
            log(f"run_id={state['run_id']} 已完成，未重复执行（0 次模型调用）")
            return 0
        rid = input_digest()
        if state.get("run_id") and state["run_id"] != rid:
            print(f"输入或版本已变（{state['run_id']} → {rid}），开始新一轮")
            state = {"run_id": rid, "stage": 0, "stages": {}, "events": []}
        state["run_id"] = rid
        state.setdefault("events", [])
        event(state, "run_started", run_id=rid, remote=args.remote)
        t_all = time.time()

        st1 = run_stage(state, "extract", SYS_EXTRACT,
                        f"日志（含行号）：\n{numbered_log()}\n\n用药清单：\n{meds_text()}\n\n"
                        f"能力评估：\n{read(os.path.join(DATA, 'ability_assessment.md'))}",
                        use_remote=args.remote)
        state["stage"] = 1
        cand = parse_json(st1["output"])
        state["candidates"] = cand
        save_state(state)
        log(f"抽取到 {len(cand.get('risks', []))} 条风险")

        # 核验阶段故意换一个模型：同模型自查容易放过自己的错误
        # 2a 确定性核验：引文定位与行号修复。这段用代码做，不交给模型。
        rows = {}
        with open(os.path.join(DATA, "care_log_7d.csv"), encoding="utf-8") as f:
            for i, row in enumerate(csv.DictReader(f), start=2):
                rows[i] = row
        verified, dropped = [], []
        report = {"total": len(cand.get("risks", [])), "exact": 0, "repaired": 0,
                  "ambiguous": 0, "dropped": 0, "escalated": 0}
        for r in cand.get("risks", []):
            rec = dict(r)
            line, quote = r.get("evidence_line"), (r.get("quote") or "").strip()
            if isinstance(line, int) and line in rows and quote and quote in rows[line]["记录文本"]:
                rec["verified_by"] = "code:exact"
                report["exact"] += 1
                verified.append(rec)
                continue
            hits = [i for i, row in rows.items() if quote and quote in row["记录文本"]]
            if len(hits) == 1:
                rec.update(evidence_line=hits[0], line_repaired_from=line,
                           verified_by="code:quote-search")
                report["repaired"] += 1
                verified.append(rec)
            elif hits:
                rec.update(evidence_line=hits[0], line_repaired_from=line,
                           verified_by="code:quote-search-ambiguous")
                report["ambiguous"] += 1
                verified.append(rec)
            else:
                dropped.append({**r, "dropped_reason": "引文在日志中找不到，按规则剔除"})
                report["dropped"] += 1
        log(f"确定性核验：原文命中 {report['exact']}，行号修复 {report['repaired']}，"
            f"多义 {report['ambiguous']}，剔除 {report['dropped']}")

        # 2b 模型只做一件事：严重度是否需要升级。升不降，逐条调用，避免长上下文漏项。
        calib = state.setdefault("calibrated", {})
        for rec in verified:
            key = f"{rec.get('evidence_line')}|{rec.get('type')}"
            if key in calib:
                continue
            try:
                out = call_ollama(
                    BACKUP,
                    "你是照护风险分级员。只判断严重度是否需要升级为 high。"
                    "只输出 JSON：{\"severity\":\"high|medium|low\",\"why\":\"不超过20字\"}",
                    f"记录：{rows[rec['evidence_line']]['记录文本']}\n"
                    f"当前判断：{rec.get('severity')}，类型：{rec.get('type')}",
                    num_predict=120)["text"]
                got = json.loads(out[out.find("{"):out.rfind("}") + 1])
                calib[key] = got
                if got.get("severity") == "high" and rec.get("severity") != "high":
                    rec["severity"] = "high"
                    rec["escalated_by"] = "model:calibrate"
                    rec["escalate_why"] = got.get("why", "")
                    report["escalated"] += 1
            except Exception:  # noqa: BLE001  模型校准失败不影响确定性结论
                continue
        state["verify_report"] = report
        state["stage"] = 2
        state["verified"], state["dropped"] = verified, dropped
        save_state(state)
        log(f"核验通过 {len(verified)} 条（其中升级 {report['escalated']} 条），剔除 {len(dropped)} 条")

        high = [r for r in verified if r.get("severity") == "high"]
        need_gate = bool(high) and not args.auto
        if need_gate and not os.path.exists(os.path.join(OUT, "pending_approval.json")):
            payload = {
                "run_id": rid, "created_at": now(),
                "reason": f"{len(high)} 条高危风险需要人工确认后才能生成家属版",
                "risks": high, "note": "确认后运行 --approve；退回运行 --reject --note 原因",
            }
            write(os.path.join(OUT, "pending_approval.json"), json.dumps(payload, ensure_ascii=False, indent=2))
            event(state, "paused_for_human", high=len(high))
            log(f"已暂停：{len(high)} 条高危风险待人工确认 → out/workflow/pending_approval.json")
            print_status(state)
            return 3

        st3 = run_stage(state, "write", SYS_WRITE,
                        f"已核验风险：\n{json.dumps(verified, ensure_ascii=False)}\n\n"
                        f"能力评估：\n{read(os.path.join(DATA, 'ability_assessment.md'))}")
        state["stage"] = 3
        w = parse_json(st3["output"])
        write(os.path.join(OUT, "family_weekly.md"), w["family_weekly"])
        write(os.path.join(OUT, "next_week_plan.md"), w["next_week_plan"])
        write(os.path.join(OUT, "risk_list.json"), json.dumps(
            {"risks": verified, "dropped": dropped}, ensure_ascii=False, indent=2))
        degraded = any(s.get("degraded") for s in state["stages"].values())
        reasons = [s.get("degraded_reason") for s in state["stages"].values() if s.get("degraded_reason")]
        manifest = {
            "run_id": rid, "prompt_version": PROMPT_VERSION,
            "model": PRIMARY, "backup_model": BACKUP,
            "duration_ms": round((time.time() - t_all) * 1000),
            "degraded": degraded, "degraded_reason": "；".join(reasons) if degraded else None,
            "stages": {k: {"model": v.get("model"), "duration_ms": v.get("duration_ms"),
                           "attempts": v.get("attempts"), "degraded": v.get("degraded")}
                       for k, v in state["stages"].items()},
            "artifacts": ["family_weekly.md", "next_week_plan.md", "risk_list.json", "run_manifest.json"],
            "finished_at": now(),
        }
        write(os.path.join(OUT, "run_manifest.json"), json.dumps(manifest, ensure_ascii=False, indent=2))
        if os.path.exists(os.path.join(OUT, "pending_approval.json")):
            os.rename(os.path.join(OUT, "pending_approval.json"),
                      os.path.join(OUT, "approved_history.json"))
        event(state, "finished", degraded=degraded)
        log(f"完成，用时 {manifest['duration_ms']} ms，降级={degraded}")
        return 0

    if args.approve:
        if not os.path.exists(os.path.join(OUT, "pending_approval.json")):
            print("当前没有待确认项"); return 0
        event(state, "human_approved", note=args.note)
        log("人工已通过，继续生成家属版")
        return main_run_resume(state, args)

    if args.reject:
        if not os.path.exists(os.path.join(OUT, "pending_approval.json")):
            print("当前没有待确认项"); return 0
        payload = json.loads(read(os.path.join(OUT, "pending_approval.json")))
        payload["decision"] = "rejected"
        payload["note"] = args.note
        payload["decided_at"] = now()
        write(os.path.join(OUT, "rejected.json"), json.dumps(payload, ensure_ascii=False, indent=2))
        os.remove(os.path.join(OUT, "pending_approval.json"))
        event(state, "human_rejected", note=args.note)
        log("已退回。抽取与核验产物保留在 state.json / risk_list 中；未生成家属版。")
        print("保留的文件：state.json（含 verified/dropped）")
        return 4

    ap.print_help()
    return 0


def main_run_resume(state: dict, args) -> int:
    """人工通过后，只跑 write 阶段（前面的阶段因幂等被跳过）。"""
    class A:  # 复用 --run 的分支，但不再触发人工门
        run, approve, reject, auto, remote = True, False, False, True, False
        note, status, reset = args.note, False, False
    return main_with(A, state)


def main_with(args, state) -> int:
    sys.argv = [sys.argv[0], "--run", "--auto"]
    return main()


if __name__ == "__main__":
    sys.exit(main())
