# Architecture Summary

<!-- BEGIN MANUALLY MAINTAINED SECTION — preserve across regenerations -->
<!-- Source: docs/operational_symmetry_and_observability_plan.md § 1.1 -->

## Unified Operational Architecture — Web & Worker as One System

**Read this section first.** The rest of this file is an auto-generated
repo inventory. The service architecture itself — why web and worker
exist, what they share, and how they handle ephemeral storage — is one
cohesive design, not two. Treating them as separate systems is the
single biggest source of confusion for new engineers.

### The Restaurant Analogy (framing narrative)

Morpheus Wire runs like a restaurant:

- **Web service = Front of House.** It greets the customer (auth, API
  requests, UI), takes the order (project create, job dispatch), and
  delivers the plated result (signed URLs, thumbnails, video clips).
  It never cooks the food itself.
- **Worker service = Back of House.** It does the heavy lifting:
  pipeline runs, graph construction, 4K frame generation, video
  composition. The customer never sees the kitchen.
- **Shared cleanup protocols = Ephemeral storage lifecycle + Supabase
  sync.** Both the front and back of the house follow the *same rule*:
  stage work locally, push authoritative results to the shared pantry
  (Supabase Storage + Postgres), then wipe the local counter.

The point of the analogy: **the two halves look different from the
outside but they run on the same cleanup discipline under the hood.**
If you change one side's storage model, you change both.

### Side-by-Side Architectural Comparison

| Dimension | Web Service (Front of House) | Worker Service (Back of House) |
|---|---|---|
| **Role** | Gateway: auth, API requests, user-facing delivery | Heavy-lifter: pipeline runs, video generation, asset composition |
| **Storage Threat** | Massive temp files fill disk → container crash | Massive temp files fill disk → container crash |
| **Ephemeral Strategy** | Move data directory to ephemeral overlay (retire `/data` persistent volume) | `unlink` local copy after Supabase Storage write confirms |
| **Bounded Local Usage** | **Detach Railway volume on web** (Step 4 in `MEDIA_DELIVERY.md` §6) | **Delete-after-sync worker mechanism** (Step 3 in `MEDIA_DELIVERY.md` §6) |
| **Network Dependency** | CDN (Supabase + Cloudflare) brings assets back on demand | CDN (Supabase + Cloudflare) brings assets back on demand |
| **Authoritative Store** | Supabase Storage (`user-media/...`) + Postgres | Supabase Storage (`user-media/...`) + Postgres |
| **Observability Sink** | `screenwire_pipeline_events` (shared) | `screenwire_pipeline_events` (shared) |

### Shared Engineering Philosophy

> **One rule applied in two different contexts.**
>
> The rule: *local disk is a staging counter, never a pantry.* Everything
> durable lives in Supabase (Storage for bytes, Postgres for structure).
> Local copies exist only as long as a job needs them to exist — the
> moment the authoritative write lands, the local copy is a liability,
> not an asset.
>
> Web applies this rule by retiring its persistent volume; worker applies
> it by unlinking after sync. Different mechanism, same philosophy.

### Where the Details Live

- **Ephemeral storage lifecycle + zero-volume path:**
  [`AGENT_READ_HERE_FIRST/MEDIA_DELIVERY.md`](../../AGENT_READ_HERE_FIRST/MEDIA_DELIVERY.md)
  — especially §0 (analogy), §5 (bottlenecks), §6 (symmetric cleanup path).
- **How both services report errors & health to the shared sink:**
  [`AGENT_READ_HERE_FIRST/OBSERVABILITY.md`](../../AGENT_READ_HERE_FIRST/OBSERVABILITY.md)
  — §0 (shared observability model).
- **Full enhancement plan (Pillar 1.1 source of truth):**
  [`docs/operational_symmetry_and_observability_plan.md`](../operational_symmetry_and_observability_plan.md).

### Acceptance

A new engineer should be able to read this section, skim the three
referenced docs, and explain web/worker storage symmetry — including why
detaching the web volume and the worker's `unlink`-after-sync are the
same decision — in **under 10 minutes**.

<!-- END MANUALLY MAINTAINED SECTION -->

---

## Auto-Generated Repo Inventory

- Generated at: `2026-04-24T04:03:11.360846+00:00`
- Repo root: `/home/nikoles16/Documents/Morpheus-Wire-IO`
- Output directory: `docs/Architecture`
- Generated artifacts: `00_architecture_summary.md, 10_repo_snapshot.md, 10_repo_snapshot_part_001.md, 20_python_dependency_report.md, 21_python_dependency_graph.mmd`
- Files scanned: `418`
- Python modules indexed: `88`
- Internal dependency edges: `226`
- Repo snapshot parts: `1`
- Repo snapshot max part size: `26214400` bytes

## Top-Level Directory Coverage

- `apps`: `182` files, `4568666` bytes
- `.`: `43` files, `1256758` bytes
- `supabase`: `33` files, `143743` bytes
- `skills`: `31` files, `151024` bytes
- `tests`: `25` files, `359724` bytes
- `graph`: `19` files, `760164` bytes
- `AGENT_READ_HERE_FIRST`: `17` files, `232417` bytes
- `src`: `15` files, `106393` bytes
- `agent_prompts`: `12` files, `138898` bytes
- `handlers`: `10` files, `117920` bytes
- `templates`: `7` files, `19846` bytes
- `build_specs`: `6` files, `75159` bytes
- `public`: `5` files, `361706` bytes
- `llm`: `4` files, `78094` bytes
- `scripts`: `2` files, `18563` bytes
- `.claude`: `1` files, `222` bytes
- `.devin`: `1` files, `104` bytes
- `PROJECT_STATUS`: `1` files, `18534` bytes
- `bin`: `1` files, `8246` bytes
- `media`: `1` files, `2605` bytes
- `tools`: `1` files, `11291` bytes
- `workers`: `1` files, `92744` bytes

## Largest Files

- `apps/morpheus-studio/package-lock.json`: `492985` bytes
- `apps/morpheus-studio/public/media-styles/live_retro_grain.jpg`: `272179` bytes
- `server.py`: `266743` bytes
- `run_pipeline.py`: `261247` bytes
- `apps/morpheus-studio/public/media-styles/live_soft_light.jpg`: `228708` bytes
- `apps/morpheus-studio/public/media-styles/chiaroscuro_3d.jpg`: `214135` bytes
- `apps/morpheus-studio/public/media-styles/new_digital_anime.jpg`: `207252` bytes
- `apps/morpheus-studio/public/media-styles/chiaroscuro_anime.jpg`: `206917` bytes
- `apps/morpheus-studio/public/media-styles/black_ink_anime.jpg`: `200780` bytes
- `apps/morpheus-studio/public/media-styles/chiaroscuro_live.jpg`: `188187` bytes
- `apps/morpheus-studio/public/media-styles/live_clear.jpg`: `177213` bytes
- `web_gateway.py`: `160239` bytes
- `apps/morpheus-studio/src/App.css`: `129558` bytes
- `graph/prompt_assembler.py`: `124956` bytes
- `workspace_api.py`: `120048` bytes
- `graph/api.py`: `117375` bytes
- `apps/morpheus-studio/public/location-01.jpg`: `115947` bytes
- `apps/morpheus-studio/public/timeline-01.jpg`: `103036` bytes
- `public/timeline-01.jpg`: `103036` bytes
- `graph/cc_parser.py`: `96225` bytes

## Archived Prior Artifacts

- `docs/Architecture/0_archived/20260424T040310Z/00_architecture_summary.md`
- `docs/Architecture/0_archived/20260424T040310Z/10_repo_snapshot.md`
- `docs/Architecture/0_archived/20260424T040310Z/10_repo_snapshot_part_001.md`
- `docs/Architecture/0_archived/20260424T040310Z/20_python_dependency_report.md`
- `docs/Architecture/0_archived/20260424T040310Z/21_python_dependency_graph.mmd`

## Artifact Guide

- `10_repo_snapshot.md`: top-level index for the sharded snapshot parts.
- `10_repo_snapshot_part_NNN.md`: concatenated text snapshot of the repo, split into `1` part(s) capped at `26214400` bytes each.
- `20_python_dependency_report.md`: Python module inventory, internal edges, and external import summary.
- `21_python_dependency_graph.mmd`: Mermaid dependency graph for local Python modules.
