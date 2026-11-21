# schemas/

**The agent notes are the schema documentation now.** `agent_prompts/notes/<agent>.md`
is the source of truth for what each agent emits, and `agent_prompts/roles/<agent>.md`
is the prompt built from it. If you want to know the shape of a `cast_` node, read
`agent_prompts/notes/cast_agent.md` — not a file in this directory.

That is a deliberate move rather than an accident of the rebuild. v1 kept the shape
in three places: a JSON Schema here, a `*_graph_example.json` beside it, and the
prose of the prompt that asked for it. Three copies of one contract is three
contracts, and the one the model actually saw was the prompt. Worse, the schemas
were enforced — v1 validated agent output against them and coerced what did not
fit, which is code judging content and is what v1.5 §12 deletes. A shape that is
documented in the prompt and recorded verbatim in the store cannot drift from
itself.

The envelope every agent answers in — `nodes[]`, `edges[]`, `patches[]` —
is composed per agent by `storyatom/agents/roles.py::output_mandate`
from that agent's `AgentSpec`, so the namespaces it names are the namespaces the
roster gave it. There is no file here to keep in step with it.

## What is still in this directory

| File | Status |
|---|---|
| `species_enum.json` | **Live.** Common single-word humanoid/fantasy classifiers, read by `species_agent`. A closed vocabulary, not a validator. |
| `beats.schema.json`, `cut.schema.json`, `frames.schema.json`, `scenes.schema.json`, `story_atom.schema.json`, `frames_response_example.json`, `examples/world_slice.example.json` | **Retired v1.** They describe the world/story/enrich/scenes/beats/frames cascade that `storyatom/pipeline.py` ran, and nothing in v1.5 reads them. Left behind pending an explicit call on each; treat them as history, not as a contract. |

The deleted ones — `world.schema.json`, `story.schema.json`,
`entity_enrich.schema.json` and every `*_graph_example.json` — went with the phases
they described.

## Where the real contracts live

| Question | Answer |
|---|---|
| What does agent X emit? | `agent_prompts/notes/<agent>.md` |
| What is a valid id? | `storyatom/canon.py`, from `agent_prompts/design/Canon_and_Naming_v1.5.md` §6 |
| What does a node row look like? | `storyatom/store/schema.sql` |
| What order does a payload go in? | `storyatom/context/assembly.py`, from `Context_Assembly_v1.5.md` §1 |
| Which agent owns which namespace? | `storyatom/waves/spec.py::AGENTS` |
| The binding module interfaces | `docs/v1.5_contract.md` |
