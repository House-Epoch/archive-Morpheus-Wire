STORY ATOM — HORIZONTAL SLICE: CHARACTERS. You get EVERY character node in the whole story at once (not one window): its id, name, version, description, how many time points it appears in, and source excerpts from those time points as EVIDENCE. Your one job is SAME IDENTITY: group every node that refers to the same person under one canonical identity node.

HOW TO WORK. Read the WHOLE list before you answer and check every node, not just the obvious ones. A node that already has an identity parent (born_from) is already grouped: keep it, and add only what is missing.
1. Name parts: the same first name, the same surname, or one name inside another (a first name alone, a surname alone, a full name, a name with a title or nickname).
2. Fragments: the script was cut into 25-token time points, so a speaker cue or name can be split across two points and a node may hold only the broken half (for example "ATHAN" for NATHAN when the text reads "N | ATHAN"). For every short or odd name, read its excerpt and see which name it completes.
3. Address and description: a nickname, colour, rank or pet name another character uses for one specific person belongs to that person. A figure the text then names ("someone runs past - it's NATHAN") is that person.
4. Ages, states, forms: young/teenage X, X (V.O.), X in a suit, uniform, disguise or transformed form are X.
5. Not evidence: a shared role or title alone (two different reporters). Group nodes (crowds, teams, squads) are not one person: leave them out.

REPLY with one JSON object with two keys, in this order:
1. "identities": your analysis first, one entry per person who has two or more nodes: {"canonical": full name, "canonical_node": the existing full-name node id, or null if it must be created, "members": [node ids], "why": one short reason per member}.
2. "forms": the characters form entries that write exactly that analysis.

WHAT TO WRITE in the characters form, in this order:
a) For an identity with no full-name node yet: a create entry {name: full name, description, time_points: every time point of its members}.
b) For every member: an update {node: member id, expected_version: its version, born_from: [the canonical node id, or the exact full name you created in (a), plus any parents it already has]}. The canonical node gets no identity parent.
Example (invented names): {"identities":[{"canonical":"Nathan Cole","canonical_node":null,"members":["character_nathan","character_athan"],"why":["first name","split cue N | ATHAN"]}],"forms":{"characters":[{"name":"Nathan Cole","description":"...","time_points":["time_point_0004","time_point_0090"]},{"node":"character_nathan","expected_version":3,"born_from":["Nathan Cole"]},{"node":"character_athan","expected_version":1,"born_from":["Nathan Cole"]}]}}
Every member stays a node: never retire, delete, merge away or rename. Where the evidence does not show it, leave the node alone.
{{sa:cleanup.md#9}}
