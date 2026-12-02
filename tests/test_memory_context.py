"""Local, non-network acceptance tests for Shared Agent Memory."""

from __future__ import annotations

import codecs
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = ROOT / "skills" / "agent-context-bridge"
MEMORY = SKILL_ROOT / "scripts" / "memory_context.py"
DEEPSEEK = SKILL_ROOT / "scripts" / "dispatch_deepseek.py"


def run(*args: str, expect: int = 0) -> subprocess.CompletedProcess[str]:
    result = subprocess.run([sys.executable, *args], text=True, capture_output=True, check=False)
    if result.returncode != expect:
        raise AssertionError(f"command returned {result.returncode}, expected {expect}\nstdout: {result.stdout}\nstderr: {result.stderr}")
    return result


class SharedAgentMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        run(str(MEMORY), "init", "--root", str(self.root))
        self.store = self.root / ".agent-memory"
        state = json.loads((self.store / "state.json").read_text(encoding="utf-8"))
        state.update({"task_id": "test-task", "goal": "Test portable memory"})
        (self.store / "state.json").write_bytes(codecs.BOM_UTF8 + json.dumps(state).encode("utf-8"))

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_handoff_filters_private_memory_and_respects_budget(self) -> None:
        events = [
            {"id": f"evt_{index}", "at": "2026-01-01T00:00:00Z", "kind": "agent", "actor": "codex", "task_id": "test-task", "content": "x" * 1000, "artifacts": [], "parent_id": None}
            for index in range(6)
        ]
        memories = [
            {"id": "public", "scope": "project", "kind": "fact", "claim": "share", "sources": [], "confidence": "high"},
            {"id": "private", "scope": "agent_private", "kind": "fact", "claim": "do not share", "sources": [], "confidence": "high"},
        ]
        (self.store / "events.jsonl").write_text("\n".join(json.dumps(item) for item in events) + "\n", encoding="utf-8")
        (self.store / "memories.jsonl").write_text("\n".join(json.dumps(item) for item in memories) + "\n", encoding="utf-8")

        result = run(str(MEMORY), "handoff", "--root", str(self.root), "--recipient", "deepseek", "--question", "Review", "--token-budget", "600")
        packet = json.loads(Path(result.stdout.strip()).read_text(encoding="utf-8"))

        self.assertLessEqual(packet["context_budget"]["estimated_tokens"], 600)
        self.assertNotIn("private", [memory["id"] for memory in packet["relevant_memories"]])

    def test_merge_normalizes_version_and_rejects_stale_report(self) -> None:
        report = {
            "task_id": "test-task", "worker": "deepseek", "based_on_version": "0",
            "outcome": "completed", "summary": "Passed", "findings": [], "changes": [],
            "verification": ["local test"], "open_questions": [], "recommended_next_action": "",
        }
        report_path = self.root / "report.json"
        report_path.write_bytes(codecs.BOM_UTF8 + json.dumps(report).encode("utf-8"))

        run(str(MEMORY), "merge-report", "--root", str(self.root), "--worker", "deepseek", "--report", str(report_path))
        updated = json.loads((self.store / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(updated["version"], 1)
        self.assertEqual(len(updated["done"]), 1)
        stale = run(str(MEMORY), "merge-report", "--root", str(self.root), "--worker", "deepseek", "--report", str(report_path), expect=1)
        self.assertIn("state version changed", stale.stderr)

    def test_deepseek_adapter_requires_opt_in_and_rejects_secrets(self) -> None:
        clean = self.root / "clean.json"
        clean.write_text(json.dumps({"task_id": "test-task"}), encoding="utf-8")
        dry_run = run(str(DEEPSEEK), "--handoff", str(clean), "--output", str(self.root / "report.json"), "--dry-run")
        self.assertIn("would_upload_to", dry_run.stdout)
        no_consent = run(str(DEEPSEEK), "--handoff", str(clean), "--output", str(self.root / "report.json"), expect=1)
        self.assertIn("--allow-upload", no_consent.stderr)

        secret = self.root / "secret.json"
        secret.write_text(json.dumps({"api_key": "sk-example-not-a-real-secret"}), encoding="utf-8")
        rejected = run(str(DEEPSEEK), "--handoff", str(secret), "--output", str(self.root / "report.json"), "--dry-run", expect=1)
        self.assertIn("no request was sent", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
