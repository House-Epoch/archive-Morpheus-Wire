---
aliases: [presence agent, presence_agent, applicability, extras, crowds, xtr, crd]
tags: [type/agent, project/story-atom, wave/3.5]
created: 2026-08-10
updated: 2026-08-15
wave: 3.5
kind: compose
namespace: none — patches `applies` on `xtr_` / `crd_`
model: grok-4.3
---
# presence_agent

Wave 3.5, after Chrono. Maps the already-canonical non-cast body roster onto indexed events. 👥

## Role

`body_roster_agent` declared source-established `xtr_` / `crd_` identities before Chrono so Choreography could reason about them. Presence now answers only:

> **Which canonical `chr_` events does this already-declared body/population factually occupy?**

It emits patches of the form:

```json
{"cid":"xtr_second_clerk","field":"applies","value":["chr_0031","chr_0032"]}
```

`applies[]` is factual event presence. It is **not** picture visibility. Frame/Panel later decide whether and how much of applicable presence appears.

## Load-bearing inputs

`SOURCE`, `chr_`, `lane_`, `cast_`, canonical `xtr_` / `crd_`, `spc_`, `loc_`, `subloc_`, and exact `dlg_`. Scope-sensitive with Chrono.

## Ownership

Presence owns **no namespace** and mints nothing. It patches only `applies` on canonical `xtr_` / `crd_` nodes.

If an event clearly needs environmental/background presence for which no canonical body/population exists, report the upstream body-roster gap. Do not silently mint a second identity after Chrono.

## Must not

- ❌ mint `xtr_`, `crd_`, cast, ages, species, or events;
- ❌ patch appearance/genotype/count/location/rendering fields;
- ❌ treat applicability as forced visibility;
- ❌ invent a generic crowd to make a picture fuller;
- ❌ duplicate one continuous body's identity across events.

## Downstream

The existing deterministic inverse applicability join resolves current `chr_` → matching `xtr_/crd_.applies[]` for Frame and Panel. Video inherits Frame-authored manifestation and never restages raw applicability.
