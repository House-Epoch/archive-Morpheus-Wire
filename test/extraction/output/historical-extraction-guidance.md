# Historical Extraction Guidance

Generated: 2026-07-09T22:55:37.731Z

## Ranking

| Rank | Version | F1 | Precision | Recall | Char recall | Noise leaks | Gate |
|-----:|---------|---:|----------:|-------:|------------:|------------:|:----:|
| 1 | v8-worktree | 0.851 | 0.77 | 1.00 | 1.00 | 0 | yes |
| 2 | v7-deterministic-gate | 0.804 | 0.77 | 0.90 | 1.00 | 0 | yes |
| 3 | v5-document-harden | 0.777 | 0.76 | 0.88 | 0.96 | 5 | no |
| 4 | v6-grok-verifier | 0.777 | 0.76 | 0.88 | 0.96 | 5 | no |
| 5 | v1-context-engine | 0.719 | 0.68 | 0.90 | 1.00 | 4 | no |
| 6 | v4-phase-e-extract | 0.718 | 0.74 | 0.78 | 0.86 | 4 | no |
| 7 | v2-pipeline-overhaul | 0.702 | 0.74 | 0.73 | 0.86 | 4 | no |
| 8 | v3-pre-rehaul-checkpoint | 0.702 | 0.74 | 0.73 | 0.86 | 4 | no |

## Lessons

- Best overall version: **v8-worktree** (f8a5dff) — F1=0.851, P=0.77, R=1.00, noise=0.
- Deterministic gate appears in top performers; prefer gated seeds over raw resolve output for user review.
- Zero noise-leak versions: v8-worktree, v7-deterministic-gate. Preserve expanded prose stoplists + ethnonym filters.
- Best on prose/document fixtures: **v8-worktree** (avg F1=0.830).
- Best on fountain/screenplay fixtures: **v8-worktree** (avg F1=0.883).

## Per-case winners

- **ep1-prose**: v8-worktree (F1=0.957) — P=0.92 R=1.00 missedChars=— noise=—
- **meridian-fountain**: v8-worktree (F1=0.842) — P=0.73 R=1.00 missedChars=— noise=—
- **night-bus-fountain**: v8-worktree (F1=0.923) — P=0.86 R=1.00 missedChars=— noise=—
- **flower-courtesan-pitch**: v8-worktree (F1=1.000) — P=1.00 R=1.00 missedChars=— noise=—
- **inter-knotted-lore**: v5-document-harden (F1=0.667) — P=0.50 R=1.00 missedChars=— noise=—

## HEAD gaps vs historical best

- None significant (ΔF1 ≤ 0.05 on all cases).

## Recommendations for stable ingestion

1. Keep dual-path ingestion: deterministic (default) for stability; optional LLM verifier only as an enrichment/confirm assist.
2. Never let project-title tokens or ethnonym adjectives become entities; unit-test mustNot lists per format.
3. Score phase-1 on multi-script macro F1 (prose + fountain + pitch), not a single fixture — regressions hide on format switches.
4. Prefer whole-token fragment merges over character-substring merges (avoid Japan↔Japanese style collapses).
5. Gate should preserve high-mention characters even when type is uncertain; type fixes can be a second pass.
6. When a historical version wins on a format, diff its fast-extract stoplist + resolve thresholds against HEAD and port the stricter filters.
7. Always re-inject structural slug/dialogue locations after resolve — resolve minMentions historically dropped `PIKE STREET` / `Harbor Station`.
8. Treat bare establishment nouns (`Brothel`, `Shop`) as noise; require a proper-name modifier (`Lu Xian Brothel`, `Lin's Flower Shop`).
9. Lore/bibles will score low precision against sparse GT because they *should* extract many entities — score them on must-have recall + noise, not cast-list F1 alone.

## Applied from this historical run (v8-worktree)

Ported / reinforced into current extraction after comparing milestones:

| Lesson from history | Change |
|---------------------|--------|
| v7 gate killed prose noise (Tonight/Thirty/Japanese) | Keep deterministic gate as default; expand generic establishment + rank noise |
| v5 document harden improved recall on docs/pitches | Preserve structural multi-word places even at 1 slug mention |
| Screenplay CAPS scan split `MAYA CHEN (28)` | Action-intro full-name extraction + ALL-CAPS rank strip only |
| `FADE IN` / `FADE OUT.` became scenes/characters | Non-scene section filter + cue skip with trailing punctuation |
| Resolve dropped true locations | Bootstrap + eval re-inject structural locations before gate |
| Weak prep flipped `Lin` → location | Agency-first typing; occupation/florist cues; brothel in setting names |

### Score delta (macro F1 across 5 fixtures)

| Version | Macro F1 | Notes |
|---------|----------|-------|
| Pre-gate peak (v5) | 0.777 | High recall, 5 noise leaks |
| v7 deterministic gate | 0.804 | Zero noise, still missed night-bus locations |
| **v8 worktree (trained)** | **0.851** | Full recall, flower perfect, ep1 F1 0.957 |

### How to re-run training loop

```bash
npx tsx scripts/eval-historical-extraction.ts
npx tsx scripts/eval-ep1-graph-quality.ts
npx tsx scripts/eval-multi-script-graph.ts
npx vitest run test/extraction/
```

## Milestone notes

- **v1-context-engine** (`0ef0e3c`): Initial context_engine + two-phase bootstrap (baseline fast-extract)
- **v2-pipeline-overhaul** (`8b55d51`): Entity gate in UI, scene regex fixes, script-linter, scene-normalizer
- **v3-pre-rehaul-checkpoint** (`ee80fc0`): Checkpoint before extraction rehaul + grok consensus + pronoun normalizer
- **v4-phase-e-extract** (`3528ec5`): Phase E extraction improvements + expanded graph-builder
- **v5-document-harden** (`cae9256`): Harden entity extraction for document scripts (major fast-extract growth)
- **v6-grok-verifier** (`edf7efc`): Grok validation pass for entity extraction (LLM path; deterministic still available)
- **v7-deterministic-gate** (`178b924`): Restore deterministic gate + prose stoplist + chapter-aware parser
- **v8-worktree** (`f8a5dff`): Current working tree (including uncommitted extraction fixes)
