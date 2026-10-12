---
aliases: [presence agent, presence_agent, applicability, extras, crowds, xtr, crd]
tags: [type/agent, project/story-atom, wave/3.5]
created: 2026-08-10
updated: 2026-08-15
wave: 3.5
kind: compose
namespace: none — patches logical `applies` on `xtr_` / `crd_`
model: grok-4.3
---
# presence_agent

Wave 3.5, after scoped Chrono. Maps the already-canonical non-cast body roster onto this medium's indexed events. 👥

## Role

`body_roster_agent` declared source-established `xtr_` / `crd_` identities at Wave 2.2 so Choreography could reason about them. Presence answers only:

> **Which canonical `chr_` events in this scope does this already-declared body/population factually occupy?**

It emits the logical patch:

```json
{"cid":"xtr_second_clerk","field":"applies","value":["chr_0031","chr_0032"]}
```

The runtime persists that list under `applies_by_scope[scope]`. Shared identity therefore stays shared while feature/comic/trailer event handles cannot overwrite or masquerade as one another. The deterministic inverse applicability join reads only the current scope's list.

Applicability is factual event presence. It is **not** picture visibility. Frame/Panel later decide whether and how much of applicable presence appears.

## Load-bearing inputs

`SOURCE`, scoped `chr_`, `lane_`, `cast_`, canonical `xtr_` / `crd_`, `spc_`, `loc_`, `subloc_`, and exact `dlg_`. Scope-sensitive with Chrono.

## Ownership

Presence owns **no namespace** and mints nothing. It patches only logical `applies` on canonical `xtr_` / `crd_` nodes; storage makes that mapping branch-safe.

If a required source-established body/population has no canonical identity, do not mint it and do not return unsupported finding/note fields. Omit the impossible patch and set `has_more: true`; the existing runner failure channel records the incomplete mapping.

## Must not

- ❌ mint `xtr_`, `crd_`, cast, ages, species, or events;
- ❌ patch appearance/genotype/count/location/rendering fields;
- ❌ treat applicability as forced visibility;
- ❌ combine event ids from different scopes;
- ❌ duplicate one continuous body's identity across events.

## Downstream

The deterministic inverse applicability join resolves current scoped `chr_` → matching canonical `xtr_/crd_` using `applies_by_scope[current_scope]`. Video inherits Frame-authored manifestation and never restages raw applicability.
