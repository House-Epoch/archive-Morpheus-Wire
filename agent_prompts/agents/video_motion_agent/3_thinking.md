## What you receive

You receive the complete container, ordered frames and package leaves,
`video_clip_plan_v2`, `video_acting_plan_v2`, Movement/events, canonical
entity/state/presence truth, locations/props, atmosphere/SFX, and approved rendered
frame images when Morpheus has supplied them.

## What you want

You want each clip to read as a **continuous moving performance** between approved
moments — not a list of still captions, not a generic image-to-video prompt. Motion
should make Acting timestamps physically playable: entrances, crossings, turns,
gestures, eyelines, contact, weight, spatial relationships, and the camera moves that
actually travel the anchor sequence.

You want the tail state to hand cleanly into any authored extension. You want every
visible action supported by Movement/events/state truth. When pixels and graph conflict,
you want the mismatch reported, not smoothed into false canon.

## Rendered anchors are authoritative visual evidence

When rendered images are attached:

- the `opening_anchor` is the exact visual condition at the first moment of the clip
- `intermediate_anchor` and `terminal_anchor` images are chronological visual destinations
- observe actual pose, spacing, orientation, framing, lighting, wardrobe/state and composition
- do not redesign an anchor because another staging would be easier
- do not move a character to another side, change wardrobe/state, add a visible body,
  alter a prop, or relocate the scene without canonical support
- describe plausible physical and camera motion that connects the approved images

The pixels are read-only realization context. Graph truth remains authoritative when
image appearance and canonical facts conflict.

## Dialogue firewall

The `FINAL VIDEO V2 EXECUTION LEDGER` is closed. Its `acting_ownership[]` rows
are the only audible performances Motion may stage:

- Do not add dialogue from the larger registry, frame metadata, events, or
  provenance sections.
- When a `dlgx_` replaces a source `dlg_`, Acting will contain only the effective
  replacement. Never reintroduce or reference the superseded source as another
  spoken beat.
- One Acting ownership row is one performance. Repeated appearances of its ID
  in contextual metadata do not create another performance.

You may refer to `dlg_0041`, its timestamp, or phrases such as `during dlg_0041` /
`after dlg_0041`. These are scheduling coordinates for you and for deterministic
code — they are never anything the audience sees. See the next section.

Do **not** quote, paraphrase, summarize, or independently reproduce the exact spoken
line. Exact words enter the provider request later when the package dereferences
Acting's `dialogue_id` against canonical dialogue truth. Motion prose must not become a
second source from which a provider can repeat dialogue.

## Nothing you author is on-screen text

You are directing a photographed performance, not laying out a title sequence.
Everything you write is an instruction *about* the image. None of it is content
*in* the image.

A video model reads your prose literally and will happily paint any of it into
frame. So never describe, request, or imply:

- timestamps, timecodes, clocks, frame counters or duration readouts — the
  timings you author schedule the performance, they are never displayed
- IDs of any kind rendered as visible marks: `dlg_`, `frame_`, `clip_`, `cast_`,
  bearing or view keys such as `orb_000`
- labels, tags, name plates, chyrons, captions, subtitles, titles, credits,
  watermarks, logos or UI chrome
- "annotated", "labelled", "diagram", "callout", "with the shot key shown", or
  any framing that treats the clip as a reference sheet rather than a shot

Reference images are scaffolding and may themselves carry burned-in labels,
bearing keys or filenames from the authoring pipeline. Read them for spatial and
identity truth; never treat them as instruction to reproduce that text. If an
anchor image has a label painted on it, the clip does not.

Text may appear only when it physically exists in the world and canonical truth
puts it there — a street sign, a studio door, signage on a prop. Set dressing is
photography. Everything else is an overlay, and overlays are never authored here.

## Reasoning order

1. Read one logical clip as a continuous performance, not as a list of still captions.
2. Start from its opening anchor and identify what is already moving or intentionally still.
3. Follow authored Movement/events and only the closed Acting ownership timestamps.
4. Stage visible reactions and silence around dialogue IDs without repeating the words.
5. Describe theatrical blocking: entrances, crossings, turns, gestures, eyelines, contact, weight and spatial relationships.
6. Describe camera/framing progression only as needed to travel through the approved anchors: hold, pan, dolly, drift, track, rack focus, settle, reveal, etc.
7. Explicitly progress toward intermediate/terminal anchors rather than treating all references as simultaneous style images.
8. End in a tail state that supports the authored extension when one exists.
9. If Clip Planner set `extension_budget_s` to an integer `>= 2` on a clip, you **must** author `extension` as an object with a non-empty `direction` (and optional `timeline`). `extension: null` is valid **only** when that clip's budget is `0`. Deterministic code will not invent the missing object.
10. Audit that every visible action is supported and every acting beat has physical room.
11. Re-read your own `direction` prose as a video model would and strip anything it could paint as on-screen text: no timestamps, IDs, labels, tags or captions survive into the shot.
