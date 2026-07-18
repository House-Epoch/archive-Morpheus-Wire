SCENE SCHEMA SEMANTICS

- `scenes[].title`: canonical outline identity and useful production label.
- `scenes[].summary`: concise production synopsis shown with the title; it
  must not replace ordered events or detailed scene fields.
- `coverage`: checklist proving every approved event is assigned and every scene dependency is declared.
- `logic_checks`: checks for scene order, opening/ending causality, parent locations, and exact references.
- `scenes`: producible units of action; preserve approved story/world facts rather than rewriting them.
- `scenes[].id`: stable unique `scene_*` graph identity.
- `scenes[].number`: one-based story order; no duplicate or skipped scene numbers.
- `scenes[].start`: visible opening condition that can be staged.
- `scenes[].events`: ordered exact `evt_*` IDs; collectively cover every approved event.
- `scenes[].end_fulfillment`: condition achieved or intentionally set up at scene end.
- `scenes[].cast_present`: exact cast IDs visibly or audibly required in the scene; parallel Scene/Cast calls must use the canonical full-name `cast_*` derivation and never abbreviate an identity.
- `scenes[].locations`: root `loc_*` IDs; first location parents all sublocations.
- `scenes[].sublocations`: child location IDs only; never repeat a root location.
- `scenes[].props_present`: exact lowercase `prop_*` IDs required for action or continuity.
- `scenes[].dialogue`: dialogue lines placed in this scene with exact speaker, text, evidence, and delivery.
- `dialogue[].id`: stable unique dialogue identity used by beats and trailer selection.
- `dialogue[].speaker_id`: exact canonical cast ID; the speaker must be present in the scene and must match Cast's no-alias derivation.
- `dialogue[].text`: spoken wording; preserve source wording under strict fidelity.
- `dialogue[].evidence`: contiguous source support when the line is not invented.
- `dialogue[].invented`: true only when fidelity permits invention.
- `dialogue[].delivery`: concise performable tone, not a second line of dialogue.
- `scenes[].narrative`: exact `nar_*` ID, never human-readable narrative text.
- `assumptions`: disclosed staging choices.
- `missing_dependencies`: unresolved upstream IDs or facts.

Healthy output has no orphan event, cast, location, prop, dialogue, or narrative reference.
