---
type: reference
status: draft
tags:
- story-atom
- eval
relatedTo:
- story-atom
permalink: luna-portal/repos/story-atom/eval/readme
---

# Golden-set graph eval

Scores a built story graph against a hand-written `expected.json`, so two builds of the same script compare by number.
Pure and offline: no model calls, no writes. Nodes are matched by name (`name` + `accept` against node name + aka; case,
punctuation and articles ignored), never by id.

## Run

```
node eval/run.mjs --case <name> --file <graph-dump.json> [--json eval/reports/<name>.json] [--min 0.8]
node eval/run.mjs --case <name> --project <project_id>   [--json ...] [--min 0.8]
```

`--file` takes the full graph read (`story_atom_graph` without `mode`) saved as JSON. `--project` reads through the service's
store (`SUPABASE_URL` + `SUPABASE_SECRET_KEY`, or `SA_DEV_STORE_FILE`) and refuses when none is set. With `--min` the exit code is 1
when overall is below it. `eval/reports/` is git-ignored. Tests: `node --test test/eval/score.test.mjs`.

## What it measures

| dimension (weight) | passes when |
|---|---|
| `cast` (2) | each cast and persona entry is one non-retired `characters` node of its own. Lists `missing`, `split` (2+ unfolded nodes for one entry), `over_merged` (two keys on one node; a persona kept only as an aka or a `same_as` fold) |
| `personas` (3) | the persona node is separate from its performer, linked to it by a stored `persona_of`, `physical` matches, and `revealed_at` is the time point of `revealed_quote` (when a quote is given) |
| `checkpoints` (3) | at the time point(s) containing `quote`: `visible` / `not_visible`, `place` (parent or child = 0.5), `wardrobe` / `state` / `wardrobe_not` terms, `holding` (stored `held_by`), `speaker` |
| `not_cast`, `not_places` (1 each) | no character / location with on-screen presence carries that name |
| `places`, `props` (1 each) | found as `locations` / `props`, with the same `missing` / `split` / `over_merged` lists; `parent` when given |
| `kind_hygiene` (1) | every id in a time point's `props`, `cast`, `location` is a node of that kind (no expected data needed) |
| `value_hygiene` (1) | no character or wardrobe node stores a non-value ("none", "not described", "unknown", "n/a"); no `base_not` term in a character's base identity |
| `extras` (not weighted) | every present character / location is in the expected file. Skipped when `partial` |

`overall` is the weighted mean of the dimensions that asserted something.

## expected.json

Full examples: `eval/golden/*/expected.json`. Top-level lists: `cast`, `personas`, `not_cast`, `places`, `not_places`, `props`, `checkpoints`.

- `partial: true` asserts only what is listed. `source` may be null. A place's `parent` absent = not asserted; `null` = must be top-level.
- `split` and `over_merged` apply to cast, places and props alike: two prop keys on one node, or two location nodes for one place, fail.
- A checkpoint needs `id` and `quote`; `visible`, `not_visible`, `place`, `wardrobe`, `wardrobe_not`, `state`, `holding`, `speaker` are optional.
- Keys in `wardrobe`, `wardrobe_not`, `state` and `holding` may be cast, persona or prop keys; `holding` values are prop keys.
- Terms are case-insensitive substrings of the look active at that moment: the outfit worn there (else the last one put on) plus the
  states pinned there. `wardrobe_not` terms must not appear in what is worn (matched at a word start, labels ignored).
- `visible: []` means nobody is in the picture. A persona on screen must be the persona's own node, not the performer's.
- A quote may span up to three adjacent time points; a quote found nowhere is `quote_not_found` and its assertions count as failed.

To add a case: create `eval/golden/<case>/expected.json` (plus `source.txt` for a synthetic script), build the graph, save the full
graph read, run.

## Read the report

A table (dimension, passed/total, score), the source used for who-is-visible (`agent` / `spatial` / `staging` manifest, else the
`time_point` cast list), then up to 12 failures per dimension: `what [checkpoint / key]: expected …; got …`, the node ids and the
quote. `--json` writes every failure, per-checkpoint `details` and `resolved` (which nodes each key matched, and how).