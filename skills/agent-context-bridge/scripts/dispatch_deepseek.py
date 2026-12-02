#!/usr/bin/env python3
"""Dispatch a model-neutral handoff to DeepSeek's OpenAI-compatible chat API."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


SYSTEM = """You are a remote analysis worker. You have no filesystem, terminal, browser, or tool access.
Analyze only the handoff packet. Do not claim to have run commands, read unprovided artifacts,
or changed files. Put empty arrays in changes and verification unless the handoff itself contains
the evidence.
Return one valid JSON object and no Markdown. Its fields must be: task_id, worker,
based_on_version, outcome (completed|partial|blocked), summary, findings (each with
claim and evidence), changes, verification, open_questions, recommended_next_action.
"""

REQUIRED = {"task_id", "worker", "based_on_version", "outcome", "summary", "findings", "changes", "verification", "open_questions", "recommended_next_action"}
SECRET_KEY = re.compile(r"(?:api[_-]?key|secret|password|authorization|credential|access[_-]?token|refresh[_-]?token|^token$)", re.I)
SECRET_VALUE = re.compile(r"(?:sk-|ds-|bearer\s+)[A-Za-z0-9._-]{8,}", re.I)


def response_json(content: str) -> dict:
    content = content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    value = json.loads(content)
    missing = REQUIRED.difference(value)
    if missing:
        raise ValueError(f"worker report missing: {', '.join(sorted(missing))}")
    if isinstance(value["based_on_version"], bool):
        raise ValueError("based_on_version must be an integer")
    value["based_on_version"] = int(value["based_on_version"])
    if not isinstance(value["task_id"], str) or not isinstance(value["worker"], str):
        raise ValueError("task_id and worker must be strings")
    if value["outcome"] not in {"completed", "partial", "blocked"}:
        raise ValueError("invalid outcome")
    for field in ("findings", "changes", "verification", "open_questions"):
        if not isinstance(value[field], list):
            raise ValueError(f"{field} must be an array")
    if not isinstance(value["summary"], str) or not isinstance(value["recommended_next_action"], str):
        raise ValueError("summary and recommended_next_action must be strings")
    return value


def unsafe_paths(value: object, path: str = "$") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        if value.get("scope") == "agent_private":
            found.append(path + ".scope")
        for key, child in value.items():
            if SECRET_KEY.search(str(key)):
                found.append(f"{path}.{key}")
            found.extend(unsafe_paths(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(unsafe_paths(child, f"{path}[{index}]"))
    elif isinstance(value, str) and SECRET_VALUE.search(value):
        found.append(path)
    return found


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--handoff", required=True, help="Path from memory_context.py handoff")
    parser.add_argument("--output", required=True, help="Where to write the worker report")
    parser.add_argument("--model", default="deepseek-chat")
    parser.add_argument("--endpoint", default="https://api.deepseek.com/chat/completions")
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--allow-upload", action="store_true", help="Explicitly approve sending the inspected handoff to DeepSeek")
    parser.add_argument("--dry-run", action="store_true", help="Validate the handoff and print the destination without sending it")
    args = parser.parse_args()

    handoff = json.loads(Path(args.handoff).read_text(encoding="utf-8-sig"))
    unsafe = unsafe_paths(handoff)
    if unsafe:
        raise SystemExit("handoff may contain private data or credentials at: " + ", ".join(unsafe[:8]) + "; no request was sent")
    if args.dry_run:
        print(json.dumps({"would_upload_to": args.endpoint, "model": args.model, "handoff": str(Path(args.handoff).resolve())}, ensure_ascii=False))
        return
    if not args.allow_upload:
        raise SystemExit("refusing external upload without --allow-upload; use --dry-run to inspect the destination")
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        raise SystemExit("DEEPSEEK_API_KEY is not set; no request was sent.")
    payload = {
        "model": args.model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(handoff, ensure_ascii=False)},
        ],
    }
    request = Request(
        args.endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=args.timeout) as reply:
            body = json.loads(reply.read().decode("utf-8"))
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:1000]
        raise SystemExit(f"DeepSeek returned HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise SystemExit(f"DeepSeek request failed: {error.reason}") from error

    try:
        content = body["choices"][0]["message"]["content"]
        report = response_json(content)
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise SystemExit(f"DeepSeek response was not a valid worker report: {error}") from error
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
