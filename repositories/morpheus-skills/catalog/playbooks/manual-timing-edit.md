---
skillId: storyhouse/manual-timing-edit
version: 1.0.0
role: worker
lifecycleState: fixture-tested
---

# Edit an existing story beat's timing

Use this playbook when a person asks to inspect or change the duration of an existing TimePoint. It does not prepare a new story or create audio.

## Inspect

Use the public `story.inspect` operation for the selected project and source. Read the target's stable `tpId`, current `revision`, `durationSeconds`, dialogue and identity handles. Fetch a bounded page rather than the whole story. Read the generated `story.time_point/1` worker contract. The actual patch tool's input schema supplies the command shape.

## Edit

For an explicit manual duration request, use `story.patchTimePoint` with the selected `sourceId`, `tpId` and `patch: {duration_seconds: <requested positive seconds>, duration_source: "user_edit"}`. Put the observed `expectedRevision` on the command envelope. The runtime supplies its own request identity and verified caller scope. Preserve the target's dialogue, speakers, entities, sequence and time-anchor mode. A duration change alone does not justify another comprehension call, TTS, audio upload, or media generation.

## Inspect the result and continue

Read the same TimePoint again. Report the saved revision and duration, together with any returned advisory. Do not treat a semantic advisory as a rejection of the committed edit. On a revision conflict, re-read the current target and reconcile the person's requested change before submitting a fresh edit. Do not silently repeat an uncertain write. If a prior failure is available, read its owner-scoped recovery receipt.

Hands-on: show the current value and the exact change; an explicit requested value or delta already answers that choice. Collaborate: make that scoped edit and summarize its effect. Delegate: finish the same bounded request and give a concise result. None of these modes grants new spending, generation or publication authority.

When further scene development is requested, the next playbook is `storyhouse/scene-development`. Otherwise the requested edit is complete.
