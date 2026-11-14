---
permalink: luna-portal/repos/story-atom/docs/acceptance-checklist
title: ACCEPTANCE_CHECKLIST
type: note
---

# Acceptance checklist — attachment contract repair (host side)

Goal: a real ChatGPT-uploaded screenplay PDF starts a pregraph run through the published MCP interface and completes both stages, verified against the persistent run record.

Branch under test: `test/cloud-pregraph-loop`. The code side is done (living stage, `source_path` contract, structured error observability). This checklist is everything that must happen **outside the repo**.

---

## 1. Deploy current branch HEAD to the test service

Railway project `morpheuse-wire`, service `storyatom-pregraph-test`, source `House-Epoch/storyatom-cloud-mcp` branch `test/cloud-pregraph-loop`.

**Do:** trigger a fresh deployment from branch HEAD (`d3ddd01` or later). Do not trust the "SUCCESS" badge — earlier deployments reported success while running a stale image.

**Verify (each must be true):**

```bash
curl -s -X POST https://storyatom-pregraph-test-production.up.railway.app/mcp \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

- `result.tools` has **11 entries** (`story_atom_start`, `story_atom_submit`, `story_atom_next`, `story_atom_runs`, `story_atom_skill`, `story_atom_find`, `story_atom_node`, `story_atom_window`, `story_atom_source`, `story_atom_change`, `story_atom_add_source`). Fewer = still stale.
- `story_atom_start.inputSchema.properties` contains **`source_path`**, `file`, `text`, `name`.
- `story_atom_start.inputSchema.anyOf` requires one of `file` | `source_path` | `text`.

## 2. Refresh the ChatGPT connector's tool discovery

**Do:** in the ChatGPT app/connector for `storyatom-pregraph-test`, reconnect or force a tool-list refresh.

**Verify:** the tool interface the agent sees advertises `source_path`, `text`, `name` (stale) **or** `file`, `source_path`, `text`, `name` (fresh). Both are now valid:

- stale schema (`source_path`) → attachment URL is fetched and parsed server-side;
- fresh schema (`file`) → the `openai/fileParams` file object path.

The combination that previously failed — connector showing `source_path` while the server hard-refused it — no longer exists.

## 3. Run the real-PDF acceptance test in ChatGPT

Attach a real screenplay PDF and ask for the pregraph. Do not paste the screenplay text into the prompt.

**Verify the run starts:**

- The agent calls `story_atom_start` with exactly one source argument and gets back a job with `job: "A_point"` (not an `isError` result).
- Record the returned `run` id.

**Verify complete ingestion:**

- Stage A: one job per 25-word time point; every submission is accepted (rejections are normal during correction — the job is only done when accepted).
- Stage B: all `B_window` jobs accepted after Stage A.
- The loop ends with `done: true`.

**Verify the persistent run record (authoritative):**

```jsonc
// story_atom_runs entry for the run id
{ "done": true, "job": <equals> "jobs", "satisfaction": "SATISFIED" }
```

Report: run id, completed job count, total job count, time point count (word count ÷ 25, rounded up).

## 4. If anything fails, read the structured error

Every failure now carries a machine-readable triplet. In the MCP response: `result.structuredContent = { code, stage, cid }`. Server-side, the same record is appended to `errors.jsonl` under the service's data volume (`{ at, cid, tool, stage, code, run }`).

Stage meanings: `source-selection` (argument problems), `download` (attachment URL fetch), `extract` (parsing/limits), `lookup` (bad run id), `dispatch`, `internal`.

Match `cid` between the client-visible error and the log line. Arguments are never logged — no screenplay text, no signed URLs.

---

## Definition of done

A newly uploaded, real screenplay PDF passed through the published MCP interface parses server-side and processes through both pregraph stages with no manual intervention; the run record reports `done: true` with completed jobs equal to total jobs; run id, job counts, and time point count are recorded.