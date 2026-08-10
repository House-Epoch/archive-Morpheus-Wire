---
aliases: [presence agent, presence_agent, extras, crowds, xtr, crd, background bodies]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3.5]
created: 2026-08-10
updated: 2026-08-10
wave: 3.5
kind: compose
namespace: xtr_, crd_
model: grok-4.3
---
# presence_agent

> **The prompt itself:** [[prompts/presence_agent|what this lens is actually sent]] — the role prompt verbatim, its worked example, and which registries reach it. This note says why; that one says what.

Wave 3.5. Grouped, parallel with states, arc, viewer and movement. **Discovers** every non-cast body and mass, mapped onto `chr_`. 👥

> [!abstract] Why after chrono
> "How many people are in this room?" is a question about **story events**, not about a raw cast list. Cast at wave 2 names principals. Chrono at wave 3 lists what happens where. This lens walks those events and fills the empty space so frames do not draw vacant pavilions and empty quays.

## Role

Answers **who is present that is not featured cast** (people *and* animals). One question per event (or continuous place-run):

1. How many bodies are here who are not on the cast roster?
2. Does any of them **interact** as an individual? → `xtr_` with **unique** free prose, `branch`, **`genotype` ← `spc_`**, `how_many: 1`, `applies` → those `chr_`.
3. Is the rest (or the whole) a **general group**? → `crd_` with free-prose `appearance`, **`how_many`**, `branch`, **`genotype`**, `applies` → those `chr_`.

> [!important] Cast does not own extras or crowds
> [[cast_agent]] mints only `cast_` and `age_` (with `branch` person|animal). Presence owns `xtr_` and `crd_` so background is forced against the index — including animal packs and interacting animals that are not principals.

> [!abstract] Species inheritance
> Every extra and crowd **points at a declared `spc_`**. Appearance is written inside `baseline_form` / `variation`, not as a second species sheet. Same for animal extras and animal crowds.

## Fields (summary)

| | `xtr_` | `crd_` |
|---|---|---|
| test | interacts as one body | general group / mass |
| `branch` | `person` · `animal` | `person` · `animal` · `mixed` |
| `genotype` | `spc_` (+ variation) **required** | primary `spc_` **required** |
| `appearance` | unique free prose in species range | collective free prose in range |
| `how_many` | `1` | free prose headcount (**required**) |
| `applies` | `chr_[]` | `chr_[]` |
| `from_crowd` | optional parent mass | — |
| `place` | expression + first_seen | expression + first_seen |

## Load-bearing inputs

`SOURCE`, `chr_`, `lane_`, `cast_`, `spc_`, `loc_`, `subloc_`, `dlg_`. Scope-sensitive with chrono.

## Must not

- ❌ mint cast, ages, or species
- ❌ empty `applies`, `genotype`, `branch`, or crowd without `how_many`
- ❌ fold an interacting body into crowd prose
- ❌ re-declare someone already on the cast roster (including animal cast)
- ❌ invent anatomy outside the declared species range
