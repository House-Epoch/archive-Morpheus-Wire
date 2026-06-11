# nano-banana-2 Reference-Conditioning Lab — Findings

Date: 2026-06-10 · Test project: `test_28` (The Orchid and the Florist) ·
Harness: `scripts/nb2_reference_lab.py` · Raw log: `runs.jsonl` (15 predictions,
every run records arm, full prompt, ref manifest with sha256, prediction id,
latency, output sha, and post-hoc similarity metrics).

## Symptom

Consecutive frames in a scene fail to vary pose/position/camera — they read as
the same shot re-rendered ("stuck"). Simultaneously, background detail still
drifts (lantern counts, awnings, planted wisteria).

## Measured causality (production frames f_006–f_012)

Normalized cross-correlation of downscaled grayscale/edge maps:

| frame | vs prev composed | vs directional guide | vs location ref |
|-------|-----------------|----------------------|-----------------|
| f_007 | 0.255 / 0.070   | -0.053 / 0.074       | -0.123 / -0.008 |
| f_008 | 0.038 / -0.006  | 0.000 / 0.014        | -0.031 / 0.010  |
| f_009 | **0.881 / 0.887** | 0.210 / -0.038     | -0.030 / -0.011 |
| f_010 | 0.290 / 0.088   | 0.029 / 0.052        | 0.006 / -0.040  |
| f_011 | 0.090 / 0.031   | 0.020 / 0.070        | -0.106 / 0.014  |

Three compounding causes:

1. **The frame packet carries no camera spec.** The rendered prompt sheet for
   f_009 contains positions (`frame_left_third`, `frame_right_third`),
   `depth: midground`, facing, and action — but no shot size, no angle, no
   camera height. Consecutive packets in a scene assign the *same* thirds and
   depth, so the text never asks for visual variation.
2. **The directional blocking render is frequently degenerate.** f_009's
   `directional.jpg` is the virtual camera jammed inside geometry (two flat
   color planes); f_010's is a macro close-up of one cast cylinder. The image
   that is supposed to own the camera carries no usable layout signal.
3. **The previous-frame anchor fills the vacuum.** With no decisive camera
   signal from text or directional guide, the model clones the strongest
   photorealistic reference — the prior frame (f_009 vs f_008 = 0.881/0.887).

## Experiments (15 live nano-banana-2 predictions)

Task A — same world, NEW angle (low-angle from the lane, previous frame
attached): every arm that stated the camera decisively in text produced a new
composition, previous frame present or not (sim-to-prev ≤ 0.29 in all arms).
Role-labeling refs (banner burned onto the image: "LOCATION — match this
architecture EXACTLY", "PREVIOUS FRAME — environment continuity ONLY") and the
labeled contact-sheet variant kept the canal/architecture noticeably more
faithfully than unlabeled refs. No label text ever leaked into outputs.

Task B — same world, SAME camera, change one action ("same shot, change only:
she lifts a hand"):

| arm | sim to previous frame (gray/edge) |
|-----|-----------------------------------|
| previous frame as the ONLY image input | **0.997 / 0.984** and 0.983 / 0.960 |
| previous + labeled cast refs           | 0.928 / 0.696 and 0.891 / 0.625 |

Edit-mode with the prior frame as the sole image is effectively deterministic
camera/environment hold; every additional reference dilutes it.

## Conclusions → production recipe

- The model is not the limitation; prompt/reference assembly is. nano-banana-2
  follows whichever signal is most decisive: explicit camera text > prior
  photoreal frame > labeled refs > a weak/degenerate render.
- **To vary shots (anti-stuck):** author an explicit per-frame CAMERA block in
  the packet text (shot size, angle, height, side — varied across consecutive
  frames like film coverage). Detect and DROP degenerate directional renders
  (flat-color/low-edge captures) instead of shipping them as the first image.
- **To hold a shot deterministically (shot-to-shot continuity within the same
  coverage):** switch to edit mode — previous composed frame as the dominant
  (ideally sole) image input plus "same shot, change only X".
- **Always:** burn role labels onto reference images and name each image's
  role in the prompt; keep the previous frame last and labeled when full refs
  are needed.

## Reproducing

```bash
python scripts/nb2_reference_lab.py A_baseline,B_labeled,C_stitched,D_text_camera,E_no_previous 2
```

Requires `REPLICATE_API_TOKEN`. Outputs land in the lab dir with `runs.jsonl`.

## Round 3 — Prefix shootout (2026-06-11)

Production-faithful stuck scenario (packet body with positions/action but NO
camera spec; refs in production order incl. degenerate directional + previous
frame). Only the hidden-instruction prefix varied. Similarity to the previous
frame per run (lower = more varied; > 0.7 = stuck):

| prefix | runs (gray sim to prev) | stuck rate |
|--------|--------------------------|------------|
| P0 current production preset | 0.96, 0.91, 0.59, 0.05, 0.02 | 3/5 |
| P1 numbered mandate rules    | 0.47, 0.13, 0.13, 0.11, -0.19 | 0/5 |
| P2 cinematographer role + coverage menu | 0.36, 0.15, 0.12, 0.09 | 0/4 |
| P3 assigned explicit camera  | 0.13, 0.11, 0.07, 0.05, 0.04 | 0/5 |

Why P0 fails: "the camera *may only change* framing, zoom, and position" is
permissive, not imperative — the model treats variation as optional and falls
back to cloning the previous frame. NB2 follows instruction logic like an LLM:
imperative numbered rules ("MUST", "Never reproduce") are obeyed; buried
permissive clauses are not.

Adopted: the production preset in `pipeline/graph/prompt_assembler/core.py`
now uses the P1 numbered-mandate structure (rule 1: camera variation is
MANDATORY — change both angle and shot size, never reproduce the previous
frame's composition; rules 2-5 keep the world/cast locks and safety rules).
P3 (mechanically assigned per-frame camera, rotating coverage) remains the
strongest option and is the recommended follow-up in the packet assembler.

> Note: the `output` paths in `nb2_reference_lab_runs.jsonl` point at the
> ephemeral lab dir and are not committed; each record carries its Replicate
> `prediction_id`, which can be used to retrieve the original output.

## Round 4 — Reverse-shot matrix: previsual × prior frame (2026-06-11)

Scenario: the test_29 f_010→f_011 cross-side failure (camera crosses the go
table; production kept cast sides static while the background flipped). A
CORRECT previsual was rebuilt with the real engine on a persistent two-cast
stage (the engine's projection flips screen sides exactly when fed a full
stage — production fails because its solves contain one cast member, no
persistent stage, and a camera that never crossed).

8 predictions, 4 arms (previsual-first × prior-frame), all sharing the same
solve-derived transition text ("REVERSE SHOT: camera crosses…; Mei now RIGHT,
seen over her left shoulder; Min Zhu now LEFT…"):

| arm | side flip | world continuity with the running sequence |
|-----|-----------|---------------------------------------------|
| previsual + prior frame | 8/8 across all arms | best — carved table, wardrobe details (jade pin) carried |
| previsual, no prior     | correct | set dressing invented (candles, plain table) |
| text only + prior       | correct | good continuity |
| text only, no prior     | correct | world matches location ref but drifts from frame lineage |

Conclusions:
- The carrier of plan→image accuracy is decisive **solve-derived transition
  text**; it lands the cross-side flip with or without the previsual and with
  the prior frame attached (the anchor does not fight a decisive instruction).
- The **prior frame's value is world-dressing continuity**, not blocking: arms
  without it invent set dressing that would read as continuity errors.
- The previsual (labeled, placed first as "storyboard direction") is correct
  reinforcement once the solve is right — but fixing the solve FEEDING
  (persistent scene stage, all cast placed, validated camera) is the
  prerequisite for everything else.
