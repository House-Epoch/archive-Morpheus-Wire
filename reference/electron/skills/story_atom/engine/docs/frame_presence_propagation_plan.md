# Presence Propagation Plan

## Finding: `xtr_` / `crd_` are dropped before the picture is composed

Canonical `xtr_` and `crd_` presence is attached to story events through `applies: [chr_...]`. The data exists upstream. The failure is at context assembly: the segment-9 working set is bounded by `AgentSpec.load_bearing`, and neither the film picture consumer nor the comic one declared `xtr_` or `crd_`. Applicable extras and crowds were therefore filtered out mechanically before the call that composes the picture they stand in.

This is an architectural drop, not a prompt omission. A room composed empty is byte-for-byte a room that was empty, so no downstream check can fire.

## Ownership: identity and applicability are two different jobs

**This supersedes any earlier wording that made `presence_agent` the sole origin of non-cast bodies.**

Identity declaration and event applicability are separate concerns:

```text
wave-2 body roster          declares source-established identities/populations
  cast_   featured principals
  xtr_    source-established distinct non-cast bodies
  crd_    source-established / recurring populations

presence_agent (post-chrono) maps known non-cast presence onto events
  xtr_/crd_ -> applies[] -> chr_
  and may mint genuinely inferred environmental/background presence
  where the source did not establish it and the event/place requires it
```

The early declaration exists so that pre-chrono layers can reason about bodies the source already established without causal time travel. Presence still owns post-chrono event applicability and limited genuinely inferred background population.

Therefore:

- do not move all non-cast identity minting back into `presence_agent`;
- do not make pre-chrono layers depend on post-chrono-only ids;
- do not remove Presence because the roster moved earlier;
- **the downstream join must be producer-agnostic.** It cares only that canonical presence nodes exist and that their `applies[]` mapping is available by picture time.

## The join

For every `chr_` a picture chunk represents, resolve every `xtr_` and `crd_` whose `applies` contains that event:

```text
current chr_
   <- xtr_.applies[]
   <- crd_.applies[]
```

Mechanical, bounded, deterministic and scope-aware. It answers exactly one question — *which canonical non-cast bodies and populations exist in this event?* — and no others. It does not rank relevance, infer visibility, invent bodies, change `applies`, or reinterpret presence semantics.

Runtime may validate ids, scope, boundedness and completeness of the join. **Runtime must not implement shot-scale visibility heuristics.**

## Both picture consumers, in the same fix

The comic branch is part of this contract, not a follow-up.

```text
xtr_/crd_ -> applies chr_
                  |
                  +--> frame_agent   film / trailer picture
                  +--> panel_agent   comic picture
```

**Film and trailer.** `frame_agent` receives every event-applicable `xtr_`/`crd_` in its represented `chr_` set and decides what the authored composition manifests.

**Comic.** `panel_` is the drawn-picture unit. For each panel's `source_events[]` / represented `chr_`, context assembly performs the same inverse join and gives applicable presence to `panel_agent`, which decides what the drawing represents.

**`page_agent` does not artistically choose, rank or rewrite presence.** A page is a layout unit. Page-level presence metadata is a deterministic union of the **final panel manifestations** — never a re-reading of prose, and never a blind union of raw `applies[]` for every event on the page.

```text
panel 1 represented presence
panel 2 represented presence
panel 3 represented presence
        |
        v
page package entity / reference union
```

## Composition authority

`applies` determines factual presence in the event. The picture agent determines how much of that presence the composition can rationally reveal.

Do not implement rules such as `close-up -> no crowd`, `wide -> crowd visible`, or `crd_ applies -> show the literal headcount`.

A close-up inside a New York crowd, party, club, restaurant, rally or wedding can still visibly carry the crowd through partial bodies, shoulders, background faces, silhouettes, reflections, passing figures, motion blur, or compressed background density. A close-up against an isolated wall may reveal none of the crowd even though the crowd remains canonically present outside the camera's view.

> **Presence determines what exists in the space. Composition determines how much of that presence the camera can rationally reveal.**

`crd_` is a collective visual mass with a scale, not an all-or-nothing render object and not an instruction to enumerate. `xtr_` remains an individually addressable non-cast body and must not be merged into a crowd, promoted to cast, redescribed, or replaced for convenience.

Avoid mandatory `visible/hidden/offscreen` classification for every presence object. Prefer natural canonical references inside composition and staging.

## Three layers stay distinct

```text
canonical presence identity      xtr_ / crd_
factual event applicability      applies[] -> chr_
visual manifestation             authored by Frame or Panel
```

Do not collapse them into one runtime `visible=true/false` field.

## Output requirement — package handoff

Frame and Panel must preserve **canonical ids for the presence they actually represent**, so that deterministic package compilation can bind media references without creative re-inference.

Frame package metadata identifies represented `xtr_`/`crd_` alongside cast, state, location and props. Each panel exposes its represented presence, and the page package mechanically unions those final panel references.

The package compiler may gather and dereference these ids. It may not decide presence.

Do not require prose duplication of extra or crowd appearance where canonical ids already identify the entity or population.

## Video propagation

The video layer inherits the **frame-authored manifestation**. It must not return to raw `applies[]` and independently restage the scene.

Across a continuous multi-frame clip, preserve `xtr_` identity and crowd density/character where camera and geometry continue to expose them; allow visibility to change only where authored frame transitions, camera motion, geometry or action make that rational.

## The authority chain

```text
Presence says what exists in the event.
Frame / Panel says what the picture shows.
Package says which canonical references the renderer needs.
Morpheus later resolves those references into actual media.
```

No layer between those steps re-infers the preceding layer's decision.

## Tests

Regression cases that must exist:

1. a source-established `xtr_` reaches Frame;
2. a source-established `crd_` reaches Frame;
3. later-inferred background `xtr_`/`crd_` reaches Frame;
4. comic Panel receives applicable presence;
5. Page does not independently author presence;
6. unrelated presence from another `chr_` does not leak into the chunk;
7. the join follows `applies` rather than a relevance search;
8. the join works regardless of which agent minted the node;
9. working-set boundedness and cache-prefix guarantees remain intact;
10. a close composition does not mechanically remove applicable crowd context — and **no deterministic test encodes a shot-scale visibility rule**;
11. represented ids remain available for deterministic package metadata;
12. Video uses represented Frame presence rather than raw applicability;
13. load-bearing documentation, frontmatter and spec remain synchronized.

## Success criteria

1. Source-established extras and crowds exist early enough for pre-chrono layers.
2. Presence maps known `xtr_`/`crd_` onto `chr_` through `applies[]` after chrono.
3. Genuinely inferred environmental/background presence may still be added post-chrono.
4. Frame receives all event-applicable presence for film and trailer.
5. Panel receives all event-applicable presence for comic.
6. Frame and Panel — not runtime — decide visual manifestation.
7. Video inherits Frame manifestation rather than re-authoring raw presence.
8. Comic page metadata is a mechanical union of final Panel manifestation.
9. Package compilation can serialize canonical presence references without interpreting story or composition.
