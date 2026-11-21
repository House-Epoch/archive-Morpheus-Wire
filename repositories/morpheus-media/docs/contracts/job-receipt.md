---
permalink: luna-portal/repos/morpheus-media/docs/contracts/job-receipt
title: job-receipt
type: note
---

# Job receipt, spend budgets and the job ledger

Status: **v1 (approved; built in PR B)**. Kinds: `morpheus.job_receipt/v1`, `morpheus.budget/v1`. Provider tool names come from public
sources (checked 2026-10-15) until an authenticated `tools/list` confirms them: Runway `generate_image`,
`generate_video`, `get_task`, `show_plans_and_credits`; Higgsfield `generate_image`, `generate_video`,
`generate_audio`, `job_status`, `jobs_wait`, `balance`, `select_workspace`.

Morpheus Wire never resells credits and never runs a model of its own. A generation is a call to one of the
provider's own MCP tools (Higgsfield, Runway) with the person's own sealed OAuth token. Budgets are counted in each
provider's native credits.

## Dispatch

`dispatch_media_generation` input:

```json
{
  "project_id": "9e41…",
  "idempotency_key": "gen-chr07-shot-v4-0001",
  "provider": "runway",
  "provider_tool": "<a tool name from the provider's tools/list>",
  "arguments": { "prompt": "…", "model": "gen4_turbo", "duration": 5, "ratio": "1280:720" },
  "target": { "cid": "chr_0007", "scope": null, "expected_version": 4 },
  "targets": null,
  "role": "shot_render",
  "stage": "video",
  "cost_confirmation": null
}
```

Checks, in order, before anything is sent to the provider. The first failure is returned as an error envelope:

1. `target` exists at `expected_version` (`NODE_NOT_FOUND`, `REVISION_CONFLICT`).
2. `stage` is in `next_allowed_stages` and matches the role (`STAGE_DEPENDENCY_MISSING`).
3. The account has a live connection to `provider` (`PROVIDER_NOT_CONNECTED`).
4. `provider_tool` is a generation tool on the provider's recorded tool list, and `arguments` validate against its
   recorded `inputSchema` (`invalid_request`). The list is recorded, without any credential, each time the person
   presses Check on the Connectors page (`mwcp_provider_connections.tools_catalog`).
5. Cost and budget (below) (`BUDGET_EXCEEDED_CONFIRMATION_REQUIRED`, `COST_CONFIRMATION_REQUIRED`).

**Style leads every render.** As the baseline enforces (`tests/test_media_style_leads_every_render.py`), the project's
media-style prefix leads every image and video prompt the service sends; a prompt that does not start with it gets it
prepended. Attaching the approved `style_guide` image as a reference is optional and per provider.

**Boards and clips cover blocks.** For `director_board`, `board_cell` and `shot_render`, `targets` lists every moment of
the block (stage-envelope.md, board blocks), each with `expected_version` and its `association_meta`; `target` is the
first of them. The ingested asset is linked to all of them in one transaction.

Then, in one transaction: insert the job (`queued`) and reserve the estimate on the budget. Then call the provider
tool. Store the provider's task id and move to `dispatched`. Return the receipt at once; never wait for the render.

## Receipt

```json
{
  "kind": "morpheus.job_receipt/v1",
  "job_id": "c7a2…",
  "idempotency_key": "gen-chr07-shot-v4-0001",
  "status": "dispatched",
  "provider": "runway",
  "provider_tool": "…",
  "provider_external_job_id": "task_01J…",
  "target": { "cid": "chr_0007", "scope": null, "version": 4, "revision_id": "a11e…" },
  "role": "shot_render",
  "cost": { "unit": "runway_credits", "reserved": 25, "actual": null, "source": "price_table" },
  "budget": { "budget_id": "…", "provider": "runway", "limit": 500, "consumed": 120, "reserved": 25, "remaining": 355,
              "auto_approve_enabled": true, "max_single_job_cost": 100 },
  "asset_id": null,
  "error": null,
  "poll_interval_sec": 15,
  "next": { "tool": "get_generation_job", "arguments": { "job_id": "c7a2…" } },
  "created_at": "…",
  "updated_at": "…"
}
```

`get_generation_job` returns the same receipt with the current status; `list_generation_jobs` pages them per project.
Retrying `dispatch_media_generation` with the same `idempotency_key` and arguments returns the existing receipt and
never dispatches twice.

## Job status

`queued` → `dispatched` → `processing` → `ingesting` → `completed`, or `failed` from any state.

| Status | Meaning |
| :--- | :--- |
| `queued` | Recorded and budget reserved; the provider call has not been confirmed. |
| `dispatched` | The provider accepted the task and returned its id. |
| `processing` | The provider reports the task running. |
| `ingesting` | The provider reports success; the worker is downloading, storing and verifying the file. |
| `completed` | The asset is `ready` in `mwcp_media`, linked to the target node, and the cost is reconciled. `asset_id` is set. |
| `failed` | `error` says why: `provider_failed`, `provider_rejected_content`, `provider_unavailable`, `download_failed`, `integrity_mismatch`, `dispatch_outcome_unknown`, `expired`. |

## Budget

```json
{
  "kind": "morpheus.budget/v1",
  "budget_id": "…", "project_id": "9e41…", "provider": "runway", "unit": "runway_credits",
  "limit": 500, "consumed": 120, "reserved": 25, "remaining": 355,
  "auto_approve_enabled": true, "max_single_job_cost": 100, "updated_at": "…"
}
```

One budget per `(owner, project, provider)`. `remaining = limit − consumed − reserved`.

Authorization gate for an estimated cost `e`:

| Condition | Result |
| :--- | :--- |
| No budget, or `auto_approve_enabled = false` | `COST_CONFIRMATION_REQUIRED` unless `cost_confirmation` matches this exact job (see below). |
| `e > max_single_job_cost` | `BUDGET_EXCEEDED_CONFIRMATION_REQUIRED` |
| `e > remaining` | `BUDGET_EXCEEDED_CONFIRMATION_REQUIRED` |
| Otherwise | Reserve `e` atomically (row lock on the budget) and dispatch. |

On completion `reserved −= e`, `consumed += actual` (the provider-reported cost when available, else `e`). On a
failure the provider confirms was not charged, the reservation is released. On `dispatch_outcome_unknown` it is
kept as consumed until someone checks with the provider.

### Estimating cost

Both hosted provider MCP servers bill the person's **app plan credits**, not the providers' REST API credits.
Neither documents a cost field in its MCP results. So the estimate comes first, and the reservation is what gets
consumed unless the provider reports a different cost.

| Provider | Estimate (`cost.source`) | Status tool | Balance tool | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Higgsfield | Preflight: the same generation tool with `get_cost: true` returns credits without submitting (`provider_preflight`) | `job_status` (`poll_after_seconds`); `jobs_wait` for up to 12 jobs | `balance`, `transactions` | Generation needs a selected workspace (`select_workspace`). `nsfw` and `ip_detected` end the job as `failed` (`provider_rejected_content`). Failed and rejected requests are not charged, so the reservation is released. |
| Runway | Published app price table: credits per second × `duration` for video, per image for images (`price_table`, dated 2026-10-15: Gen-4 Turbo 5/s, Gen-4 12/s, Gen-4.5 12/s, Aleph 2.0 28/s, Veo 3.1 20/s or 40/s with audio, Gen-4 Image 5 or 8) | `get_task` | `show_plans_and_credits` (return shape unconfirmed) | Results carry no cost, so the estimate is consumed. Output URLs are signed and expire (REST docs: 24–48 h). A fresh `get_task` returns fresh URLs. |

When neither applies (an unknown model, a tool not in the table, a failed preflight):

1. **Reserve the ceiling.** With auto-approve on, reserve `max_single_job_cost` (`cost.source = "ceiling"`). It stays
   consumed unless the provider reports a lower cost.
2. **Confirm per job.** With auto-approve off, or no ceiling set, return `COST_CONFIRMATION_REQUIRED` with a
   `confirmation_token`. The host asks the person and repeats the call with `cost_confirmation` set to that token.
   Tokens are single use, bound to the job's arguments, and expire in 10 minutes.

Before reserving, the service may read the provider balance. When the balance is lower than the estimate, the call
fails with `PROVIDER_BALANCE_INSUFFICIENT`: nothing is reserved and nothing is sent.

### Ingestion rules

- The worker downloads a result as soon as the provider reports success, because the URLs expire. It streams the file
  to storage and verifies `content-length` and SHA-256. Then it records the asset, the association and the cost in
  one transaction.
- If a download fails after the provider succeeded, the worker retries by asking the provider for the task again
  (fresh URLs). It never generates again, because the job is already paid for. This mirrors the baseline's
  re-fetch of a billed-but-unsaved result (`higgsfield_cli_adapter.py` `_paid_result`).
- `input_revision` is stored on the job and on the asset, like the baseline's media receipt
  (`morpheus.media-receipt/1`). It is the SHA-256 of the provider, tool, arguments, the target's `revision_id` and
  the SHA-256 of every input asset.

### Setting a budget

A host model can never raise its own ceiling. `get_spend_budget` is read-only and always available.
`set_spend_budget` changes a limit, `max_single_job_cost` or `auto_approve_enabled` only after the person confirms it:

- through MCP elicitation (`elicitation/create`, a form showing the old and new values) when the host supports it, or
- on the Morpheus Wire Connectors page (`#/connectors?tab=media`), which the tool links to when elicitation is not
  available.

Lowering a limit or turning auto-approve off needs no confirmation.

### Storage

The `mwcp-media` bucket limit rises to 250 MB in v07 (still capped by the Supabase project's global upload limit).
The worker streams the provider file through a SHA-256 hash into storage and never holds a whole clip in memory or on
the container disk.