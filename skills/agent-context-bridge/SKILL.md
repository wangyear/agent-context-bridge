---
name: agent-context-bridge
description: Manage rolling context summaries, shared task state, and model-neutral handoffs when several agents or model providers collaborate on one long-running task. Use for agent-memory design, context compaction, cross-model continuation, or dispatching work to another configured agent.
---

# Shared Agent Memory

Treat the chat client as a view, not the source of truth. Keep portable task knowledge in the project so a replacement agent can continue without the original provider's private session, hidden instructions, or reasoning trace.

## Start or resume

Use `.agent-memory/` at the project root unless the project already names an equivalent location. Run `scripts/memory_context.py init --root <project-root>` when it is absent. Read `state.json` first, then only the recent events and memories relevant to the current task.

Keep four distinct records:

- `events.jsonl`: append-only source events: user input, assistant outcome, tool result, or worker report.
- `state.json`: the small operational truth: goal, constraints, decisions, completed work, open questions, next actions, and current artifact references.
- `memories.jsonl`: durable, independently useful facts or decisions with source IDs, scope, confidence, timestamps, and supersession links.
- `handoffs/`: compact, model-neutral packets for a new agent or provider.

Read [the contract](references/contract.md) before creating the store, resolving conflicting writes, or dispatching another agent.

## Compact without losing recoverability

Keep a bounded working context: current `state.json`, the most recent task-relevant events, and retrieved memories. When the event budget is reached or a meaningful phase ends, update `state.json` from the new events and promote only durable facts to `memories.jsonl`. Keep the raw events; summaries are indexes, not replacements.

Use the context builder to create a portable packet:

```powershell
python <skill-path>/scripts/memory_context.py handoff --root <project-root> --recipient deepseek --question "<next task>"
```

The output contains only task facts, evidence references, current files, and a concrete next request. Do not represent hidden reasoning or a provider's internal session state as transferable context.

## Share work with another agent

Before dispatching, create a handoff and specify a narrow deliverable, allowed side effects, and acceptance check. The worker returns a structured report rather than rewriting shared state directly. Review it against its cited artifacts, then ingest the report:

```powershell
python <skill-path>/scripts/memory_context.py ingest-report --root <project-root> --worker deepseek --report <report.json>
```

Only perform a real external dispatch when a configured CLI or API credential is available. If it is unavailable, produce the handoff packet and say that the receiving terminal must run it; never claim a worker result that was not received.

For a DeepSeek API worker, set `DEEPSEEK_API_KEY` outside the project and run:

```powershell
python <skill-path>/scripts/dispatch_deepseek.py --handoff <handoff.json> --output <report.json>
```

The adapter is a stateless remote analysis call: it cannot read your files, run commands, or make edits. Use it for a handoff-based review or planning draft, not for executed work. It refuses suspected credentials or private-scoped data; inspect the destination with `--dry-run`, then explicitly add `--allow-upload` to make a network request. Inspect the returned report before merging it:

```powershell
python <skill-path>/scripts/memory_context.py merge-report --root <project-root> --worker deepseek --report <report.json>
```

For parallel workers, assign task IDs and file ownership. Send their reports to one coordinator, which serializes event ingestion and state merges behind the version check. Preserve competing claims as separate memories until evidence resolves them.

## Provider routing

Keep all persistent records and handoff packets provider-neutral. Codex, DeepSeek, or another agent can read and write the same store through this contract; a model-specific adapter is needed only when connecting to a provider API. The included DeepSeek adapter is analysis-only, not an agent-runtime adapter.

## Completion

Before reporting completion, ensure `state.json` identifies the achieved outcome, verification evidence, remaining risks, and the next action (or explicitly says none). A future agent must be able to resume from the latest handoff without reading the full transcript.
