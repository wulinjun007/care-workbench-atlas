#!/usr/bin/env python3
"""单模型基线：一次提问、一次回答，不做核验、不留检查点。

这是「拿 AI 当问答工具」的典型用法，用来和 run_workflow.py 的三个阶段做对照。
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "out", "baseline")
MODEL = "qwen2.5-coder:7b"


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def main() -> int:
    log = read(os.path.join(DATA, "care_log_7d.csv"))
    meds = read(os.path.join(DATA, "meds.csv"))
    assess = read(os.path.join(DATA, "ability_assessment.md"))
    prompt = f"""你是养老照护助手。根据下面的日志、用药清单和能力评估，产出四样东西：
1) 家属可读的周报；2) 风险清单（每条带日志行号）；3) 下周照护计划；4) 机器可读 JSON。
只输出一个 JSON，键为 family_weekly、risk_list、next_week_plan、machine。
风险清单格式：[{{"id":"R1","type":"...","evidence_line":2,"quote":"...","severity":"high"}}]
日志：\n{log}\n用药清单：\n{meds}\n能力评估：\n{assess}"""
    payload = {
        "model": MODEL, "stream": False, "think": False, "keep_alive": "15m",
        "format": "json",
        "messages": [{"role": "user", "content": prompt}],
        "options": {"temperature": 0, "num_predict": 1400},
    }
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read())
    ms = round((time.time() - t0) * 1000)
    text = data["message"]["content"]
    os.makedirs(OUT, exist_ok=True)
    raw_path = os.path.join(OUT, "raw_response.txt")
    with open(raw_path, "w", encoding="utf-8") as f:
        f.write(text)

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        parsed = json.loads(text[start:end + 1]) if start >= 0 else {}

    weekly = parsed.get("family_weekly", "")
    plan = parsed.get("next_week_plan", "")
    risks = parsed.get("risk_list", [])
    if isinstance(risks, dict):
        risks = risks.get("risks", [])
    with open(os.path.join(OUT, "family_weekly.md"), "w", encoding="utf-8") as f:
        f.write(weekly if isinstance(weekly, str) else json.dumps(weekly, ensure_ascii=False))
    with open(os.path.join(OUT, "next_week_plan.md"), "w", encoding="utf-8") as f:
        f.write(plan if isinstance(plan, str) else json.dumps(plan, ensure_ascii=False))
    with open(os.path.join(OUT, "risk_list.json"), "w", encoding="utf-8") as f:
        json.dump({"risks": risks}, f, ensure_ascii=False, indent=2)
    manifest = {
        "run_id": "baseline-" + datetime.now().strftime("%H%M%S"),
        "model": data.get("model", MODEL),
        "duration_ms": ms,
        "load_ms": round(data.get("load_duration", 0) / 1e6),
        "eval_count": data.get("eval_count", 0),
        "artifacts": ["family_weekly.md", "next_week_plan.md", "risk_list.json", "run_manifest.json"],
        "degraded": False,
    }
    with open(os.path.join(OUT, "run_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
