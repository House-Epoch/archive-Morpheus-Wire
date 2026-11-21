# Vault note generators

These build the `prompts/` half of the Obsidian vault at

    C:\Users\thriv\Documents\Project Box\0.creation engine\Creation Engine\06_planning\Story Atom v1.5\prompts\

**The vault is the plan of execution and the northstar** — the code is written against it, and
it is what the author reads to steer. So the notes under `prompts/` are not typed. They are
**generated from this repo**, which is the only way a verbatim copy of thirty role prompts can
stay true while the prompts are still moving. A note that has to be hand-maintained is a note
that silently stops matching the thing it documents, and a wrong prompt in a plan is worse than
a missing one.

Re-run them whenever a role prompt, a scope overlay, a worked example, the wave table, the
policy directives or the payload assembly changes:

```bash
python scripts/vault/build_payload_note.py
python scripts/vault/build_index.py
python scripts/vault/build_wave12_notes.py
python scripts/vault/build_notes.py
python scripts/vault/build_notes_dlgx_35.py
python scripts/vault/build_wave45_notes.py
python scripts/vault/build_w7_notes.py
python scripts/vault/build_wave89_notes.py   # package_agent, presence_agent
python scripts/vault/build_graph_note.py
python scripts/vault/link_notes_to_prompts.py
```

## What each produces

| script | writes |
|---|---|
| `build_payload_note.py` | `The Payload — What Every Agent Is Handed.md` — the shared half of every payload, verbatim: segments 1, 2.5, 7's common pieces, 8, 9.5, 10, and the prefix boundary |
| `build_index.py` | `Prompts Index.md` — all **32** roster agents with wave, model tier, fan-out, what they mint or patch, scope sensitivity, overlays, and a link to each note |
| `build_wave12_notes.py` | waves 1 and 2 — including `synopsis_agent` |
| `build_notes.py` | waves 2.5 and 3 — including `chrono_agent` |
| `build_notes_dlgx_35.py` | waves 3.2 and 3.5 (arc / viewer / mov / states; not presence) |
| `build_wave45_notes.py` | waves 4, 5 and 6 — the cut. Includes `beat_agent` and `frame_agent` |
| `build_w7_notes.py` | wave 7 and `assistant_agent` |
| `build_wave89_notes.py` | `package_agent` (8), `presence_agent` (3.5) |
| `build_graph_note.py` | `Graph.md` — namespaces, edges, agent ownership from code |

`link_notes_to_prompts.py` is run **last** and separately: it is the only script here that
writes outside the vault, adding the back-link to `agent_prompts/notes/<agent>.md` and its
vault twin. Nothing under `notes/` is ever sent to a model — only `roles/`, `scope/`,
`creative/` and `examples/` reach a payload — so it is safe beside a live run in a way the
rest of `agent_prompts/` is not.

It has now been run for all thirty-one: `linked 8 files, 54 already had it · twins identical:
yes`. The eight were the four newest notes — `chrono_agent`, `beat_agent`, `frame_agent`,
`synopsis_agent` — in both copies. Every design note now links to its prompt note and every
prompt note back to its design note, so nothing in `prompts/` is orphaned in Obsidian's graph.
Re-run it after adding an agent; it is idempotent.

## Known state

- **All thirty-one notes build.** The last four owed — `chrono_agent`, `beat_agent`,
  `frame_agent` and `synopsis_agent` — now generate, and `build_index.py`'s `OFF_LIMITS` is
  empty. The first three were excluded while their role prompts were being rewritten; the
  fourth did not exist when this folder was built.
- **`frame_agent` (wave 6) lives in `build_wave45_notes.py`**, not in a file of its own and not
  in `build_w7_notes.py`. Waves 4 → 5 → 6 are one chain — container, atom, picture — waves 6
  and 7 fan out over *the same* wave-4 container that this file already resolves, and
  `frame_agent`'s note is structurally `panel_agent`'s note two waves down. `build_w7_notes.py`
  is written end to end around `emits=PATCHES`; a node-minter there would mean branching every
  helper in it. The reasoning is in that file's module docstring.
- **`build_wave45_notes.py` seeds its own in-memory store** and runs the real
  `WaveRunner._slice` and `working_set.resolve` against it, so the wave-5 and wave-6 working
  sets in those notes are the output of the join rather than a claim about it. It deliberately
  does **not** read the archived `interknotted-ep1` store: that run predates the fix making node
  identity `(project, cid, scope)`, so its film-scope `chr_` rows are all superseded and a
  payload assembled against it today reports a gap no fresh run has.
- **A namespace list is never typed out.** `WAVE_1_PREFIXES`, `WAVE_2_PREFIXES`,
  `WAVE_3_PREFIXES`, `WAVE_3_5_PREFIXES` and `CUT_PREFIXES` are read off
  `storyatom.context.registries` — the same tuples `wave_registries` iterates — in
  `build_wave12_notes.py`, `build_wave45_notes.py`, `build_w7_notes.py` and
  `build_payload_note.py`. They used to be hand-typed, and every one of them said *four*
  wave-1 namespaces from the day `syn_` made it five, in eleven notes at once. Counts that
  have to be spelled as words (`build_payload_note.py`) are asserted against the code instead
  and stop the build when they drift.
- **`build_graph_note.py` does not run** — it has no `sys.path.insert` for the repo root and
  dies on `import storyatom`. Pre-existing; it is not in the run list above.
- **Wikilink convention**: a per-agent design note is `Story Atom v1.5/<agent>.md` and its
  prompt note is `Story Atom v1.5/prompts/<agent>.md` — the same basename, so a bare
  `[[cast_agent]]` is ambiguous in Obsidian. Every link uses `[[prompts/<agent>|<agent>]]`.
  Keep that form or the index breaks.
- **These were written per wave-group, ad hoc, and overlap.** Consolidating them into one
  generator with a shared renderer is worth doing and has not been done. Until then, run all
  seven.

## Two repo faults these surfaced

- `agent_prompts/scope/comic/scene_agent.md` **can never load.** Under `comic` the wave-4 branch
  is `page_agent`, so `scene_agent` is never dispatched and `PromptSet.overlay_path` never reads
  that file. The index reports it because it is on disk; it is dead.
- `assistant_agent` is a half-row: it has a role prompt and a design note, but no `waves/spec.py`
  entry, no worked example, and `roles.output_mandate("assistant_agent")` raises rather than
  composing one. Whether it should have a prompt note at all is undecided.
