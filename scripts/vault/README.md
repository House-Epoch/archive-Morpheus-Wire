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
```

## What each produces

| script | writes |
|---|---|
| `build_payload_note.py` | `The Payload — What Every Agent Is Handed.md` — the shared half of every payload, verbatim: segments 1, 2.5, 7's common pieces, 8, 9.5, 10, and the prefix boundary |
| `build_index.py` | `Prompts Index.md` — all 30 agents with wave, model tier, fan-out, what they mint or patch, scope sensitivity, overlays, and a link to each note |
| `build_wave12_notes.py` | waves 1 and 2 |
| `build_notes.py` | waves 2.5 and 3 |
| `build_notes_dlgx_35.py` | waves 3.2 and 3.5 |
| `build_wave45_notes.py` | waves 4 and 5 |
| `build_w7_notes.py` | wave 7 and `assistant_agent` |

## Known state

- **Three notes are owed**: `chrono_agent`, `beat_agent`, `frame_agent`. The index carries them
  with the prompt-note column reading *owed*. They were excluded because their role prompts
  were being rewritten while these ran.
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
