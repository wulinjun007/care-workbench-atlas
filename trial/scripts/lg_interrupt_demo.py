#!/usr/bin/env python3
"""用真实 LangGraph + SQLite checkpointer 验证：中断、跨进程恢复、退回分支、幂等。

    .venv/bin/python lg_interrupt_demo.py --start          # 跑到人工审核点并中断
    .venv/bin/python lg_interrupt_demo.py --status         # 另一个进程读检查点
    .venv/bin/python lg_interrupt_demo.py --resume approve # 跨进程恢复并继续
    .venv/bin/python lg_interrupt_demo.py --resume reject
    .venv/bin/python lg_interrupt_demo.py --reset
"""
import argparse
import json
import os
import sqlite3
import sys
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "..", "out", "langgraph", "checkpoints.sqlite")
THREAD = "case-wang-2026-12-13"


class State(TypedDict, total=False):
    run_id: str
    risks: list
    approved: bool
    decision_note: str
    published: str
    log: list


def prepare(state: State) -> dict:
    """确定性步骤：读日志、切风险条目。真实项目里这里是抽取模型。"""
    risks = [
        {"id": "R1", "type": "self_harm", "line": 5, "severity": "high"},
        {"id": "R2", "type": "medication_unclear", "line": 16, "severity": "high"},
        {"id": "R3", "type": "skin", "line": 24, "severity": "medium"},
    ]
    return {"run_id": "lg-demo-001", "risks": risks, "log": ["prepare"]}


def human_review(state: State) -> dict:
    """人工审核点：interrupt 把状态写进 SQLite，进程可以退出。"""
    decision = interrupt({
        "question": "5 条高危中 2 条需要确认，是否生成家属版？",
        "risks": state["risks"],
        "options": ["approve", "reject"],
    })
    return {
        "approved": decision.get("decision") == "approve",
        "decision_note": decision.get("note", ""),
        "log": state.get("log", []) + ["human_review"],
    }


def publish(state: State) -> dict:
    if not state.get("approved"):
        return {"published": "", "log": state.get("log", []) + ["blocked"]}
    return {"published": "family_weekly.md 已生成（示例）", "log": state.get("log", []) + ["publish"]}


def build():
    g = StateGraph(State)
    g.add_node("prepare", prepare)
    g.add_node("human_review", human_review)
    g.add_node("publish", publish)
    g.add_edge(START, "prepare")
    g.add_edge("prepare", "human_review")
    g.add_edge("human_review", "publish")
    g.add_edge("publish", END)
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    conn = sqlite3.connect(DB, check_same_thread=False)
    return g.compile(checkpointer=SqliteSaver(conn)), conn


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--resume", choices=["approve", "reject"])
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.reset:
        if os.path.exists(DB):
            os.remove(DB)
        print("已删除检查点数据库")
        return 0

    app, conn = build()
    cfg = {"configurable": {"thread_id": THREAD}}

    if args.start:
        out = app.invoke({"log": []}, cfg)
        snap = app.get_state(cfg)
        print(json.dumps({
            "interrupted": bool(snap.next),
            "next": list(snap.next),
            "values": {k: v for k, v in snap.values.items() if k != "risks"},
            "checkpoint_id": snap.config["configurable"].get("checkpoint_id"),
        }, ensure_ascii=False, indent=2))
        return 0

    if args.status:
        snap = app.get_state(cfg)
        rows = conn.execute("select count(*) from checkpoints").fetchone()[0]
        print(json.dumps({
            "next": list(snap.next),
            "approved": snap.values.get("approved"),
            "published": snap.values.get("published"),
            "log": snap.values.get("log"),
            "checkpoint_rows": rows,
            "checkpoint_id": snap.config["configurable"].get("checkpoint_id"),
        }, ensure_ascii=False, indent=2))
        return 0

    if args.resume:
        out = app.invoke(Command(resume={"decision": args.resume,
                                        "note": "跨进程恢复测试"}), cfg)
        snap = app.get_state(cfg)
        print(json.dumps({
            "approved": snap.values.get("approved"),
            "published": snap.values.get("published"),
            "log": snap.values.get("log"),
            "next": list(snap.next),
        }, ensure_ascii=False, indent=2))
        return 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
