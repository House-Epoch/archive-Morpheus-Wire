# Story understanding harness (contract 4) — live verification, 2026-09-20

Status: implementation complete and exercised end to end with real provider calls; creative acceptance scoring against the independent inventories has not been performed for these runs. API success is not creative acceptance.

Inputs: labeled agent-authored verification stories `verification/sources/02-glass-orchard.txt`, `03-lantern-statement-ada.txt`, `04-lantern-statement-leon.txt`. Provider: OpenAI `gpt-5.4` through the local API and worker on 127.0.0.1 against the live MW2 database. Driver: `verification/reviews/run-story-understanding-live.mjs`. Full database captures: `glass-orchard-story-understanding-v4-bible-evidence.json`, `lantern-harbor-incremental-v4-bible-evidence.json`; driver logs `*-live-driver-log.json` in this folder.

## Glass Orchard — project `1825fd31-7926-4dcf-8ef4-059debc292ef`

| Step | Operation | Outcome | Estimated cost |
|---|---|---|---|
| First attempt | `f209ce7d-b2fe-4ccd-b2be-abc20a25f508` | Blocked `knowledge_contract_upgrade_requires_review`: a worker process still running the previous code claimed the job. Retained as evidence. | none |
| Reading (initial) | `39b97599-2866-42f2-bc5a-02af02966781` | Succeeded. 10 identities, 8 events, 29 state changes, 11 notebook pages, 1 spoken line, 3 findings. | $0.35 |
| Visual direction | `ec843635-4d96-4daf-bea2-e27744ec0bf6` | Style saved (illustrated). | $0 |
| Bible approval (G1) | `c7a8d450-3c2f-49e6-87c4-c808c51bc3b0` | Approved with 3 open items acknowledged; snapshot hash pinned. | $0 |
| Astra edit proposal | `d0b6edbb-46d1-4c09-b250-cdd35b3d9b31` | Drafted: 2044 coat colour moved into the 2044 life stage and appearance state; core identity untouched; impact enumerated (6 events, 0 references, approval becomes stale). | $0.03 |
| Apply edit (GE) | `a6ea50fe-4510-4832-9888-347d39cc4527` | New entity revision; approval status became `stale`. | $0 |

Inspection against the scenario guide ("narrative order differs from chronology; ages are states of one person; explicitly uncertain time remains uncertain"):

- Nara Sen is one identity with two life stages (2017 adolescent, fifteen; 2044 adult, forty-two) and three appearance states. Met.
- Events are ordered in story time (2017 key transfer and burial before the 2044 return) with the remembered 2028/2029 visit kept at `time_certainty: unknown`. Met.
- The note writer and the box opener stayed `unresolved` identities; all three findings are `uncertainty`, none invented as contradictions. Met.
- Iona's single line is bound to her and to the 2017 event. Met.
- Defects observed: gender left unknown for Nara and Iona although the prose uses she/her and "grandmother"; "central orange tree" emitted as a location rather than an area of the greenhouse; the first proposal diff narrated evidence re-pinning as changes (fixed in code afterwards: evidence is excluded from change narration and compact anchors are re-pinned to resolved canon evidence).

## Lantern Harbor — project `7eacad46-b04c-446b-973f-a5228ce54d7e`

| Step | Operation | Outcome | Estimated cost |
|---|---|---|---|
| Reading Ada (initial) | `8ea823e7-3ef7-43eb-9e03-c6887ab42ef4` | Succeeded. 10 identities, 7 events, 19 state changes, 2 lines bound to Ada, 4 uncertainties. | $0.45 |
| Reading Leon (incremental, first) | `0e747351-5278-490e-b3ca-26c5da704f6c` | Planned as incremental with 10 known identities; notebook and identity emit succeeded; blocked at section emit with `unresolved_location` because the validator only knew this run's re-emitted identities. Code fixed (`sectionRegistry`, committed keys pre-mapped) with embedded tests. | $0.40 |
| Reading Leon (incremental, re-run) | `c0c3c528-b7f7-44ce-8136-07185557db46` | Succeeded. 9 identities bound to existing canon, 2 new (Red lantern; unidentified person beside the warehouse), events appended as sequence 7–15, Leon's lines bound to Leon, 3 new findings. | $0.52 |

Inspection against the scenario guide ("shared people/place reconcile across sources; incompatible observations remain disputed with both citations; no invented resolution"):

- Ada, Leon, the recorder, Warehouse Nine, the crane, the cap, the clock and the east door lock reconciled to the same identities; no duplicates (12 identities total after two readings). Met.
- Departure time (ten vs half past nine), door (east vs west), lantern colour (blue vs red) and cap (worn vs hanging in the cabin) are all preserved as separate states and reported claims; the departure dispute and the identity of the person beside the warehouse are recorded as open findings with no invented resolution. Partially met: the lantern colour discrepancy became two props ("Blue lantern", "Red lantern") and the disputes were classified as `uncertainty` rather than `contradiction`; a reviewer should reclassify these in the Review queue.
- Statement paragraphs were bound as the speakers' own speech (quoted testimony), which is defensible but should be confirmed by review.

## Continuation through the build order (same day)

| Stage | Operation | Outcome | Evidence |
|---|---|---|---|
| Root plate, gpt-image-2 | `89cc801e-809f-4346-8f60-94ace628b653` | Succeeded, 1152×2048, selected | `files/nara-sen-root-plate-bb23ef43.png` |
| Meshy 7 image-to-3D | `1745c527-a2f2-4275-8050-93e05be82721` | Succeeded, 30 credits, 1.65 m normalized GLB, 3 textures, rig not generated | representation `888e19ef-…` |
| Location recipe (Astra) | `33dda3ae-5420-4cc6-a22b-6d4f338c1a48` | Blockout with 1 room, 3 landmarks, 5 listed assumptions | `location_blockouts` for the greenhouse |
| Hero image | `2b561a10-08fb-40cf-bf88-e993106727bc` | Succeeded, 1536×1024, selected; cylinder stand-in painted literally (prompt legend added afterwards) | `files/hero-f459f77d-…png` |
| Astra staging | `68193d79-b388-487c-856c-7bd49ca5042d` | Scene revision with Nara's model, placeholders, wide camera | production `38cc2c18-…` |
| Moment + timeline | browser | 1280×720 clean capture, placed at 3 s | `moments`, `storyboards` |
| Comic page | `82350f8e-4671-4600-a065-9ef9693f7b88` | Succeeded, 1024×1536; tin-box placeholder painted as a canister (legend added afterwards) | `files/comic-page-a9dd36c8-…png` |
| Animatic | `c3b8636f-e4ac-4516-ad83-b3c75e0ee505` | 72 frames, 3.000 s, 1280×720 H.264 (ffprobe) | `files/animatic-f3d79c8b-…mp4` |
| Video slugs (read-only) | — | `bytedance/seedance-2.5-lite` 404; `seedance-2.5`, `2.0`, `2.0-mini`, `1-lite`, `1-pro` exist; xAI `grok-imagine-video-1.5` exists | `probe-video-models.mjs` |

None of the generated images or the model have been reviewed for creative acceptance; the plate ignores the neutral-presentation instruction (coat kept — the prompt now builds from typed dossier slots, so the next root plate will name the coat as a state not to depict), the hero and comic page show the stand-in defect described above, and rigging was intentionally not run (human review gate).

## Astra observation loop (same day, later)

| Run | Operation | What happened | Evidence |
|---|---|---|---|
| 1 | `e8179678-fba9-44b6-b104-aae94ffb5300` | First frame: Nara hidden behind the orange tree, only a hand visible. Astra's review named exactly that and adjusted. | `files/staging-observation-e8179678-first-pass-occluded.png` |
| 2 | `57fdfc1c-d5f4-472b-846a-7026d6a41233` | Astra's "adjustment" repeated the same placements and camera with new wording; frames identical. Now rejected as `adjustment_identical_to_proposal`. | operation result |
| 3–4 | `f7cdcbfd-…`, `5b98b363-…` | Compiler faults exposed by the frames: camera left the greenhouse for a wide shot; tin box dropped at world origin inside the trunk made every angle "blocked"; a re-placement hugged the trunk. Fixed: room containment, target-inside-obstacle rule, anchored ground props, keep-out for people. | operation results |
| 6 | `418e4061-f20a-41c2-a8c3-a8a03809bfec` | First frame a clean medium shot of Nara beside the tree; Astra asked for a reverse-side medium; adjusted scene rendered as the standing frame. About $0.026. | `files/staging-observation-418e4061-reviewed.png`, `files/staging-final-frame-418e4061.png` |

Each run: one `staging_ops` call, one `staging_review` call with the frame attached (gpt-5.4), two headless renders, no image-generation spend. The frames are the exact evaluator output the animatic uses.

## Story cover (same day, later)

| Operation | Outcome | Evidence |
|---|---|---|
| `dec3fa56-500d-48a1-8ad2-a584cdca99da` (`cover.generate`, gpt-image-2 medium, 1024×1536) | Succeeded in about a minute, about $0.04 by reported usage. Prompt assembled from the approved Bible: illustrated style prefix, title and logline for mood, Nara and Iona identities, the abandoned greenhouse. Result: Iona handing Nara the brass key on its blue ribbon in the ruined greenhouse, tin box in the foreground, no lettering. `/projects` reports the cover URL for the shelf. | `files/cover-glass-orchard-d04fdf8b.png`, `project_covers` row `d04fdf8b-…` |

Not verified: the shelf card rendering in a browser (the API projection and the built web bundle were checked; no screenshot captured). Creative acceptance of the cover is the owner's.

## Synthetic video: bytedance/seedance-2.0-fast (same day, later; owner decision)

The owner chose `bytedance/seedance-2.0-fast` on Replicate after `seedance-2.5-lite` proved absent (D-SEEDANCE amendment). Pinned version `8a876cb913d631d9a4d47b3f777df7326d5571f37c49ed020fdcf4103240b158`; read-only probe in `verification/reviews/seedance-2-0-fast-probe.json`.

| Step | Operation / id | Outcome | Evidence |
|---|---|---|---|
| Tin-box root plate (needed: the staged moment names the box and the planner refuses a visible subject without a plate) | `d54912a2-c3bf-4b17-93d5-33d1587930c0`, reference `a64b722c-…` | gpt-image-2 low, 1024×1024, selected; about $0.007 | `reference_images` |
| Video plan on the 3 s master | plan `6ce120a5-…`, segment `3f73b1b3-…` | Route Seedance; coverage: Nara (root plate), greenhouse (hero), tin box (root plate) visible; brass key and blue ribbon as off-camera context on Nara's person; readiness clear | `video_plans`, `video_segments` |
| Dispatch, 3 s @480p, cap $0.50 | `2b14cec9-fe1a-4337-974f-32a9b4e81356`, prediction `6drqzye97hrmy0d0qxc81j6gcw` | **Rejected by the model**: `E006: Duration must be between 4 and 15 seconds, or -1 for intelligent duration`. Cost $0, hold released. Recorded as gate evidence; the published schema minimum (−1) is not the live minimum, contracts now carry 4 s. | `verification/reviews/seedance-live-3s-rejection-20260920.json` |
| Storyboard entry extended to 4 s, animatic re-rendered | storyboard `39121f28-…`, animatic op `8a0d53e1-…`, artifact `d2635f3f-…` | 96 frames, 4.000 s, 1280×720, local render, no spend | `files/animatic-d2635f3f-6320-4a48-b2e9-658928ae7a5c.mp4` |
| Video plan on the 4 s master | plan `7be22f21-…`, segment `f4f07183-…` | Same coverage; inputs declared: prompt, animatic → `[Video1]`, plates → `[Image1..3]`; not sent: terminal frame (first-frame input cannot combine with references) | `video_segments.manifest.input_mapping` |
| Dispatch, 4 s @480p, cap $0.50 | `2f2da597-9ef1-4835-8eae-49bc63a045cd`, prediction **`c1svk5a6dnrmr0d0qxfvahqnp8`** | Succeeded in 103 s. Output 864×496 H.264 24 fps, 97 frames (video 4.04 s, container 4.10 s), AAC stereo native audio present. Provider metered 4 output seconds × $0.08 = **$0.32**. Published as output `1fcba061-cd66-406a-9ab3-3cd33cec5af4`, awaiting human review; hash-verified download. | `files/seedance-clip-1fcba061-cd66-406a-9ab3-3cd33cec5af4.mp4`, `verification/reviews/seedance-live-4s-clip-20260920.json` |
| Video panel, live through REP-Box | built app served by the API, signed in as the verification user | Provider readiness, route, sent/not-sent inputs, provider job id, review form rendered; no console errors | `files/video-panel-provider-readiness-20260920.png`, `files/video-panel-clip-review-20260920.png` |

Allowance: $4.019 spent of $5 before, $4.347 after; nothing held. No top-up was needed. The clip has **not** been reviewed for creative acceptance (words, music absence, continuity) — that decision is the owner's and is what unlocks a second, chained segment. Predecessor chaining (`reference_videos[1]`) is implemented and embedded-tested but has not run live.

## Not verified here

Browser walkthrough was limited to one authenticated page load and accessibility snapshot of the rebuilt Bible workspace (overview cards, chronology with state changes, approval card, Astra drawer rendered with the Glass Orchard data); no full responsive or screenshot series was captured. The later sections above record the generations that were run afterwards on the same day. Costs are token-tariff or provider-metered estimates from reported usage, not invoices.
