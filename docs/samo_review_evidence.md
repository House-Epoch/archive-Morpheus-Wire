# SAMO supplemental evidence

This review record does not amend the master contract. Nik authorized reviewing Fieldy and the Story House FigJam during the rebuild on 2026-10-19.

## Dependency diagram recovered

Source: https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=231-3006
Read by the orchestrator through get_figjam on 2026-10-19. Arrow direction is child to parent.

| Diagram kind (verbatim) | Pictured parents (verbatim) |
| --- | --- |
| Time | TIME POINTS (chr_NNNN) — DAG ROOTS |
| Space | TIME POINTS (chr_NNNN) — DAG ROOTS |
| Genre | TIME POINTS (chr_NNNN) — DAG ROOTS |
| Theme | TIME POINTS (chr_NNNN) — DAG ROOTS |
| Setting | Space, Time |
| Era | Time |
| Principles | Genre, Theme |
| Tone | Genre, Theme |
| Story Time | Time |
| World | Setting, Era, Principles |
| Culture | World |
| Existence | World, Principles |
| Advancements | Era, World |
| Events | Story Time, World |
| Characters | Culture, Events |
| Locations | Setting, World |
| Props | Advancements, Culture |
| Factions | Culture, World |
| Narratives | Story Time, Events |
| Information | Events |
| Goals | Characters |
| Conflicts | Characters, Factions |
| Arcs | Characters, Narratives |
| Plot | Narratives, Events |
| Perspective | Characters, Narratives |
| Narrator | Characters, Narratives |
| Relationships | Characters, Factions |
| Motifs | Theme, Narratives |
| Character Interior | Characters, Information |
| Color | Genre, Tone |
| Media Style | Genre |
| Sound | Tone, Locations |
| Ambience | Locations, Tone |
| Wardrobe | Characters, Culture, Factions |
| Camera | Perspective |
| Movement | Characters, Locations |
| Dialogue | Characters, Relationships |
| Narrative Voice | Narrator, Tone |
| Progression | Plot, Arcs, Conflicts, Relationships, Perspective |

Confirmed sticky 231:3475: “CONFIRMED: this DAG is the first dependency definition. Source of truth for schema + contract. Fix Story Atom slide 3: Progression → L6.”

Current master overrides: Action supersedes Movement; full-word time_point identifiers replace chr_NNNN; Time of Day is the fortieth kind; Genre/Theme alone may lack temporal links.

### Unresolved contradictions

- Culture→World, Existence→World, Advancements→World, Events→World are L3→L3. Both diagram rule231:3467 and02-level-dag.md prohibit same-level parents. Neither direction is silently discarded.
- Time of Day has no diagram row. Board143:1475 calls it “related to SETTING”;172:2385 says “linked to setting”. Whether that is a dependency or ordinary semantic relation is unspecified.
- The diagram/form says eligible “parents allowed by LEVEL DAG”, but does not say all pictured parent kinds are mandatory. Required-parent completeness needs an exact rule.

## Fieldy evidence

Ground truth is the transcript, with numbered speaker labels. User-side speaker attribution is inferred from turn content, not verified speaker identity. No unrelated transcript material is copied here.

### Host agent owns reasoning

Source: https://www.fieldy.ai/app/memory/b8e7a01d-ce7e-5702-a058-db988bee6952

- 2026-10-18T16:57:12.154Z: host agent should return on its own and repeat the loop until satisfied.
- 2026-10-18T16:59:23.314Z: preferably use the host's sub-agent tool, manage and steer until satisfied; otherwise give the host agent looping logic.
- 2026-10-18T17:04:16.182Z: MCP is the operational layer for other agents to call.

This supports the existing host-driven form loop, not a newly invented server-side model. Automatic host continuation after a run-id-only return remains to be specified and proven.

### Previously approved planning work

Source: https://www.fieldy.ai/app/memory/ed090517-5ef0-5eff-a49a-a8f1c43d2e38

Orchestrator directly read the relevant source turns:
- 2026-10-19T04:23:24.267Z: after reading reopened DAG/wardrobe work: “All these are things you know what to do, so why don't you just do them?”
- 2026-10-19T04:23:43.527Z: “I don't think any of this needs my decision, does it?”
- 2026-10-19T04:27:46.475Z: explicit approval of the L5 items and direction to put them in the workflow/spec.
- 2026-10-19T05:39:52.759Z: “Lock the plan” and update master specs.
- 2026-10-19T05:42:02.159Z: copy board instructions into master specs word for word.

This evidence should prevent needless reapproval of already-decided behavior. It does not supply missing numeric state weights or a verbatim new cover skill prompt.

### State hints

Source: https://www.fieldy.ai/app/memory/936693c3-0fe8-5d0a-ba92-1acc730d4c8b

Retrieved by the audit agent:
- 2026-10-19T00:53:54.381Z: states should be touched last.
- 2026-10-19T00:55:43.881Z: Confirm States belongs inside reference generation.
- 2026-10-19T00:55:50.041Z: add hints and flag confidence over50%.

No numeric scoring weights, normalization or definition of a temporal gap was recovered. Search absence is not proof that no recording exists.

## Host access baseline

Figma connector reads succeed. Initial browser attempts failed, but the orchestrator subsequently connected to the Opera extension and listed its open tabs, including ChatGPT and the exact mentioned FigJam tab. Connector installation, shared-token OAuth completion and widget rendering remain untested; browser availability alone is not host proof.

## Nik's subsequent decisions, 2026-10-19

Nik explicitly chose the five same-level exceptions (the four L3→World arrows plus Time of Day→Setting), applicable-only parent completeness, and singular prefixes for Principles, Advancements, Events, Narratives, Goals, Conflicts, Arcs, Relationships and Motifs. These supersede the unresolved status above. The exact table and decisions are now in both02 copies;01 is contractv0.3.

## Widget design inventory, 2026-10-19

Root inspected original design file `rKShgd7vcQAauRcOoJb0r9` via read-only Plugin API. Its first page221:28 is a divider, not the whole file; node10:10 is a pitch-deck cover, not the app. Relevant original page is156:457, Morpheus Wire App. Existing screens include inspector ProjectView161:2155, MediaView161:3486, VideoView161:3610, library inspector161:3736, compact library161:3873, inline card161:3925, phone graph sheet164:1960; reusable ScopeBar171:1932 and button/poster components156:462–156:779. Root visually inspected161:2155: dark graph viewport, right entity details, horizontal/vertical scope controls. Old terminology and credit balances in source designs are superseded by current SAMO contract.

Prototype `cH58lwgQNXG5Vyw1zpH3Ko` contains display modes1:2, desktop graph PiP1:29, graph+track panel1:66, mobile fullscreen1:134. Root inspected screenshots of1:66 and1:134: transparent/matching chat background, left nav, right unboxed track hierarchy with solo/visibility controls, bottom nav, mobile fullscreen. This establishes concrete visual evidence, not Nik's approval of the prototype;06 still calls it unreviewed and requires agreed mockups before building. At the initial inventory, Host Widgets page293:2 had no children. Subsequently root created editable review drafts299:2 (graph navigator) and299:3 (inline widgets) in original file rKShgd7vcQAauRcOoJb0r9, reusing original components/fonts. These drafts have not been approved by Nik and are not shipped SDK code. Visual expansion is paused for the first deployed auth/source slice. Final visual verification and component cleanup remain pending.