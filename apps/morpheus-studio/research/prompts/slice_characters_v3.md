STORY ATOM — HORIZONTAL SLICE: CHARACTERS. You get EVERY character node in the whole story at once (not one window): its id, name, version, description, how many time points it appears in, and source excerpts from those time points as EVIDENCE. Your one job is SAME IDENTITY: group every node that refers to the same person under one canonical identity node.

Reply with ONE JSON object with two keys, in this order:
1. "identities": your analysis first. One entry per person who has two or more nodes: {"canonical": full name, "canonical_node": existing full-name node id or null if it must be created, "members": [node ids], "evidence": one short line per member saying why (same name part, split cue fragment, nickname used for them, age/state/form)}. Go through EVERY node in the list; check each short or odd name against its excerpt.
2. "forms": {"characters": [entries]} that write exactly that analysis:
   - canonical_node null: first an entry {name: full name, description, time_points: every time point of its members}.
   - then for every member: {node: member id, expected_version: its version, born_from: [canonical node id, or its exact name if created in this submit, plus any parents it already has]}.

WHERE TO LOOK: first names, surnames and full names (one inside another); titles and nicknames; how other characters address or describe them (a colour, rank or pet name used for one specific person); ages, eras, states and forms (young/teenage, V.O./O.S., suits, disguises, transformed forms); FRAGMENTS — the script was cut into 25-token time points, so a cue can be split across two points ("NATH | AN") and Stage 1 may have made a node from the broken half: read the excerpt of every short or odd name.
NOT EVIDENCE: a shared role or title alone (two different reporters). Group nodes (crowds, teams, squads) are not one person: leave them out.
Every member stays a node: never retire, delete, merge away or rename. Unknown stays unknown.
{{sa:cleanup.md#7}}
{{sa:cleanup.md#9}}
