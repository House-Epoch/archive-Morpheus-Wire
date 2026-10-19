> DECIDED WITH NIK (2026-10-19, partial storyboards): for one to six real time points, keep the fixed 3x2 grid and all specified sheet/board dimensions. Fill real moments in workspace order and leave unused cells blank. The prompt, crops, review and composed board must not invent filler moments.

> DECIDED WITH NIK (tagged images): store BOTH copies, linked to the same node. The TAGGED copy (name label burned in) is the only one fed to generation. The CLEAN copy is the only one shown in the UI and offered for download.

# 04 · MEDIA WIRING — schema → media, deterministic (no agent judgement)

Each generation: READ schema fields → FILL template ([slots] by code) → ROUTE → OUTPUT + DISSECT → WRITE media fields.

## Model routes (DECIDED)
| Route | Model | Note |
|---|---|---|
| Cast turnaround base (text-only) | Seedream 5 Flash | 1 credit |
| Prop state grid | Seedream 5 Flash | 1 credit |
| Every EDIT / multi-ingredient image: person_age, wardrobe, condition, prop_mode, place_landmark, sublocation, tour, location draft→icon→final, states, identity variants, style transfer, storyboards, frame edits, cover_edit | **Nano Banana 2.1** (primary) | 1.5 credits. Nik chose it knowing it costs ~1 credit more than GPT medium. GPT Image 2.5 flare medium = fallback |
| Comic page | GPT Image 2.5 flare high | fallback nano_banana_2_1, 2:3 |
| Video clip | Seedance 2.5 omni_reference | 480p, native audio, ≤30 s |
| Voiceover | Higgsfield text2speech_v2 elevenlabs | |
Already applied on Morpheus `samo` (commit 48d9851, `src/core/execution/plates.js`, provider-execution SKILL). Still to sweep: director-boards, moodboard, reference-plates, workflow-orchestrator, state-reference-plates skills, `src/core/tools/production.js`.

## Cast · identity — one-shot turnaround
Template: `[STYLE LINE] Character turnaround sheet of [NAME]: [age], [hair], [clothing], [face], [condition]. Panel A full body front, B full body back, C head-and-shoulders icon, D both-eyes close-up strip, E [mark close-up | mini head turnaround]. Plain white, no text.` 16:9, 2048×1152 → dissect A 648×1152 · B 648×1152 · C icon 752² · D 752×197 · E 752×197. Writes identity.media (sheet, front, back, icon, eyes, strip). Age variant = edit of base sheet. Strip E = head trio by default; notable mark → close-up of mark.

## Cast · state
`Edit image 1. Same person, same sheet layout and panels. Change only: [difference].` image 1 = OWN identity sheet; never state-from-state; same dissect lines; reuse matching later looks.

## Location — 3 generations
1 DRAFT 16:9 text-only: `[STYLE LINE] Dollhouse cutaway seen from exactly 90 degrees above: [NAME], with the roof lifted off, satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole building fits inside the frame with margin. Contents: [CONTENTS incl. sub-locations]. Neutral overcast light, no shadows, no people, plain white surround, no labels.` (exterior: no roof line; walls → street edges + curbs)
2 ICON 1:1, image 1 = draft: `The reference image is a top-down floor plan of [NAME]. Render a perspective view at eye level inside this exact space, matching the floor plan's layout and object placement. [CONTENTS]. Crisp detail, rich real textures, [LIGHTING], no people, no text.`
3 FINAL 16:9, image 1 = icon, image 2 = draft, STATIC: `Edit image 2. Keep the dollhouse cutaway exactly the same: same layout, walls, objects and placement, seen from exactly 90 degrees above. Match quality to image 1: same texture, material detail, clarity and liveliness.` Fallback: draft.
Sub-locations: drawn in parent's dollhouse; own eye-level perspective only. Location states: physical only, `Edit image 1. Same layout seen from exactly 90° above. Change only: [difference].` Lighting/time of day is NOT a state.

## Prop — one grid
`[STYLE LINE] Prop sheet of [NAME], [look]: a grid of [cols]×[rows] equal square cells, one per state in order: [base, state 1 …]. White background, no text.` cols = ceil(√N), rows = ceil(N÷cols); nearest supported ratio, pad white cells; crop cell i; icon = base cell.

## Time point resolve (code, no generation)
For each entity at T: state whose time point IDs include T, else identity/base.

## Storyboard (6 time points)
Prompt = source only: `[STYLE LINE] Six film frames, one per cell of image 1, in order: 1 [verbatim T1] … 6 [verbatim T6]`. Input order: 1 SHOT LAYOUT SHEET (code-built 3×2, 3024×1296, each cell = that time point's graph details only, auto-fit text, floor 6 px) → location sheet → cast sheet → prop sheet → style ref (only place style ref is used). nano_banana_2_1 21:9 3024×1296 → cells 1008×648 → trim 40 top / 41 bottom → 1008×567 → upscale 1088×612. Redo one frame: A EDIT (frame as image 1 + change) or B REGENERATE (1-cell layout, 16:9, sliced sheets). Redo scene = rerun grid.

## Director board (code, internal, 5040×2160 21:9)
6 frames 1088×612 at x 56/1200/2344, y 56/1108; 420 px text band (dialogue + verbatim + time point). Sidebar x 3544→5023: cast area 1479×1274 + location top-down 1419×798. Cast tiers: 1 = OPTION 2 layout (A B C across, D eyes full width, E profiles full width) · 2 = two stacked sheets 1132×637 · 3–5 = column cards · 6 = 2×3 sheets 738×415 · 7–9 = front+back 234×416 · 10–18 = front only. Billing order left→right, top→bottom. User sees only the 6 frames as WebP.

## Video prompt
`GENRE: [genre] — [description]. One continuous shot sequence following the director board, frames 1→6. 0–5 s: [T1] 5–10 s: [T2] … 25–30 s: [T6]` — no media style, dialogue rides inside the source. Inputs (4): director board → location sheet → cast sheet → prop sheet.

## Comic page
`GENRE … MEDIA STYLE … Make a comic book page with panels, one per cell of image 1, in reading order. Use comic jargon: onomatopoeia, speech bubbles and captions, text EXACTLY as written in the source. 1 [T1] … 6 [T6]` Inputs: panel layout sheet · cast · location · prop · style ref. Fewer panels OK. Not dissected.

## Stitched reference sheets (code, PNG 16:9) — priority-drop
Fill in priority order; when crowded, cut lowest priority, never shrink top ones. Cast (billing order): front, back, icon, back of head, eyes, rest; state at T replaces identity crops; cap 9. Per board, the cast sheet holds ONLY cast appearing in that board's time points; if more than 9, drop lowest billing first (decided with Nik). Location: dollhouse top-down first, perspective icon, sub-locations by connection count. Prop: resolved cell at T, by connection count. Style sheet: L6 style ref.

## Media rules
Every node can hold images. Store unmarked originals only; users see CDN WebP; full-res on request. Tags (entity name black box top-right; STYLE REFERENCE ONLY diagonal yellow band) stamped by Morpheus on the fly at generation time only. Old versions linked, never deleted.
