# Story Atom v1.2 — AI-first runtime change map

Supersedes earlier plan language that required deterministic semantic validation,
rigid content schemas, deterministic creative repair, or fail-closed artistic
package acceptance.

## Authority boundary

| Owner | Owns |
|-------|------|
| **AI** | Meaning, interpretation, continuity, coverage (0..N frames), REP, prompt art, scope selection judgment |
| **Runtime** | Phase order, IDs, references, persistence, hashes, parseable JSON, scheduled-job completion, review-round bounds |

## Blocking technical only

Invalid JSON (after one format repair), non-object payload, missing phase
artifacts, duplicate IDs, dangling/wrong-owner refs, broken ancestry, provider
or persistence failure, stale hashes/lineage, review-loop overrun, missing
output for a **scheduled** frame job.

## Non-blocking (AI review metadata)

Scope quality, frame density, dialogue performance, state interpretation,
camera/lens/composition, atmosphere, canon evidence sufficiency, REP choices,
prompt completeness.

## Implementation slices

1. Finding model: `domain` + `blocking`
2. Wire parse: envelope or bare object; schema guidance not hard creative gate
3. Artifacts/persist: lossless; top-level + refs only
4. Package: `technical_status` + `ai_review`; soft semantic findings
5. Pipeline: invoke AI roles; remove semantic hard fails
6. State/coverage/REP/prompts: AI authors meaning; runtime schedules/binds
7. Legacy `compiled_contract_summary` defaults on open
8. Prompts + tests + adversarial pass

## Story Atom (4).mmap execution graph (wired)

```
intent → world(+evidence) → story(+scope_planner) → enrich → scenes → beats
  → state_inference + director + coverage_planner (AI) → frames
  → REP + continuity + prompt_projector + scope_reconciler → package
```

- `ai_orchestration.compile_ai_cinematic` soft-scaffolds IDs; AI role payloads replace when present
- REP applies **explicit AI patches only** (no majority creative vote)
- `repair_soft_sequence` records review notes only (no deterministic scale cycling)
- Northstar file: `Story Atom (4).mmap` + `docs/v1.2/mmap-prompt-extract-v4/`

## PR #16 review findings

- Normalized beats must not fail raw-model schemas (soft schema / separate persist)
- Location enrich fields survive persistence (lossless entities)
- Scope reconciliation via AI role, not unused deterministic actions
- Legacy projects get contract defaults before summary access
