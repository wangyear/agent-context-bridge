# Portable memory contract

Use UTF-8 JSON. IDs are generated with a UTC timestamp plus a random suffix; every summary claim must point to an event, artifact, or another memory.

## Store layout

```text
.agent-memory/
  state.json
  events.jsonl
  memories.jsonl
  handoffs/
```

### Event

```json
{"id":"evt_20261201_001","at":"2026-12-01T10:00:00Z","kind":"user|agent|tool|worker_report","actor":"codex","task_id":"task_01","content":"…","artifacts":["path-or-uri"],"parent_id":null}
```

Events are immutable. Put large command output or documents in an artifact and store its path plus a short result here.

### State

```json
{"version":3,"task_id":"task_01","goal":"…","constraints":["…"],"decisions":[{"claim":"…","sources":["evt_…"]}],"done":[{"claim":"…","evidence":["path-or-uri"]}],"open_questions":["…"],"next_actions":["…"],"active_artifacts":["path-or-uri"],"updated_at":"2026-12-01T10:00:00Z"}
```

`version` is the compare-and-swap guard for state edits. A worker reads it and returns `based_on_version`; after reviewing a report, the coordinator runs `merge-report`, which checks the version, applies the approved outcome, atomically writes `state.json`, and increments `version`. A mismatch must be reconciled from the source events before retrying.

### Durable memory

```json
{"id":"mem_001","scope":"project|task|user|agent_private","kind":"fact|decision|preference|constraint","claim":"…","sources":["evt_…"],"confidence":"high","created_at":"…","updated_at":"…","supersedes":null}
```

Use `agent_private` only for knowledge that must not be shared. An update creates a new memory and fills `supersedes`; it never rewrites the historical claim.

### Worker report

```json
{"task_id":"task_01","worker":"deepseek","based_on_version":3,"outcome":"completed|partial|blocked","summary":"…","findings":[{"claim":"…","evidence":["path-or-uri"]}],"changes":["path-or-uri"],"verification":["command and result"],"open_questions":["…"],"recommended_next_action":"…"}
```

## Context budget

Build every prompt from, in order: task state, the latest relevant events, retrieved durable memories, and only the artifact excerpts necessary to answer the current question. `handoff --token-budget` uses a conservative character-based token estimate and removes the oldest selected events, then memories, to fit. If the task state alone exceeds the budget, compact `state.json` before creating a handoff. Never discard the event store.

## Conflict and privacy

Facts from different agents remain separate until a source resolves them. Prefer explicit evidence, then freshness, then confidence; record the resolution as a decision. The bundled DeepSeek adapter is a stateless analysis call, not a tool-enabled agent: it cannot access the project or execute verification. It refuses packets containing likely credentials or `agent_private` memory and requires an explicit `--allow-upload` before network transfer.
