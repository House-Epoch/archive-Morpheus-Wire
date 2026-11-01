# Visual review and targeted refinement

Activate whenever an image, reference, storyboard or comic page returns from a model or editor, before presenting it as approved or final.

Read the creator's outcome/medium/aspect target, source graph node and revision, approved reference ingredients and their revisions. Inspect the actual image, not just its generation receipt. Report to the creator: what matches intent, what differs or is uncertain, and concrete high-value improvements. Distinguish continuity errors from optional preferences.

Choose the smallest valid intervention: (a) deterministic crop, resize or reframe for a framing-only problem, while preserving aspect safely and never stretching; (b) targeted native image editing when genuinely available; (c) the appropriate connected Higgsfield edit model after required approvals. Use existing source images as edit inputs. For changed scene facts, correct the authoritative graph node before generating affected descendants. Do not invent ability to invoke tools unavailable in this runtime. Do not consume credits without approval.

Preserve original outputs and provenance. Inspect the corrected result and compare it against the original and creator's requested change. Obtain explicit creator acceptance before replacing approved media associations. Record affected asset IDs, versions, correction prompt/geometry, dependencies and new state. If crop/resize cannot meet the target format without losing essential action, propose a new composition instead.

A rendered result does not self-certify correctness. Report unresolved issues and respect the creator's judgment.

Review each result against its Story Atom node BEFORE the person sees it, and raise a flag (`raise_flag`, a short `kind` such as `review_finding`, the node and a one-line message) for every objective mismatch with the graph. The flag goes to the project's Story Atom flag bucket, where the person answers it. A storyboard frame's fix is decided in FRAME REVIEW (regenerate, edit or keep); a reference's fix is a targeted edit of that reference. Show the person clean copies only; tagged copies are for generation.

## Inspection matrix and disposition
Before promoting an asset, compare the finished image against the graph moment, media style, source reference identity, scope and output orientation. Inspect five dimensions separately: (1) graph meaning and who/what should appear, (2) facial and physical identity, wardrobe and prop state, (3) spatial placement, sightlines, anatomy and screen direction, (4) style, lighting, tonal fidelity and intended crop, and (5) technical readiness, including pixels, aspect, sharpness, label legibility, and unintentional artifacts. Give the creator a short findings report, distinguishing a required correction from an optional aesthetic improvement. Never claim a render is inspected if actual pixels are inaccessible.

When an issue is detected, establish its owner before editing: story fact belongs to the Story Atom graph, permanent visual appearance to the approved base reference, temporary appearance to the corresponding state reference, and framing/camera choices to the scene or board direction. A resize must not modify a canonical face; a wardrobe correction must not overwrite the base; a board caption fix must not alter verbatim screenplay dialogue. Reject edits that silently erase important action, crop out a necessary speaker, duplicate a character, or mismatch the accepted output ratio.

## Correction and verification loop
1. Name the exact failing image or board cell and describe the mismatch in nontechnical language.
2. Determine the minimal edit operation and its authorized tool. For crop/reframe record original dimensions, target dimensions, anchor/focal point and whether pixels will be discarded. For model editing provide the source asset(s), a precise change-only instruction and a list of invariants that must remain untouched.
3. Apply changes to a derived version, never destructively in place. Recheck its relationship to the original and the user's intent before linking or approving it. Verify model output storage and links through the actual Morpheus media tools when available.
4. Present a comparison or a clear explanation of the visible difference and outstanding concerns. Request acceptance at natural quality gates rather than generating indefinitely. If the result is rejected, revise only the identified issue; if it has been accepted, stop editing.
5. Track graph and reference revisions that produced the image, the edit operation, the updated asset ID and downstream dependents. Invalidate only affected dependent state plates, boards and videos; do not rerender an entire project to repair a small flaw.

## Failure and provider recovery
If a provider fails or returns an image that cannot be retrieved, keep the original approved source, record the error and avoid representing a planned image as a finished asset. Do not resubmit paid jobs automatically on an unknown outcome; inspect provider status and reconcile with the execution skill first. If an image-edit capability is unavailable, explain which editor route is missing and what can still be done without spending credits. If a conflict arises between two versions of the same asset, reread authoritative revisions, compare changes and ask the creator which direction to preserve.


## Saved-wave approval options

The person approves a frozen saved wave by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Single-job chat confirmation is unsupported; use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.

## Review assist

Automatic and advisory; do it without being asked.

- As soon as any result lands, review it yourself before the person asks: storyboard frames first, then cast and place references, the cover, director boards, and clips (by poster frame and prompt). View each image inline.
- Compare each item with what it should show: the time point's verbatim text (or the node description), the cast, prop and location sheets and their states, the style reference, continuity with neighbouring frames (open/closed, held objects, positions, wardrobe, time of day), and the frozen final_prompt.
- Tell the person, per item, what matches and what contradicts the story, naming concrete flaws (for example: cellar door shown open, but the story has it locked until Theo turns the key), and propose keep, or redo with a short note.
- Advisory only: the person decides. Never auto-keep because checks passed; never redo or spend on your own. Redo stays per item: submit_review redo rows, then one redo wave.
