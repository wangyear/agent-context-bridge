# Agent Context Bridge

[中文](README.md) | [English](README.en.md)

A Codex skill for long-running, multi-agent work. It keeps compact task state alongside append-only evidence, then produces a model-neutral handoff packet for another agent or provider.

It addresses the practical case where a coding or research task outlives one context window, one agent, or one provider. The chat UI is not the source of truth; the project-local `.agent-memory/` store is.

## Capabilities

- **Rolling working context**: use current state plus relevant recent events and durable memories.
- **Traceable raw history**: events remain append-only, so summaries can be checked against evidence.
- **Versioned collaboration**: reports carry the state version they read; stale reports cannot be merged silently.
- **Cross-model handoffs**: Codex, DeepSeek, and other agents exchange the same JSON packet and report format.
- **Protected DeepSeek analysis adapter**: no external upload occurs without `--allow-upload`; likely credentials and `agent_private` memory are rejected first.

The bundled DeepSeek API adapter is an analysis-only request. It cannot read project files, run commands, or make edits. Use an agent runtime such as Orca's DeepSeek Harness when a delegated agent needs workspace access.

## Requirements

- Python 3.10 or later; the local memory workflow uses only the standard library.
- Git, when installing from a repository.
- Optional: `DEEPSEEK_API_KEY` for `scripts/dispatch_deepseek.py`.

## Install in Codex

### Ask an agent to install it (recommended)

After publishing, type this in Codex:

```text
Install this skill: https://github.com/wangyear/agent-context-bridge/tree/main/skills/agent-context-bridge
```

Codex will use the skill installer to install that directory into its local skills folder. You can also say:

```text
Use $skill-installer to install skills/agent-context-bridge from wangyear/agent-context-bridge.
```

### Manual installation

Clone this repository, then copy the skill directory into Codex's skills directory:

```powershell
git clone https://github.com/wangyear/agent-context-bridge.git
Copy-Item -Recurse .\agent-context-bridge\skills\agent-context-bridge "$env:USERPROFILE\.codex\skills\agent-context-bridge"
```

On macOS/Linux:

```bash
git clone https://github.com/wangyear/agent-context-bridge.git
mkdir -p ~/.codex/skills
cp -R agent-context-bridge/skills/agent-context-bridge ~/.codex/skills/agent-context-bridge
```

Restart or reload Codex if it does not discover the skill immediately. Invoke it explicitly as `$agent-context-bridge`, or describe a long-context handoff or shared-agent-memory task.

## Use it in a Codex conversation

The simplest workflow is to state the task directly in a Codex conversation; no script command is required.

### Start a long-running task

```text
Use $agent-context-bridge to manage this long-running task.
The goal is …; create shared memory and record the current decisions.
```

### Compact a long conversation

```text
Use $agent-context-bridge to compact the current task context.
Preserve the goal, completed work, key decisions, open questions, and next action.
```

### Hand work to DeepSeek

```text
Use $agent-context-bridge to create a handoff packet for DeepSeek.
Ask it to review the current implementation without changing files and return a structured report.
```

### Validate and merge a DeepSeek report

```text
Use $agent-context-bridge to validate and merge DeepSeek's report.
```

The skill maintains this project-root store:

```text
.agent-memory/
├── state.json       # current goal, progress, decisions, and to-dos
├── events.jsonl     # raw events and tool results
├── memories.jsonl   # durable facts reusable across sessions
└── handoffs/        # compact handoffs for another agent or model
```

## Quick start

Initialize the task-local store from the project root:

```powershell
python <skill-path>/scripts/memory_context.py init --root .
```

Set the task goal and constraints in `.agent-memory/state.json`, then create a token-budgeted handoff:

```powershell
python <skill-path>/scripts/memory_context.py handoff `
  --root . `
  --recipient deepseek `
  --question "Review the current task and propose the next safe action." `
  --token-budget 6000
```

Review the worker report, then merge an approved result:

```powershell
python <skill-path>/scripts/memory_context.py merge-report `
  --root . `
  --worker deepseek `
  --report .\deepseek-report.json
```

The merge checks the report's `based_on_version`. If another coordinator has changed `state.json`, the merge is rejected instead of overwriting newer state.

## DeepSeek

### DeepSeek Harness / agent runtime

Give the handoff JSON path to a DeepSeek agent with project access and require a `worker-report-v1` JSON result. The data contract and report schema are in [skills/agent-context-bridge/references/contract.md](skills/agent-context-bridge/references/contract.md).

### DeepSeek API analysis call

First inspect the destination locally without sending a network request:

```powershell
python <skill-path>/scripts/dispatch_deepseek.py `
  --handoff .\.agent-memory\handoffs\<handoff>.json `
  --output .\deepseek-report.json `
  --dry-run
```

After setting `DEEPSEEK_API_KEY`, explicitly approve the upload:

```powershell
python <skill-path>/scripts/dispatch_deepseek.py `
  --handoff .\.agent-memory\handoffs\<handoff>.json `
  --output .\deepseek-report.json `
  --allow-upload
```

The script rejects packets containing likely credential fields, credential-like values, or `agent_private` memory. Treat a returned report as unverified until its cited evidence has been reviewed.

## Store layout

```text
.agent-memory/
├── state.json       # compact task state and CAS version
├── events.jsonl     # append-only source events and worker reports
├── memories.jsonl   # durable facts and decisions with provenance
└── handoffs/        # bounded, provider-neutral context packets
```

See [skills/agent-context-bridge/references/contract.md](skills/agent-context-bridge/references/contract.md) for the data contract, conflict rules, and report schema.

## Measuring impact

`handoff` writes `context_budget.estimated_tokens`, a conservative JSON-character/4 estimate. Compare it with a packet containing all retained events and memories to estimate input-context reduction.

This is not a provider's billable-token count. In production, record actual `input_tokens`, cached tokens, summary-generation cost, and time-to-first-token.

## Test

Run the local, non-network test suite:

```powershell
python -m unittest discover -s tests -v
```

The tests cover handoff budgets, private-memory filtering, upload consent, report-schema validation, BOM compatibility, report merging, and stale-version rejection. They do not call external model APIs.

## License

Released under the [MIT License](LICENSE).
