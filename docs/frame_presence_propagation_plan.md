# Frame Presence Propagation Plan

## Finding: `xtr_` / `crd_` are dropped before frame composition

`presence_agent` correctly mints `xtr_` and `crd_` nodes and attaches them to story events through `applies: [chr_...]`. The data exists upstream. The failure occurs at wave 6 context assembly: `frame_agent`'s operative load-bearing namespace list does not include `xtr_` or `crd_`, and the segment-9 working-set resolver is intentionally bounded by `AgentSpec.load_bearing`. As a result, applicable extras and crowds are mechanically filtered out before `frame_agent` can reason about the image.

This is an architectural drop, not merely a prompt omission.

## Required end-to-end contract

Presence must flow:

```text
presence_agent
  -> xtr_ / crd_
  -> applies chr_
  -> wave-6 chunk / evt_ / chr_
  -> frame_agent composition
  -> frame-authored presence manifestation
  -> video clip planning and extension continuity
```

The implementation must close the entire chain. Do not fix wave 6 and then allow the video layer to discard presence again.

## Wave-6 working-set fix

Add `xtr_` and `crd_` to `frame_agent`'s load-bearing contract in the design docs, generated agent metadata, `AgentSpec`, and tests.

However, adding the prefixes alone is insufficient. Presence is related to the chunk through event applicability rather than simple ownership. Resolve applicable presence by the canonical graph relation:

```text
evt_ / beat_
  -> chr_
  <- xtr_.applies[] / crd_.applies[]
```

For every `chr_` represented by the current frame chunk, include every `xtr_` and `crd_` whose `applies` contains that `chr_`.

This join must be mechanical, bounded, deterministic, and scope-aware. It must not rank relevance, infer visibility, invent bodies, change `applies`, or reinterpret presence semantics.

## Frame-agent authority

`applies` answers **what bodies/masses are canonically present in the event**. `frame_agent` answers **how that presence is rationally manifested by the composition**.

Do not introduce simplistic visibility rules such as:

- close-up -> crowd hidden
- wide -> crowd shown
- `crd_` applies -> every member must be visible

The agent must reason from actual composition: camera view/slice, shot scale, camera and subject placement, location geometry, foreground/background depth, occlusion, lens/compression behavior where relevant, event circumstances, and whether the camera faces populated space or an isolating surface.

A close-up inside a New York crowd, party, club, restaurant, rally, or wedding can still manifest crowd presence through partial bodies, shoulders, background faces, silhouettes, reflections, movement blur, passing figures, or compressed background density. A close-up against an isolated wall may rationally reveal none of the crowd even though the crowd remains present outside the frame.

> Presence determines what exists in the space. Composition determines how much of that presence the camera can rationally reveal.

## Crowd semantics

A `crd_` is a collective visual mass, not an all-or-nothing object and not an instruction to enumerate every body. A crowd of roughly eighty may manifest in a close frame as fragments of only several bodies while still unmistakably reading as a dense party. Preserve density, behavior, and visual character without requiring literal full-count visibility.

## Extra semantics

An applicable `xtr_` remains an individually addressable supporting body. `frame_agent` may place the extra visibly, partially occluded, or off-camera according to composition and event, but it must not merge the extra into a crowd, promote it to `cast_`, alter appearance/genotype, erase its existence from the event, or invent a replacement.

## Avoid bureaucratic visibility state unless downstream needs it

Do not require every frame to classify every applicable `xtr_`/`crd_` into exhaustive `visible/hidden/offscreen` fields merely to prove consideration. Prefer natural canonical references inside composition/staging. Add structured visibility metadata only where downstream identity continuity genuinely requires it.

## Video propagation

The video layer must inherit the presence manifestation authored by the frames. It must not return to raw `xtr_`/`crd_` applicability and independently restage the scene from scratch.

For a multi-frame clip, preserve extras/crowds that remain rationally present across the owned frames, animate the frame-authored manifestation, preserve `xtr_` identity, preserve crowd density/character where exposed, allow visibility changes only when frame transitions/camera/geometry/action justify them, and preserve visible presence through primary-to-extension handoffs.

## AI vs runtime authority

The runtime may determine which `xtr_` / `crd_` nodes apply to the chunk's `chr_` set, verify ids, verify working-set completeness, and preserve valid serialization.

The runtime must not determine crowd visibility from shot scale, literal visible headcount, foreground/background staging, occlusion, composition priority, or artistic density representation. Those are frame-agent decisions.

## Required prompt change

The `frame_agent` role should explicitly state:

> `cast_`, `xtr_`, and `crd_` answer three different presence questions. Featured cast are principals. Extras are individually addressable non-cast bodies. Crowds are collective visual masses. Applicable `xtr_` and `crd_` nodes are supplied through their `applies` relation to the events in your chunk.
>
> Treat applicability as factual presence, not forced visibility. Compose that presence rationally against camera view, geometry, shot scale, staging, depth, and occlusion. A close-up does not imply isolation: a close subject in a packed room may still carry crowd fragments and density behind or around them. Conversely, do not force a crowd into a composition that faces an isolated wall or otherwise excludes it. Do not invent isolation where the event remains populated and do not invent population where the event is isolated.
>
> Do not redefine, merge, reclassify, or invent `xtr_` / `crd_`. You decide only how canonical presence is rendered by this picture.

## Tests

Add tests proving:

1. A frame-agent wave-6 working set includes applicable `xtr_` and `crd_` nodes.
2. Presence not applying to the chunk's `chr_` set is excluded.
3. The join follows `applies` without pulling unrelated presence from other events/scenes.
4. `frame_agent` load-bearing documentation/frontmatter/spec remain synchronized.
5. Working-set boundedness/cache-prefix guarantees remain intact.
6. Presence references survive packaging into video-planning context where relevant frames manifest them.
7. No deterministic test encodes simplistic shot-scale visibility rules.

## Success criteria

- `xtr_` and `crd_` no longer disappear between `presence_agent` and `frame_agent`.
- The fix uses canonical `applies -> chr_` relations rather than relevance search.
- `frame_agent` can rationally compose applicable presence at any shot scale.
- Close-ups can preserve crowd context when geometry/staging support it.
- Crowds are rendered as masses, not mandatory literal headcounts.
- Extras retain identity without promotion or merging.
- Video planning inherits frame-authored presence rather than reinventing it.
- Runtime validation remains structural; AI remains responsible for composition.
