---
permalink: luna-portal/repos/story-atom/docs/reports/engine-code-checks
title: engine-code-checks
type: note
---

# Engine code checks on LLM output (L-sa-build-T1)

Date: 2026-10-26
Scope: `pregraph/pregraph.mjs`, `pregraph/time-graph-owners.mjs`, `pregraph/skill/*.mjs` (schema, binding, places, names, merge-rules, mentions, slice-tool).
Counts: 34 rows: 32 CHECK, 1 ADVISORY, 1 ALLOWED.

Report only: nothing was removed. Removal needs EJ's approval.

Verdicts: CHECK = acts on LLM output or on what the LLM is allowed to put in the graph. ADVISORY = computes information only, sends everything unchanged. ALLOWED = the name merge before binding (Intent Card exception).

Clause wording follows the Intent Card (`filter` = leaves out or drops what the LLM returned; `override` = rewrites a value the LLM returned; `undo/split merge`; `identity guard`; `keep-earlier lock`; `text window`; `structural guard`). Line numbers were rechecked on 2026-10-27 after merging main a67c2ac (PLAN-010) into this branch. The card's `skill/schema.mjs` and `skill/binding.mjs` are `pregraph/skill/schema.mjs` and `pregraph/skill/binding.mjs`.

## A. Spots named in the Intent Card

| # | file:line | function | what it does to the model's answer (key line) | clause | verdict |
|---|---|---|---|---|---|
| A1 | pregraph/pregraph.mjs:380 | `stage1Forms` / `create` | `if (has(kind)) (forms[kind] ||= []).push(...)`: a kind not in the job's offered kinds is dropped; unfit fields are moved to notes by `notesForMisfits` (pregraph.mjs:343-352) | filter (offered kinds) | CHECK |
| A2 | pregraph/pregraph.mjs:392 | `stage1Forms` / cast loop | `if (kind === 'characters' && castMention(name)) { mention(name); continue; }`: a pronoun or vague person is moved out of the cast into mentions | override (reclassifies) | CHECK |
| A3 | pregraph/pregraph.mjs:394 | `stage1Forms` / cast loop | `if (kind === 'locations' && headingOnly(name)) continue;`: a scene heading word alone is dropped, never a location node | filter | CHECK |
| A4 | pregraph/pregraph.mjs:748 | `formsOf` / presence collection | `if (normName(name) && !(kind === 'characters' && castMention(name))) presenceSeen.push(...)`: pronoun names are left out of the presence list written later | filter | CHECK |
| A5 | pregraph/skill/schema.mjs:252 | `prevalidate` | Problems are only recorded (`note(...)`); returns `forms: kept` unchanged (copy of entries, schema.mjs:260, :314). Only the local graph copy gets pending nodes (:304). | none (advisory) | ADVISORY |
| A6 | pregraph/skill/schema.mjs:379 | `identityConflict` | Pure predicate: two differently named personas. Used to block links at schema.mjs:453, :504 and binding.mjs:1142. | identity guard (predicate) | CHECK |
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
| A9b | pregraph/skill/binding.mjs:977 | `kindRow` | `groups: kind === 'characters' ? splitPersonas(groups, row.personas ?? []) : groups`: applies A9 to the round-1 characters groups | undo merge, identity guard | CHECK |
| A10 | pregraph/skill/binding.mjs:1136-1150 | `writeCharacterGroups` | 1136: `members = gr.members.filter(... && !castMention(...))` drops pronoun members. 1137-1140: `gr = { ...gr, canonical: named };` replaces the model's canonical name. 1142-1148: `conflicting` members are removed from the group and counted (identity guard). 1149: a group with fewer than 2 members is not written. | filter, override, identity guard, undo merge | CHECK |

## B. Other places found by search and by reading the code

| # | file:line | function | what it does to the model's answer (key line) | clause | verdict |
|---|---|---|---|---|---|
| B1 | pregraph/pregraph.mjs:390 | `stage1Forms` / name loop | `if (!key || seen.has(key)) continue;`: an empty name or a repeat of a name in the same answer is dropped (first kept) | filter | CHECK |
| B2 | pregraph/pregraph.mjs:416 | `stage1Forms` / time_point entry | `if (names.locations.length) entry.location = names.locations[0];`: only the first location the model named goes on the time point entry; other locations stay out of that entry (they still get their own node, :395-396) | filter | CHECK |
| B3 | pregraph/pregraph.mjs:757-759 | `formsOf` / merge across time points | `if (first) first.time_points = [...]; else mine.push(e);`: a later entry with the same name is merged into the first only as time points; its other fields are not kept | filter, undo merge | CHECK |
| B4 | pregraph/skill/binding.mjs:232-233 | `normGroups` | `if (typeof id === 'string' && valid.has(id) && !seen.has(id) && ...)`: members not in the chunk's valid set or already in another group are dropped; `if (members.length < 2) continue;` drops the group | filter, undo merge | CHECK |
| B5 | pregraph/skill/binding.mjs:237 | `normGroups` | `canonical: String(bestName([...])) ...`: the model's canonical is replaced by a name chosen in code ("a description never wins over a name") | override | CHECK |
| B6 | pregraph/skill/binding.mjs:248 | `normItems` | `if (... valid.has(e.node) && !out.has(e.node)) out.set(...)`: per-node answers keep only the first entry per node | filter | CHECK |
| B7 | pregraph/skill/binding.mjs:297 | `normPersonas` | `if (p.a === p.b || !valid.has(p.a) || !valid.has(p.b)) continue;`: persona pairs with an invalid or repeated id are dropped | filter | CHECK |
| B8 | pregraph/skill/binding.mjs:957 | `kindRow` | `const listed = g.byKind(kind).filter(n => !fam.drop.has(n.id) && !(kind === 'characters' && castMention(n.name)) && ...)`: nodes are left out of what the model sees (drop set, pronoun names, heading-only locations) | filter | CHECK |
| B9 | pregraph/skill/binding.mjs:1000-1012 | `codeMerges` / mergecheck | `splits = (...).filter(s => ... valid.has(s.node));` then `const members = m.members.filter(id => !out.has(id));`: the model's split decisions are applied; a merge left with fewer than 2 members is dropped (:1008) | undo merge | CHECK |
| B10 | pregraph/skill/binding.mjs:986-1012 | `codeMerges` / name families | `shortFormFamilies` / `nameFamilies` / `surnameMerges` / `placeMerges` join same-name families before binding; non-canonical members go to `drop` (:1012). The model is not asked. | none (name merge pre-binding) | ALLOWED |
| B11 | pregraph/skill/binding.mjs:413 | `change` (key guard) | `const FORBIDDEN = /retire|delete|remove|rename|split/i;` and `throw new Error('binding never sends ' + key)` on form keys (:426) | structural guard | CHECK |
| B12 | pregraph/time-graph-owners.mjs:136 | `writePresence` | `if (!nodes) { unresolved++; continue; }`: a presence name with no node of that kind is not written | filter | CHECK |
| B13 | pregraph/skill/binding.mjs:330-336 and :1224 `windowAt` | `trimWords` / `windowAt` | Cuts the source text around a name into a word window (`words.slice(start, start + limit)`) for evidence sent to the model. Input side, not an output check, but this is a text window the card names. | text window | CHECK |

## C. Not counted

- `schema.mjs:290`: a comment says Story Atom no longer exports its pre-checks, so `prevalidate` does nothing for entries. No code.
- `binding.mjs:1000`: when the mergecheck call fails, the merges stand (no change). Recorded in B10 and B9.
- `binding.mjs:589-600` (`resolveOnce`) and `binding.mjs:695-745` (chunk reconcile) pass the model's groups through `normGroups` (B4, B5). They add no separate rule.

## D. Notes

- Card paths: `skill/schema.mjs` and `skill/binding.mjs` are at `pregraph/skill/`. The card's `binding.mjs:306` is `splitPersonas` at line 307 (A9).
- The card's `pregraph.mjs` line numbers 373, 385, 387, 741 match the current file.
- `Rule-No-Code-Checks.md` is in the vault, not in this worktree, so it was not opened. Clause names are the Intent Card's wording.

## E. Recommendation per CHECK row (EJ direction, 2026-10-27)

EJ's direction: keep hard checks that protect a valid graph structure or a safe write; never silently rewrite or drop story meaning. Every CHECK row from A and B (32 rows) goes in one group:

- **Group 1, KEEP (structural / write safety):** the check stops a write the schema cannot hold (unknown field, wrong kind, dangling id, bad type). Keep it, as long as the model's words stay readable (in notes or in the run record).
- **Group 2, PRESERVE OR SURFACE (semantic filter or override):** the check changes or drops what the story means (identity, merges, parents, cast, places). Recommended: write what the model said, or keep it as visible text or a flag, instead of rewriting or dropping it.

Review only. Nothing here is changed; each change waits for EJ's approval of that row.

Totals: Group 1 = 13 rows (A7a, A7c, A7f, A7g, A7h, A7i, A8, B1, B2, B4, B7, B11, B12). Group 2 = 19 rows (A1, A2, A3, A4, A6, A7, A7b, A7d, A7e, A7j, A9, A9b, A10, B3, B5, B6, B8, B9, B13). Rows A7, A7j and B4 hold parts of both groups; each is counted once, under its main recommendation, and the table says which part goes where.

| # | Group | Recommendation | Reason |
|---|---|---|---|
| A1 pregraph.mjs:380 | 2 | Keep a kind the job does not offer as text in notes (as `notesForMisfits` already does for fields), never drop it. | Today the whole entry is lost; the job shape is structural, but the content is story meaning. |
| A2 pregraph.mjs:392 | 2 | Surface: write the pronoun or vague person as the model gave it, or keep the move to mentions but record it on the node ("written as mention: name"). | Reclassifying cast changes meaning silently; the mention path keeps the text, so this is the mildest row. |
| A3 pregraph.mjs:394 | 2 | Keep the heading word as text (time point notes) instead of dropping it. | Dropped silently; a heading can name a real place. |
| A4 pregraph.mjs:748 | 2 | Keep pronoun names in the presence list (or as notes) so presence is not lost. | Leaves out who is present in a moment. |
| A6 schema.mjs:379 | 2 | Stop using the identity predicate to block links; write the link the model gave and raise a review flag ("differently named personas linked"). | Identity is meaning (Rule-No-Code-Checks 0 and 3); the predicate feeds A7b, A7d, A7e, A7j, A10. |
| A7 schema.mjs:405 | 2 (mixed) | Split repairForms: keep its schema-shape parts (A7a, A7c, A7f to A7i), remove or convert its identity and lock parts (A7b, A7d, A7e, A7j identity). | Mixed function; the decision is per sub-row. |
| A7a schema.mjs:449-451 | 1 | Keep. | A relation the schema has no rule for cannot be stored; the text already goes to notes. |
| A7b schema.mjs:453-458 | 2 | Write the same_as the model gave; raise a review flag instead of blocking. | Blocks a merge the model decided (rule 3). |
| A7c schema.mjs:466-467 | 1 | Keep. | Schema rule: a relation's time points must be its source node's; the cut ones already go to notes. |
| A7d schema.mjs:502, 504-510 | 2 | Remove the keep-earlier parent lock; write the new parent as the model gave it. Persona-parent block as A6 (flag, not block). | The rule names this lock explicitly (rule 5; EXP-021 showed it stopped pass 2 from correcting 29-41 claims). Highest priority. |
| A7e schema.mjs:514 | 2 | Write identity_of as given; flag for review. | Identity override. |
| A7f schema.mjs:516 | 1 | Keep. | An unknown field cannot be stored; the value is already kept in notes. |
| A7g schema.mjs:518-524 | 1 | Keep type coercion; when a number is clamped, add the original value to notes. | Range and type are schema limits; the clamp should not hide the model's number. |
| A7h schema.mjs:529 | 1 | Keep. | Enum is a schema limit; the value is already kept in notes. |
| A7i schema.mjs:532-534 | 1 | Keep. | A dangling id cannot be written; the name is already kept in notes. |
| A7j schema.mjs:541-556 | 2 (mixed) | Keep the unknown-time-point, wrong-kind and unresolvable-parent cuts (write safety; add the cut values to notes where missing); remove the identity-conflict parent drop (:556) as in A6. | Mixed: three structural cuts, one identity rule. |
| A8 schema.mjs:610 | 1 | No change of its own; it inherits the A7 decisions. | Wrapper that runs A7, then the advisory prevalidate. |
| A9 binding.mjs:307-316 | 2 | Remove: do not split a group the model merged; keep the persona pair as a flag or notes. | Undoes a model merge (rule 3; rule 5 "no splitting of merges"). |
| A9b binding.mjs:977 | 2 | Remove with A9. | Applies A9 to the round 1 characters. |
| A10 binding.mjs:1136-1150 | 2 | Write the group as the model gave it: keep pronoun members, keep the model's canonical, flag identity conflicts instead of removing members. Keep only "a group of one is nothing to merge" (:1149, structural). | Three overrides of a model merge; one harmless structural skip. |
| B1 pregraph.mjs:390 | 1 | Keep the empty-name and exact-repeat skip; if a repeat carries different fields, add them to the first entry's notes. | An empty name has no id; an exact repeat adds nothing. |
| B2 pregraph.mjs:416 | 1 | Keep (the time point location field holds one place); put the other named locations in the time point notes. | Field cardinality is structural; the other places still get their nodes. |
| B3 pregraph.mjs:757-759 | 2 | Merge the later entry's other fields into the first (or its notes), not only its time points. | Story detail from later moments is lost silently. |
| B4 binding.mjs:232-233 | 1 (mixed) | Keep the drop of ids that do not exist (write safety); a member the model put in two groups should be surfaced as a flag, not silently kept in the first. | Mixed: an invalid id vs. a model decision about overlap. |
| B5 binding.mjs:237 | 2 | Use the model's canonical name; record the code's bestName only as a suggestion in notes. | Overrides the model's choice of name. |
| B6 binding.mjs:248 | 2 | When the model answers a node twice, keep both (later wins, earlier in notes) instead of the first only. | Drops part of the answer silently. |
| B7 binding.mjs:297 | 1 | Keep. | A pair with a missing id or the same id twice cannot be written. |
| B8 binding.mjs:957 | 2 | Show the model every node, including the drop set's members, pronoun names and heading-only places (marked as such), so it can bind them. | Code decides what the model may see and so bind; pronoun nodes never get resolved. |
| B9 binding.mjs:1000-1012 | 2 (review) | Probably keep: it carries out the model's own mergecheck split decision. Only "a merge left with fewer than 2 members is dropped" is code, and that is the structural group-of-one rule. Listed for EJ to confirm. | The model decided the split; code carries it out. |
| B11 binding.mjs:413, 426 | 1 | Keep. | Binding must never send retire, delete, rename or split forms: write safety on what Binding may do, not on story meaning. |
| B12 time-graph-owners.mjs:136 | 1 | Keep; list the unresolved names in the run record so they are visible. | No node to attach presence to; today only a counter. |
| B13 binding.mjs:330-336, :1224 | 2 (review) | Input-side text windows for evidence. The rule names "no text windows"; EJ decides whether the evidence windows stay as a prompt budget or widen to the full moment. | Not an output check, but it limits what the model reads. |

**Suggested order if EJ approves changes:** A7d (parent lock) first; then the identity family A6, A7b, A7e, A7j:556, A9, A9b, A10 as one change (write plus flag); then the silent drops A1, A3, A4, B3, B6; then B5 and B8; then the small notes additions on group 1 rows (A7g, B1, B2, B12). Each change ships with tests that assert the model's answer lands as given.

## F. PLAN-010 guards: EJ-approved, not rows to change (2026-10-27)

Main a67c2ac ("FEAT binding inverted/microwaves", PLAN-010) added these. EJ placed and approved them himself, so they are not Rule-No-Code-Checks violations and are not recommended for change:

- **Planetary Guard** (`isWorldLocation`, binding.mjs:754; used at :791, :834, :840-842, :932): a planetary or cosmic node (Earth, planet, space, dimension, void) never becomes the container parent of a terrestrial building, city or district.
- **Collision buckets** (`buildCollisionBuckets`, binding.mjs:621; used at :702; `PREGRAPH_COLLISION_BUCKETS`, max `PREGRAPH_COLLISION_BUCKET_MAX` 18): the `inverted_collision_binding` step splits characters and locations into bounded buckets of lexical and scene collisions for parallel calls.
- **Code name-merges off by default** (`noCodeMerges`, pregraph.mjs:34; binding.mjs:954): the name merge pre-binding (row B10, ALLOWED) now runs only with `PREGRAPH_CODE_MERGES=1`. While it is off, the B8 drop set and the B9 mergecheck rows do not run by default.

Effect on section E: B10 and B9 apply only when `PREGRAPH_CODE_MERGES=1`. The other rows are unchanged; their lines above are the post-merge lines.