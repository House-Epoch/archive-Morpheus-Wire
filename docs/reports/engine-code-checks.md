# Engine code checks on LLM output (L-sa-build-T1)

Date: 2026-10-26
Scope: `pregraph/pregraph.mjs`, `pregraph/time-graph-owners.mjs`, `pregraph/skill/*.mjs` (schema, binding, places, names, merge-rules, mentions, slice-tool).
Counts: 34 rows: 32 CHECK, 1 ADVISORY, 1 ALLOWED.

Report only: nothing was removed. Removal needs EJ's approval.

Verdicts: CHECK = acts on LLM output or on what the LLM is allowed to put in the graph. ADVISORY = computes information only, sends everything unchanged. ALLOWED = the name merge before binding (Intent Card exception).

Clause wording follows the Intent Card (`filter` = leaves out or drops what the LLM returned; `override` = rewrites a value the LLM returned; `undo/split merge`; `identity guard`; `keep-earlier lock`; `text window`; `structural guard`). Line numbers were read from the current files on this branch. The card's `skill/schema.mjs` and `skill/binding.mjs` are `pregraph/skill/schema.mjs` and `pregraph/skill/binding.mjs`.

## A. Spots named in the Intent Card

| # | file:line | function | what it does to the model's answer (key line) | clause | verdict |
|---|---|---|---|---|---|
| A1 | pregraph/pregraph.mjs:373 | `stage1Forms` / `create` | `if (has(kind)) (forms[kind] ||= []).push(...)`: a kind not in the job's offered kinds is dropped; unfit fields are moved to notes by `notesForMisfits` (pregraph.mjs:336-345) | filter (offered kinds) | CHECK |
| A2 | pregraph/pregraph.mjs:385 | `stage1Forms` / cast loop | `if (kind === 'characters' && castMention(name)) { mention(name); continue; }`: a pronoun or vague person is moved out of the cast into mentions | override (reclassifies) | CHECK |
| A3 | pregraph/pregraph.mjs:387 | `stage1Forms` / cast loop | `if (kind === 'locations' && headingOnly(name)) continue;`: a scene heading word alone is dropped, never a location node | filter | CHECK |
| A4 | pregraph/pregraph.mjs:741 | `formsOf` / presence collection | `if (normName(name) && !(kind === 'characters' && castMention(name))) presenceSeen.push(...)`: pronoun names are left out of the presence list written later | filter | CHECK |
| A5 | pregraph/skill/schema.mjs:252 | `prevalidate` | Problems are only recorded (`note(...)`); returns `forms: kept` unchanged (copy of entries, schema.mjs:260, :314). Only the local graph copy gets pending nodes (:304). | none (advisory) | ADVISORY |
| A6 | pregraph/skill/schema.mjs:379 | `identityConflict` | Pure predicate: two differently named personas. Used to block links at schema.mjs:453, :504 and binding.mjs:836. | identity guard (predicate) | CHECK |
| A7 | pregraph/skill/schema.mjs:405 | `repairForms` | The main filter/override pass before any write. Sub-rows A7a-A7j below. Never deletes content but moves it to notes, and removes the field or value from the entry. | filter, override, identity guard, keep-earlier lock | CHECK |
| A7a | pregraph/skill/schema.mjs:449-451 | `repairForms` / semantic_relation | `asNote(...)`: a relation with an unsupported source kind, a missing target, or an unsupported target kind is not written; its text goes to the source node's notes | filter | CHECK |
| A7b | pregraph/skill/schema.mjs:453-458 | `repairForms` / semantic_relation | `if (e0.relation === 'same_as' && ... && identityConflict(src.name, tgt.name)) { ... continue; }`: a same_as between differently named characters is blocked | identity guard | CHECK |
| A7c | pregraph/skill/schema.mjs:466-467 | `repairForms` / semantic_relation | `e.time_points = tps;`: time points not on the source node are removed from the relation (and sent as notes, :466) | filter, override | CHECK |
| A7d | pregraph/skill/schema.mjs:502 and :504-510 | `repairForms` / `conflict` | `if (had.includes(v)) return false;` keeps an existing parent always (keep-earlier lock). Any other new parent with a differently named persona is blocked and both nodes get a notes line. | identity guard, keep-earlier lock | CHECK |
| A7e | pregraph/skill/schema.mjs:514 | `repairForms` / identity_of | `if (isChar && k === 'identity_of' && ... && conflict(v)) { delete e[k]; continue; }`: identity_of is removed | identity guard | CHECK |
| A7f | pregraph/skill/schema.mjs:516 | `repairForms` / unknown field | `if (!f) { delete e[k]; ... 'unknown field sent as notes' }`: a field the schema does not have is removed from the entry (value kept as notes) | filter | CHECK |
| A7g | pregraph/skill/schema.mjs:518-524 | `repairForms` / type coercion | Coerces text/number/text[] values and clamps numbers to the field's min and max: `n = Math.max(f.min, n); ... n = Math.min(f.max, n);` | override | CHECK |
| A7h | pregraph/skill/schema.mjs:529 | `repairForms` / enum | `if (!r.ok) { delete e[k]; ... }`: an enum value not in the list is removed from the entry (value kept as notes) | filter | CHECK |
| A7i | pregraph/skill/schema.mjs:532-534 | `repairForms` / ref, ref[] | `if (f.type === 'ref' && !one(v)) { delete e[k]; ...}` and `e[k] = v.filter(one);`: unresolved references are removed | filter | CHECK |
| A7j | pregraph/skill/schema.mjs:541-542, 549, 552, 556 | `repairForms` / time_points, born_from | `e.time_points = keep;` removes unknown time points; `continue;` at :549 drops a parent of a disallowed kind; :552 drops an unresolvable parent; :556 drops a parent that conflicts by identity | filter, identity guard | CHECK |
| A8 | pregraph/skill/schema.mjs:610 | `prepareWrite` | Runs `repairForms` (A7, filters and overrides) and then `prevalidate` (A5, advisory). Its effect on the graph is the effect of A7. Used by binding.mjs:437 and by time-graph-owners.mjs:148. | filter, override (via A7) | CHECK |
| A9 | pregraph/skill/binding.mjs:307-316 | `splitPersonas` | `return members.length >= 2 ? [{ ...gr, members }] : [];`: when a persona pair is in one group, the second persona is removed and a group left with one member is dropped | undo merge, identity guard | CHECK |
| A9b | pregraph/skill/binding.mjs:671 | `kindRow` | `groups: kind === 'characters' ? splitPersonas(groups, row.personas ?? []) : groups`: applies A9 to the round-1 characters groups | undo merge, identity guard | CHECK |
| A10 | pregraph/skill/binding.mjs:830-844 | `writeCharacterGroups` | 830: `members = gr.members.filter(... && !castMention(...))` drops pronoun members. 831-834: `gr = { ...gr, canonical: named };` replaces the model's canonical name. 836-842: `conflicting` members are removed from the group and counted (identity guard). 843-844: a group with fewer than 2 members is not written. | filter, override, identity guard, undo merge | CHECK |

## B. Other places found by search and by reading the code

| # | file:line | function | what it does to the model's answer (key line) | clause | verdict |
|---|---|---|---|---|---|
| B1 | pregraph/pregraph.mjs:383 | `stage1Forms` / name loop | `if (!key || seen.has(key)) continue;`: an empty name or a repeat of a name in the same answer is dropped (first kept) | filter | CHECK |
| B2 | pregraph/pregraph.mjs:409 | `stage1Forms` / time_point entry | `if (names.locations.length) entry.location = names.locations[0];`: only the first location the model named goes on the time point entry; other locations stay out of that entry (they still get their own node, :388-389) | filter | CHECK |
| B3 | pregraph/pregraph.mjs:750-752 | `formsOf` / merge across time points | `if (first) first.time_points = [...]; else mine.push(e);`: a later entry with the same name is merged into the first only as time points; its other fields are not kept | filter, undo merge | CHECK |
| B4 | pregraph/skill/binding.mjs:232-233 | `normGroups` | `if (typeof id === 'string' && valid.has(id) && !seen.has(id) && ...)`: members not in the chunk's valid set or already in another group are dropped; `if (members.length < 2) continue;` drops the group | filter, undo merge | CHECK |
| B5 | pregraph/skill/binding.mjs:237 | `normGroups` | `canonical: String(bestName([...])) ...`: the model's canonical is replaced by a name chosen in code ("a description never wins over a name") | override | CHECK |
| B6 | pregraph/skill/binding.mjs:248 | `normItems` | `if (... valid.has(e.node) && !out.has(e.node)) out.set(...)`: per-node answers keep only the first entry per node | filter | CHECK |
| B7 | pregraph/skill/binding.mjs:297 | `normPersonas` | `if (p.a === p.b || !valid.has(p.a) || !valid.has(p.b)) continue;`: persona pairs with an invalid or repeated id are dropped | filter | CHECK |
| B8 | pregraph/skill/binding.mjs:660 | `kindRow` | `const listed = g.byKind(kind).filter(n => !fam.drop.has(n.id) && !(kind === 'characters' && castMention(n.name)) && ...)`: nodes are left out of what the model sees (drop set, pronoun names, heading-only locations) | filter | CHECK |
| B9 | pregraph/skill/binding.mjs:696-707 | `codeMerges` / mergecheck | `splits = (...).filter(s => ... valid.has(s.node));` then `const members = m.members.filter(id => !out.has(id));`: the model's split decisions are applied; a merge left with fewer than 2 members is dropped (:702) | undo merge | CHECK |
| B10 | pregraph/skill/binding.mjs:681-686, 707 | `codeMerges` / name families | `shortFormFamilies` / `nameFamilies` / `surnameMerges` / `placeMerges` join same-name families before binding; non-canonical members go to `drop` (:707). The model is not asked. | none (name merge pre-binding) | ALLOWED |
| B11 | pregraph/skill/binding.mjs:413 | `change` (key guard) | `const FORBIDDEN = /retire|delete|remove|rename|split/i;` and `throw new Error('binding never sends ' + key)` on form keys (:426) | structural guard | CHECK |
| B12 | pregraph/time-graph-owners.mjs:136 | `writePresence` | `if (!nodes) { unresolved++; continue; }`: a presence name with no node of that kind is not written | filter | CHECK |
| B13 | pregraph/skill/binding.mjs:330-336 and :918 `windowAt` | `trimWords` / `windowAt` | Cuts the source text around a name into a word window (`words.slice(start, start + limit)`) for evidence sent to the model. Input side, not an output check, but this is a text window the card names. | text window | CHECK |

## C. Not counted

- `schema.mjs:290`: a comment says Story Atom no longer exports its pre-checks, so `prevalidate` does nothing for entries. No code.
- `binding.mjs:694`: when the mergecheck call fails, the merges stand (no change). Recorded in B10 and B9.
- `binding.mjs:596-598` (`resolveOnce`) and `binding.mjs:620-652` (chunk reconcile) pass the model's groups through `normGroups` (B4, B5). They add no separate rule.

## D. Notes

- Card paths: `skill/schema.mjs` and `skill/binding.mjs` are at `pregraph/skill/`. The card's `binding.mjs:306` is `splitPersonas` at line 307 (A9).
- The card's `pregraph.mjs` line numbers 373, 385, 387, 741 match the current file.
- `Rule-No-Code-Checks.md` is in the vault, not in this worktree, so it was not opened. Clause names are the Intent Card's wording.
