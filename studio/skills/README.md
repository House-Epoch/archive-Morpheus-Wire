# Studio skills

Nine skills: three Story Atom skills and six media skills. Each has a folder with `SKILL.md` and an entry module `index.mjs`. The media skills share `media-calls.mjs` (the one way they reach the chat tools in `studio/tools.mjs`).

## Story Atom (three)
- **pre-graph** (`pre-graph/`, entry `preGraph()` in `pre-graph/index.mjs`): builds the minimum viable graph (MVG) from source text, through Time Graph and Graph Binding Round 1 and Round 2. Route: `POST /studio-api/pregraph`. Doc: [pre-graph/SKILL.md](pre-graph/SKILL.md).
- **graph note** (`graph-note/`, entry `graphNote(loop, {...})` in `graph-note/index.mjs`): grows the graph after the MVG with a postman and six level specialists; accepts notes, sources and corrections and returns a receipt for each. Its Investigator (background repair watcher) runs inside this skill. Routes: `/studio-api/graph-note/:project/...`. Doc: [graph-note/SKILL.md](graph-note/SKILL.md).
- **add source** (`add-source/`, entry `suggestPlacement()` and `submitPlacement()` in `add-source/index.mjs`): one model call reads the timeline index and the new text and suggests the placement; the person confirms; the source is then inserted after that time point, pre-graphed and sent to the graph note inbox. Doc: [add-source/SKILL.md](add-source/SKILL.md).

How they connect: pre-graph -> graph note <- add source. The Investigator is inside graph note.

## Media (six)
Every media skill is chat-triggerable. Each one estimates first and writes nothing; a wave goes to the person as a card, and nothing is generated before they approve it. The skills call the chat tools `wave`, `states` and `review` (the walk of finished media); they do not call providers directly. Model routes follow MEDIA_LOCKED §8. Board rule: the director board is internal only; users see storyboard frames.

- **generate-cast-references** (`generate-cast-references/`, entry `generateCastReferences()`): base turnaround sheet per cast member (2048x1152, from the locked cast template and the style reference). FIRST of the media skills. Doc: [generate-cast-references/SKILL.md](generate-cast-references/SKILL.md).
- **generate-location-references** (`generate-location-references/`, entry `generateLocationReferences()`): dollhouse top-down, perspective icon and final top-down per location; sub-locations get their own perspective. Doc: [generate-location-references/SKILL.md](generate-location-references/SKILL.md).
- **generate-prop-references** (`generate-prop-references/`, entry `generatePropReferences()`): base picture per prop and the state grid (cut into equal cells). Lowest priority. Doc: [generate-prop-references/SKILL.md](generate-prop-references/SKILL.md).
- **suggest-states** (`suggest-states/`, entry `suggestStates()`): suggests the wardrobe and condition looks once the graph is complete; the person chooses; only chosen states are made. Doc: [suggest-states/SKILL.md](suggest-states/SKILL.md).
- **build-storyboard** (`build-storyboard/`, entry `buildStoryboard()`): storyboard frames for up to four consecutive time points (7.5 s each); the person approves the frames; the composed board stays internal. Doc: [build-storyboard/SKILL.md](build-storyboard/SKILL.md).
- **make-references** (`make-references/`, entry `makeReferences()`): the orchestrating pipeline. Confirms the chosen states, prices every missing reference as one wave, and asks for one approval. Doc: [make-references/SKILL.md](make-references/SKILL.md).

Production order: style reference -> cover -> cast images (or Generate all) -> storyboards -> director board (internal) -> clips -> assembly. Images run on Nano Banana 2.1 via Replicate (google_search and image_search on; cast and storyboards 2K, others 1K); GPT Image 2.5 is a fallback only. A storyboard is 4 cells, 7.5 s per time point; it is approved (`approve_storyboard`) once every frame is kept, and clips wait for kept frames and an approved storyboard by design.

How the media skills connect: suggest-states -> make-references, which runs the reference steps of cast, location and prop as one wave (the three reference skills are its single-kind forms). build-storyboard runs after the references it uses (make-references, or the cast and location skills).

Conversation-driven operation: the chat agent runs these skills from what the person says; each SKILL.md has a "Conversation-driven operation" section. Today, pre-graph is wired to chat through `build_graph`. The media entry modules are not yet registered as chat tools of their own; they make the same calls the chat already has (`wave`, `states`, `review`), so the chat can run them now.
