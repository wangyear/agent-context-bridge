#!/usr/bin/env python3
"""Create a small portable shared-memory store and model-neutral handoffs."""

from __future__ import annotations

import argparse
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def store(root: str) -> Path:
    return Path(root).resolve() / ".agent-memory"


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as error:
        raise SystemExit(f"memory store is not initialized: missing {path}; run init first") from error
    if not isinstance(value, dict):
        raise SystemExit(f"expected a JSON object in {path}")
    return value


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def require_store(directory: Path) -> None:
    missing = [name for name in ("state.json", "events.jsonl", "memories.jsonl") if not (directory / name).exists()]
    if missing:
        raise SystemExit(f"memory store is not initialized ({', '.join(missing)} missing); run init first")


def init(args: argparse.Namespace) -> None:
    directory = store(args.root)
    (directory / "handoffs").mkdir(parents=True, exist_ok=True)
    state = directory / "state.json"
    if not state.exists():
        initial = {"version": 0, "task_id": "", "goal": "", "constraints": [], "decisions": [], "done": [], "open_questions": [], "next_actions": [], "active_artifacts": [], "updated_at": now()}
        write_json(state, initial)
    for filename in ("events.jsonl", "memories.jsonl"):
        (directory / filename).touch(exist_ok=True)
    print(directory)


def lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def report_is_valid(report: dict) -> None:
    required = {"task_id", "worker", "based_on_version", "outcome", "summary", "findings", "changes", "verification", "open_questions", "recommended_next_action"}
    missing = required.difference(report)
    if missing:
        raise SystemExit(f"worker report missing: {', '.join(sorted(missing))}")
    if not isinstance(report["task_id"], str) or not isinstance(report["worker"], str):
        raise SystemExit("worker report task_id and worker must be strings")
    if isinstance(report["based_on_version"], bool):
        raise SystemExit("worker report based_on_version must be an integer")
    try:
        report["based_on_version"] = int(report["based_on_version"])
    except (TypeError, ValueError) as error:
        raise SystemExit("worker report based_on_version must be an integer") from error
    if report["outcome"] not in {"completed", "partial", "blocked"}:
        raise SystemExit("worker report outcome must be completed, partial, or blocked")
    for name in ("findings", "changes", "verification", "open_questions"):
        if not isinstance(report[name], list):
            raise SystemExit(f"worker report {name} must be an array")
    if not isinstance(report["summary"], str) or not isinstance(report["recommended_next_action"], str):
        raise SystemExit("worker report summary and recommended_next_action must be strings")


def estimate_tokens(value: object) -> int:
    return (len(json.dumps(value, ensure_ascii=False)) + 3) // 4


def handoff(args: argparse.Namespace) -> None:
    directory = store(args.root)
    require_store(directory)
    state = read_json(directory / "state.json")
    events = lines(directory / "events.jsonl")[-args.recent_events :]
    memories = [memory for memory in lines(directory / "memories.jsonl") if memory.get("scope") != "agent_private"][-args.memories :]
    packet = {"recipient": args.recipient, "created_at": now(), "task_id": state.get("task_id"), "based_on_version": state.get("version"), "task_state": state, "recent_events": events, "relevant_memories": memories, "request": args.question, "return_format": "worker-report-v1"}
    while estimate_tokens(packet) > args.token_budget and packet["recent_events"]:
        packet["recent_events"].pop(0)
    while estimate_tokens(packet) > args.token_budget and packet["relevant_memories"]:
        packet["relevant_memories"].pop(0)
    packet["context_budget"] = {"token_budget": args.token_budget, "estimated_tokens": estimate_tokens(packet)}
    if packet["context_budget"]["estimated_tokens"] > args.token_budget:
        raise SystemExit("task state alone exceeds the token budget; compact state.json before creating a handoff")
    output = directory / "handoffs" / f"{args.recipient}-{stamp()}-{uuid.uuid4().hex[:8]}.json"
    write_json(output, packet)
    print(output)


def ingest_report(args: argparse.Namespace) -> None:
    directory = store(args.root)
    require_store(directory)
    report = read_json(Path(args.report))
    state = read_json(directory / "state.json")
    report_is_valid(report)
    if report["worker"] != args.worker:
        raise SystemExit(f"worker mismatch: report={report['worker']} argument={args.worker}")
    if state.get("task_id") and report["task_id"] != state["task_id"]:
        raise SystemExit(f"task mismatch: report={report['task_id']} state={state['task_id']}")
    if report.get("based_on_version") != state.get("version"):
        raise SystemExit(f"state version changed: report={report.get('based_on_version')} current={state.get('version')}; reconcile before ingesting")
    event = {"id": f"evt_{stamp()}_{uuid.uuid4().hex[:10]}", "at": now(), "kind": "worker_report", "actor": args.worker, "task_id": report["task_id"], "content": report["summary"], "artifacts": report["changes"], "parent_id": None, "report": report}
    with (directory / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    print(event["id"])


def merge_report(args: argparse.Namespace) -> None:
    directory = store(args.root)
    require_store(directory)
    report = read_json(Path(args.report))
    state = read_json(directory / "state.json")
    report_is_valid(report)
    if report["worker"] != args.worker or (state.get("task_id") and report["task_id"] != state["task_id"]):
        raise SystemExit("report worker or task does not match the active state")
    if report["based_on_version"] != state.get("version"):
        raise SystemExit(f"state version changed: report={report['based_on_version']} current={state.get('version')}; reconcile before merging")
    for question in report["open_questions"]:
        if question not in state["open_questions"]:
            state["open_questions"].append(question)
    action = report["recommended_next_action"]
    if action and action not in state["next_actions"]:
        state["next_actions"].append(action)
    if report["outcome"] == "completed":
        state["done"].append({"claim": report["summary"], "evidence": report["verification"] + report["changes"]})
    state["version"] = int(state.get("version", 0)) + 1
    state["updated_at"] = now()
    write_json(directory / "state.json", state)
    print(state["version"])


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    init_parser = commands.add_parser("init")
    init_parser.add_argument("--root", required=True)
    init_parser.set_defaults(func=init)
    handoff_parser = commands.add_parser("handoff")
    handoff_parser.add_argument("--root", required=True)
    handoff_parser.add_argument("--recipient", required=True)
    handoff_parser.add_argument("--question", required=True)
    handoff_parser.add_argument("--recent-events", type=int, default=12)
    handoff_parser.add_argument("--memories", type=int, default=20)
    handoff_parser.add_argument("--token-budget", type=int, default=6000)
    handoff_parser.set_defaults(func=handoff)
    report_parser = commands.add_parser("ingest-report")
    report_parser.add_argument("--root", required=True)
    report_parser.add_argument("--worker", required=True)
    report_parser.add_argument("--report", required=True)
    report_parser.set_defaults(func=ingest_report)
    merge_parser = commands.add_parser("merge-report")
    merge_parser.add_argument("--root", required=True)
    merge_parser.add_argument("--worker", required=True)
    merge_parser.add_argument("--report", required=True)
    merge_parser.set_defaults(func=merge_report)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
