# Morpheus Swarm Pilot

## Purpose

This workspace is an isolated pilot for the Morpheus-governed multi-agent graph architecture.

The pilot is additive:

- the canonical graph contract remains intact
- current prompt payloads remain intact
- current manifest keys remain intact
- swarm state is written under `graph/swarm/`

## What was added

- `swarm/` package for contracts, workspace state, compatibility snapshots, partitioning, and decision application
- `run_swarm_pipeline.py` as a separate entrypoint
- `agent_prompts/swarm/` prompt contracts for Wave 1, Wave 2, Wave 3, and Morpheus governor

## Workspace layout

All swarm artifacts live under:

```text
graph/swarm/
  compatibility/
  partitions/
  graph_slices/
  governor/
  waves/
    wave_1_initial/
      assignments/
      candidate_ops/
      findings/
      decisions/
      logs/
    wave_2_review/
      assignments/
      candidate_ops/
      findings/
      decisions/
      logs/
    wave_3_enrichment/
      assignments/
      candidate_ops/
      findings/
      decisions/
      logs/
```

## Commands

Bootstrap the pilot for a project:

```powershell
python run_swarm_pipeline.py bootstrap --project test_projects/sw_test001_mei_lin_original
```

Prepare review assignments:

```powershell
python run_swarm_pipeline.py prepare-wave --wave 2 --project test_projects/sw_test001_mei_lin_original
```

Prepare enrichment assignments:

```powershell
python run_swarm_pipeline.py prepare-wave --wave 3 --project test_projects/sw_test001_mei_lin_original
```

Summarize current workspace state:

```powershell
python run_swarm_pipeline.py summarize --project test_projects/sw_test001_mei_lin_original
```

Apply accepted Morpheus decisions:

```powershell
python run_swarm_pipeline.py apply-decisions --project test_projects/sw_test001_mei_lin_original
```

Run the end-to-end 10-frame rebuild test:

```powershell
python run_swarm_pipeline.py pilot-test --project test_projects/sw_test001_mei_lin_original --frames 10
```

## Current implementation scope

Built now:

- compatibility baseline capture
- manifest projection snapshot
- chunk partitioning
- graph slice generation
- wave assignment generation
- Morpheus checkpoint scaffolding
- accepted decision application to canonical graph
- 10-frame compatibility-preserving rebuild test with graph, prompt, and manifest parity checks

Not yet built:

- automatic agent execution
- graph diff rendering
- confidence calibration across waves
- direct integration into the legacy `run_pipeline.py`

## Recommended next build slices

1. Add graph diff artifacts per chunk and per checkpoint.
2. Add candidate-op validation before Morpheus review.
3. Add a dedicated governor summary generator that groups findings by severity and merge pressure.
4. Add CLI helpers to ingest worker outputs from a standard drop folder.
5. Add parity checks between baseline prompt contracts and post-commit prompt contracts.
