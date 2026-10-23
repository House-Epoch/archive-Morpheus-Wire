# Pre-graph research (directives 14 / 14a / 14b): overnight 2026-10-23

Model for every run: **Codex gpt-6-luna, MEDIUM effort**, through cli-route (signed-in CLI, tool-free single calls).
Media off, no paid steps, no Claude use. Doctrine 13d/13f/13j held throughout. Every write goes through Story Atom's own
forms and writers. Nothing is validated, repaired, retired or deleted by code. How to run the harness, what each variant and metric means:
[`docs/research/README.md`](docs/research/README.md). Full machine-readable results:
`apps/morpheus-studio/research/results/` (`summary.{md,csv,json}`, one JSON per run in `runs/`).

## Bottom line

0. **Whole pre-graph on Luna medium, end to end** (Stage 1 on all 460 Power Rangers time points, then Stage 2; 3 runs each):
   the current pipeline scores **identity F1 0.40 ± 0.06**, 0 speaker links, 14 nested locations, **6.1M tokens**.
   Stage 1 + `proposed3` scores **0.96 ± 0.05** (precision 0.96), 92 speaker links, 56 nested locations, **4.7M tokens**.
   Dialogue byte-exact is the same in both (93–94%, the rest is whitespace), because Stage 2 never rewrites dialogue.

1. **Nik's hypothesis holds.** Identity grouping fails today because the 30-time-point sweep never shows the model the
   whole cast with its evidence. Story Atom's *own* same-identity instruction, given **the whole cast at once** (each
   character with short source quotes), groups identities well on gpt-6-luna medium. Current order: **F1 0.29 ± 0.05**,
   consistency 0.28. Whole-cast character slice: **F1 0.89–0.95** (Power Rangers) and **0.95–0.97** (Julie), precision
   0.98–1.00, consistency 0.73–0.93. The earlier Opus run scores 0.73 on the same gold. The Haiku fallback (14b) was not
   needed, and no Claude credits were used.
2. **Best and most consistent identity step: the v6 character slice, run 2–3 times.** v6 = an explicit method plus the model
   listing who is who before writing the forms. Each extra pass sees the groups already written and adds what is missing.
   Three passes: Power Rangers **0.946 ± 0.026** (consistency 0.90), Julie 0.955 ± 0.049. Two passes: Power Rangers 0.89 ± 0.06,
   Julie **0.974 ± 0.028** (6 runs, consistency 0.93). On the shapeshifter script a third pass sometimes adds plausible
   but unproven links. About 70–125k input tokens and under 4 minutes.
3. **The experimental order beats the current order on every graph metric.** Slices → relationships → 30-point sweep →
   living: identity **0.90 ± 0.07 vs 0.29**, dialogue lines with a speaker **113 vs 0**, locations nested **63 vs 23**,
   relationship nodes **49 vs 26**, for about 20% more tokens.
4. **Where Living fits: last, or replaced.** Living before the sweep lost identity quality and wrote 0 semantic facts. As
   one 119k-token call, Story Atom's living stage writes nothing useful on Luna in either place. A **whole-story pass** works:
   the whole script (about 12k tokens for Power Rangers) plus only the forms being written, with the living-stage prompt verbatim.
   It writes 20–34 L1–L3 foundation nodes and 35–50 whole-story L5 nodes with 0 rejections.
5. **Recommended pipeline: `proposed3-nosweep`** (best and most consistent): characters ×3 → props → locations ×2 →
   relationships → whole-story foundations → whole-story L5. Power Rangers: identity **0.914 ± 0.015, precision 0.99**,
   consistency 0.83, 138 speaker links (spot check: 18–19 of 20 correct), 72 ± 4 nested locations, 23 foundation and 49 L5
   nodes, **0.50M tokens**. Julie: **0.964 ± 0.005, precision 0.97**, 168 speaker links, 142 nested, 0.77M tokens. The current
   order costs 1.96M tokens on Power Rangers for 0.29 and 0 speaker links.
6. **The 30-point sweep is optional.** On top of the proposed passes (`proposed-sweep`) it adds relationship nodes (43 vs 15)
   and about 190 window-level L5 nodes, and nudges identity recall (0.93). But it lowers precision (0.92 vs 1.00) and costs
   about 6× the tokens (2.6M vs 0.44M).
7. **A transport bug was losing good answers (Q27).** gpt-6-luna often ends a complete reply with a stray extra `}`. The
   app's `parseForms` dropped the whole reply, and the retries came back lazier, often as an empty form. Fixed on this
   branch (first complete JSON object; content untouched; unit test).
8. **Stage 1:** the as-built fan-out is fine. Showing the neighbouring time point as read-only context with a strict "never copy
   from it" note cuts cut-off names a little (8 → 5–6 on Power Rangers' first 120 points) and keeps dialogue verbatim (0
   lines outside the source in 3 runs). The plain context note once stitched a line across a time-point edge. Small gain,
   low priority: the Stage 2 character slice resolves the fragments anyway.

9. **Stage 1 can be 2–4× cheaper with Story Atom's own setting (cycles 25–26).** Story Atom's extract window
   (`SA_EXTRACT_WINDOW`, N time points per job) keeps its prompt and forms unchanged. Each Luna Stage 1 call is about 2k tokens of
   instructions + 3.3k of forms + about 35 tokens of text. First 120 Power Rangers points, 3 runs each:

   | per job | input | fragment names | dialogue tagged right | dialogue chars | actions | characters |
   |---|---|---|---|---|---|---|
   | 1 (as built) | 1.10M | 8 | 99.7% | 3,697 | 117 | 54 |
   | 2 | 0.55M | 4.7 | 99.0% | 3,972 | 113 | 42 |
   | 4 | 0.28M | 2.3 | 97.5% | 3,956 | 102 | 35 |
   | 8 | 0.14M | 1 | 93.4% | 3,957 | 82 | 34 |
   | 16 | 0.09M | 0.3 | 86.1% | 4,040 | 71 | 31 |

   Julie at 4: 0.29M vs 1.10M, dialogue 100% byte-exact, 99.2% tagged right, more dialogue text (lines are no longer cut at a
   time-point edge). The characters that disappear are mostly fragments and pronouns ("OMMY", "REGORY", "He", "she", "AN"),
   plus a few minor extras (Mom, Dad, Coaches). End to end with proposed3: Power Rangers **0.98 ± 0.02** (1 per job: 0.97 ±
   0.02; scores after the 11:05 gold revision) for **1.44M tokens and 23 min** (4.73M, 47 min); Julie 0.82 ± 0.10 (0.87 ± 0.03) for 2.8M tokens and 21 min (9.3M, 65 min).
10. **A speaker pass fixes dialogue attribution (cycle 27).** The source in chunks of 40 time points, with the dialogue nodes and
    characters there; writes `spoken_by` only, through Story Atom's semantic form. Added after relationships (`proposed4-nosweep`):
    Power Rangers **363 ± 7 of 410 lines** with a speaker (proposed3: 138 ± 18), Julie **814 ± 19 of 1,504** (168 ± 27). Agreement
    with the cue line printed above each line in the source (read-only heuristic, lines of 12+ characters): **96.9% / 98.5%**,
    against 96.6% / 94.3% for proposed3. Extra cost 0.12M (Power Rangers) to 0.30M (Julie) tokens. Identity is not affected (the pass
    runs after the character slices; F1 differences are run-to-run noise).

## Ranked table (Power Rangers unless noted; mean ± sd over repeats; variants with < 3 runs ranked last)

Identity columns use the hand-checked gold (`research/gold/*.json`, scoring only). The Opus reference
(`power-rangers-13j`, earlier run): F1 0.73, precision 1.00, recall 0.57. The Luna in-app run (`power-rangers-13jb`): 0.

<!-- table: generated by `node research/harness.mjs report` → research/results/summary.md -->
See [`apps/morpheus-studio/research/results/summary.md`](apps/morpheus-studio/research/results/summary.md) for every
column. Condensed:

| Variant | Script | Runs | Identity F1 | Precision | Consistency | Speaker links | Locations nested | Tokens in |
|---|---|---|---|---|---|---|---|---|
| **proposed3-nosweep** | Julie | 3 | **0.964 ± 0.005** | 0.97 | 0.88 | 168 ± 33 | 142 ± 30 | 0.77M |
| **proposed3-nosweep** | Power Rangers | 3 | **0.914 ± 0.015** | 0.99 | 0.83 | 138 ± 22 | 72 ± 4 | 0.50M |
| charslice-v6x2 | Julie | 6 | 0.974 ± 0.028 | 0.99 | 0.93 | – | – | 83k |
| proposed2-nosweep | Julie | 3 | 0.963 ± 0.033 | 0.99 | 0.90 | 144 ± 30 | 85 ± 79 | 0.72M |
| charslice-v6x3 | Power Rangers | 5 | 0.946 ± 0.026 | 0.99 | 0.90 | – | – | 103k |
| charslice-v6x3 | Julie | 3 | 0.955 ± 0.049 | 0.98 | 0.85 | – | – | 125k |
| proposed-nosweep | Julie | 3 | 0.949 ± 0.036 | 0.96 | 0.83 | 133 ± 35 | 71 ± 62 | 0.68M |
| proposed-sweep | Power Rangers | 3 | 0.926 ± 0.065 | 0.92 | 0.77 | 108 ± 33 | 72 ± 10 | 2.61M |
| slices2-rel2-sweep-living | Power Rangers | 3 | 0.902 ± 0.066 | 0.93 | 0.76 | 113 ± 29 | 63 ± 9 | 2.40M |
| proposed2-nosweep | Power Rangers | 3 | 0.892 ± 0.057 | 1.00 | 0.76 | 145 ± 16 | 36 ± 28 | 0.46M |
| charslice-v6x2 | Power Rangers | 5 | 0.890 ± 0.061 | 1.00 | 0.73 | – | – | 70k |
| proposed-nosweep | Power Rangers | 3 | 0.883 ± 0.114 | 1.00 | 0.75 | 141 ± 24 | 65 ± 14 | 0.44M |
| charslice-v4 | Power Rangers | 5 | 0.870 ± 0.075 | 0.94 | 0.71 | – | – | 34k |
| charslice-v1 (Story Atom text verbatim) | Power Rangers | 5 | 0.847 ± 0.077 | 1.00 | 0.71 | – | – | 34k |
| **asbuilt (current order)** | Julie | 3 | **0.540 ± 0.192** | 0.84 | 0.23 | **0** | 38 ± 13 | 6.50M |
| **asbuilt (current order)** | Power Rangers | 3 | **0.292 ± 0.047** | 0.84 | 0.28 | **0** | 23 ± 16 | 1.96M |

Usage for the whole night so far: 1,876+ calls, all Codex gpt-6-luna medium, about 44M input tokens (8.8M cached). 0 Claude.

* Wall times for the full pipelines were measured with several pipelines sharing Codex at once. Use the token counts to compare cost.

## Findings per cycle

**Cycle 0: setup.** The fresh clones were on older branches. The app needs Story Atom/Morpheus Wire
`orch3/local-mode-rebased` (13j option B) and cli-route `orch3/tiny-single-call` (model catalog). Research branches
`research/14-pregraph` were cut from those. A Story Atom cleanup job on Power Rangers is about 90k tokens. 2/3 of that is the
semantic_relation / node_retire option lists. The characters form already lists every character *name*, so the
sweep sees the whole cast's names but only one window's evidence.

**Cycle 1: whole-cast slice, Story Atom text verbatim.** The first single run made 10 groups at precision 1.00 in 19 s. Over 3
repeats the scores were 0.69–0.91. One run in three came back empty in about 10 s (Luna gives up). Gold corrected from source evidence: the
chased figure "is GREGORY", "the boy" is Gregory, the person pumping gas is Tommy. All runs re-measured.

**Cycle 2: against the empty replies.** v4: an explicit method (name parts, split-cue fragments, nicknames and
address, ages and forms), no "empty lists are valid" line, an invented-name example of the reply shape. Result 0.90 ± 0.05, 4/4
non-empty. v5 (verbatim minus the empty-list line) was worse, so the method text is what helps.

**Cycle 3: evidence framing.** More quotes per character (8, ±2 time points) were worse (bigger prompt, more empty
bails). Fewer (2) were slightly worse. Name-sorted batches of 40 with a full roster were worse (0.79 ± 0.14; batches cannot see
cross-batch aliases). Keep 4 quotes, ±1 time point, the whole cast in one call.

**Cycle 4: the reply-reading bug.** The 58 s "empty" run had a good first answer ending in "}}}". The parser fix took
readable replies from 52/60 to 58/60. The remaining 2 have a bracket misplaced inside the structure and stay unreadable (no
guessing). Runs before the fix are kept but not ranked (`harness: 1`).

**Cycle 5: analysis first, and a second pass.** v6 (the model lists identities with reasons, then the forms) alone:
0.72 ± 0.40 (one empty bail). v6 run twice: **0.88–0.89 ± 0.05, precision 0.98–1.00**. The second pass both recovers a
bail and adds missed members. v4 run twice: 0.82 ± 0.10.

**Cycle 6: second script (Julie, a shapeshifter thriller).** Gold built from source context for every fragment ("EV | AN",
"J | ULIE", "DR. SH | AH"). Disguise links are left neutral. v6x2: **0.96 ± 0.03**, consistency 0.85. v1: 0.45 ± 0.39, v4:
0.30 ± 0.52 (empty bails). The metric was fixed to keep two identities apart when one node (e.g. "A couple") sits under both.

**Cycle 7: slices for the other kinds, and relationships.** Locations (Story Atom's INSIDE instruction, whole story): 53–68
nested vs 12. Props (owners): small gain. One run was empty. 13j identity grouping for props and locations would need a level-rule
change (Q26). Relationships with `in_view` (the nodes and their own time points in each quote): 12–20 relationship nodes,
240–280 semantic facts, **112–120 dialogue lines with a speaker** (as built 0). Without `in_view`, most facts were rejected for citing
time points the source node does not have.

**Cycle 8: current vs experimental order, full Stage 2, ×3.** See the table. The 30-point sweep after the slices keeps
the groups and adds a few (two of three runs above 0.92), but in one run it also added wrong links (precision 0.79).

**Cycle 9: Stage 1 (first 120 time points, ×2–3).** As the app runs it: about 1.1M input tokens per 120 points (about 9k per point
including the harness; about 50% cached), 3 min with 10 calls at a time, 8 fragment names (AK, OMMY, ory, Greg, …), dialogue
92% byte-exact (100% after whitespace). With the neighbouring time point as read-only context: 5–7 fragments, dialogue
93–94% byte-exact. But one run stitched a line across a time-point edge ("To. For one last time…"), a small verbatim risk
(directive 8). Not recommended until a stricter context note is tested. The persistent fragments are resolved later by
the Stage 2 character slice.

**Cycle 10: whole-story passes.** Foundations (L1–L3) 23–25 nodes. L5 26–30 nodes. 0 rejections, about 30k tokens each.

**Cycle 11: proposed-nosweep ×3.** See the table.

**Cycle 12: does the sweep add enough? Proposed on Julie.** `proposed-sweep`: identity 0.93 ± 0.07 but precision 0.92; +28
relationship nodes and about 190 window-level L5 nodes; 2.6M tokens (6×). `proposed-nosweep` on Julie: 0.95 ± 0.04.

**Cycle 13/15/16: strict Stage 1 context.** See bottom line 8.

**Cycle 14: a third character pass.** Power Rangers 0.946 ± 0.026 (best, consistency 0.90). Julie 0.955 ± 0.049, where a third
pass sometimes adds photographed strangers or an unrelated "AN (V.O.)" under a person.

**Gold corrections (honesty note).** Both gold files were corrected **after** looking at model output: Power Rangers once,
Julie twice. Each correction cites the source text in the gold file's `revisions`/`evidence`, and every run of every variant
was re-measured. Corrections went both ways: references made neutral as ambiguous (shapeshifter forms, unnamed figures) and
same-person references added. The gold is never shown to a model.

**Cycle 17: proposed2-nosweep (characters ×3).** Power Rangers 0.89 ± 0.06 (precision 1.00), Julie 0.96 ± 0.03 (precision
0.99). Weak spot: the single locations call sometimes bails (Power Rangers nesting 36 ± 28).

**Cycle 18: locations twice.** One pass: 49 ± 23 nested (6 runs). Two passes: **72 ± 4** (5 runs). Spot check: mostly sensible
(kitchen inside family home, cave entrance inside Rita's forest, industrial ruins inside the warehouse district). Some
Stage 1 misfiles are nested too ("beam struggle" is not a place). Story Atom stores location-parent LOOPS ("District" inside
"abandoned warehouse district" and the reverse). They appear in every order, the current one included (0–4 nodes per run), because
the write-time cycle check covers born_from only. Counted as a metric; Q28.

**Speaker spot check** (20 random spoken_by links, `proposed2-nosweep`): 18 right, 1 wrong (Alpha 5's "These Power
Coins…" credited to Koa), 1 on a Stage 1 misfile (the cue "KOA" captured as a dialogue line).

**Cycle 19: `proposed3-nosweep` ×3 on both scripts.** The best and most consistent pipeline (see bottom line 5).

**Cycle 20: the whole pre-graph end to end on Luna (`e2e-proposed3`, Power Rangers, ×3).** Stage 1 as the app runs it
on all 460 time points (about 4.2M input tokens, about 40 min with three runs sharing Codex), then proposed3 (about 0.5M). Identity
on the nodes the gold knows: **F1 0.911 / 1.000 / 0.967** (mean 0.96), 10–11 of 11 identities complete. The only "wrong"
pairs put the group node "Ava's parents" under both Trini and Zak, which is literally true. Each run also grouped 26–28 nodes
the gold never saw. They are mostly right (Black/Green Ranger → Koa, The White Ranger → Tommy, Blue Ranger → Marvin, Pink
Ranger → Zoe, ITA → Rita, ANE → Zane). But **Luna's Stage 1 files non-people as characters** ("Coin", "His isolation",
"His corporate upbringing", "Energy", "Big Bang"), and the character pass then hangs them under the nearest person. 117–118
character nodes vs 105 in the older baseline, 16–17 fragment names. Dialogue 92–94% byte-exact (whitespace aside: exact).
Speaker links 71–107. Stage 1 output quality is now the limit of a Luna-only pipeline. It is Story Atom's own extract
prompt, kept unchanged under 13c, so this is reported, not changed.
**Cycle 22: the whole pre-graph as built (`e2e-asbuilt`, ×3).** Luna Stage 1 on all 460 points, then the current
sweep and living. Identity 0.40 ± 0.06 (precision 0.82, recall 0.28), consistency 0.36, 0 speaker links, 14 nested locations, 163 window-level
L5 nodes, 6.1M tokens, about 34 min. Against `e2e-proposed3`: 0.96 ± 0.05, 92 speaker links, 56 nested, 4.7M tokens. (proposed3's
wall time, about 47 min, was measured while other runs shared Codex.)

**Cycle 23: Julie end to end (`e2e-proposed3`, ×3).** Luna Stage 1 on all 935 points, then proposed3. Identity **0.87 ±
0.03** (precision 0.93), consistency 0.54, 188 speaker links, dialogue 99.7% byte-exact, 9.3M tokens, about 65 min. Lower than proposed3 on the
older Julie Stage 1 baseline (0.96). Luna's Stage 1 writes 151–161 character nodes here (baseline 125), with 18–23 fragment names,
and the gold covers fewer of them (45–54 scored pairs). Wrong pairs are fragment mix-ups ("IE" under Evan, "AN" under Adrian). Location
nesting was unstable in this setting (73 ± 65; one run's location passes came back nearly empty). The matching `e2e-asbuilt`
Julie runs were stopped by the 2-hour background limit during their sweep after Stage 1 finished. They are marked INCOMPLETE and
not measured. Julie's current-order comparison is done on the existing Julie Stage 1 baseline instead (cycle 24).

**Cycle 24: Julie, current order (`asbuilt`, ×3) on the same Stage 1 baseline.** Identity **0.54 ± 0.19** (precision
0.84), consistency 0.23, 0 speaker links, 38 nested, 6.5M tokens, about 18 min. Against `proposed3-nosweep`: **0.964 ± 0.005**, 168 speaker
links, 142 nested, 0.77M tokens.

**Cycle 21: Stage 1 kind line (Q29, research only), first 120 points ×2.** Inconclusive. Both versions write a few
non-people as characters in this stretch ("Running Footsteps", "Screaming" as built; "Rita's powerless state" and two action
ids with the line). Most of the junk in cycle 20 came from later in the script. Not pursued further without Nik's go-ahead.

Scoring note: for runs that start before Stage 1, only nodes whose ids the gold knows are scored (new ids are counted as
`unscored_grouped`). The first scoring treated every unseen node as a separate person and showed a misleading 0.37–0.43.

## Recommendation (for Nik's review; nothing merged)

- **Updated after cycles 25–27:** Stage 2 = `proposed4-nosweep` (proposed3 + the speaker pass). Stage 1 = Story Atom's extract
  window 2 (half the tokens, nothing measurable lost) or 4 (a quarter of the tokens, slightly fewer actions and minor extras).
  Adopting the window in the app needs one dispatch change in Story Atom's `local-extract` (build jobs only at window starts)
  plus the setting. Q30.

- Stage 2 order (`proposed3-nosweep`): **character slice (v6) ×3 → props slice → locations slice ×2 → relationships (in_view) → whole-story
  foundations (L1–L3) → whole-story L5**. Add Story Atom's 30-point sweep only when window-level L5 detail is wanted;
  it costs about 6× and lowers identity precision. Living as one big call adds nothing on Luna. If kept, it goes **last**.
- Everything stays Story Atom's own forms and writers. Only prompts, pass order and what each call is shown change.
- Take the `parseForms` fix (Q27) regardless of the order decision.

**Cycle 25: Stage 1 extract window (first 120 points, ×3 per setting; Julie ×3 at 4).** See bottom line 9. New Stage 1 metrics:
`dialogue_tag_ok_pct` (the line occurs in its own time points ±1) and `dialogue_chars`.

**Cycle 26: end to end with window 4 (`e2e-w4-proposed3`, ×3 per script).** See bottom line 9. Gold revision (Power Rangers): ids this
Stage 1 writes, each quoted from the source, were added (`zak_taylor`, `koa_villet`, the cut cue `ko`, `andros_v_o`). The scorer now
counts any Stage 1 id the gold names, not only baseline ids. Every run re-measured. With fewer fragment nodes there are fewer pairs to
score (Power Rangers 13 vs 37, Julie 20 vs 50), so one miss weighs more. Remaining "wrong" pairs: "Ava's parents" under both parents
(true), Interviewer under Reporter (plausible), the fragment "AN" under Ben Russo (Julie, one run).

**Cycle 28: end to end, window 2 + proposed4 (`e2e-w2-proposed4`, Power Rangers ×3).** Identity 0.92 ± 0.07 (one run grouped
"Opponent" under Marvin, a real error). **337 ± 10 of 370 lines with a speaker** (e2e-proposed3: 92), cue agreement 97–98.5%,
2.65M tokens, 21 min. Gold revision 11:05: the group node "Ava's parents" made neutral (two people, not an alias; it sits under both
parents in many runs). Every Power Rangers run re-measured; e2e-proposed3 now 0.97 ± 0.02, e2e-w4-proposed3 0.98 ± 0.02.

**Cycle 27: speaker pass (`speakers-v1` ×1, `proposed4-nosweep` ×3 per script).** See bottom line 10. New metric `speaker_cues`.
Julie's 690 lines without a speaker were sampled (every 25th): nearly all are action or description lines the Julie Stage 1
baseline filed as dialogue ("He keeps walking.", "Rosa holds up the bottle.", a lone "J"). The pass rightly leaves them without a
speaker, so 814/1,504 understates coverage of real speech.

## Open items / next experiments

- Stage 1 kind discipline on Luna (abstractions and objects filed as characters). Story Atom's extract prompt is fixed by 13c. Nik to decide whether a research variant may test one added line.

- Stage 1 context note that forbids text from the neighbours in any field; a larger Stage 1 sample.
- Props slice prompt (owners are rarely written). Q26 decision for prop/location identity.
- 30-point sweep window size (needs a Story Atom constant to be configurable; research branch only).
