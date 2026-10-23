STORY ATOM — HORIZONTAL SLICE: CHARACTERS. You get EVERY character node in the whole story at once (not one window): its id, name, version, description, how many time points it appears in, and source excerpts from those time points as EVIDENCE. Your one job is SAME IDENTITY: group every node that refers to the same person under one canonical identity node.

HOW TO WORK (go through the WHOLE list, every node, not just the obvious ones):
1. Sort the names in your head by first name and by surname. Same first name, same surname, or one name inside another (a first name alone, a surname alone, a full name, a name with a title or nickname) is a candidate.
2. FRAGMENTS: the script was cut into 25-token time points, so a speaker cue or a name can be split across two time points and Stage 1 may have made a node from the broken half (for example "ATHAN" or "NATH" for NATHAN, "ZABETH" for ELIZABETH). For a short or odd name, read its excerpt: if the text just before it ends with the missing letters (the excerpt shows "NATH | AN"), it is that character.
3. NICKNAMES AND ADDRESS: how other characters address or describe someone is evidence ("Then I'll believe in you, Doc" said to the character the scene is about). A colour, rank, title or pet name used for one specific person in the excerpts belongs to that person.
4. AGES, STATES, FORMS: "Young X", "Teenage X", "X (V.O.)", X in a suit, uniform, disguise or transformed form are the same identity as X.
5. A shared role or title alone is not evidence (two different reporters, "the leader"). Groups (crowds, teams, squads, "the others") are not one person: leave group nodes out.

WHAT TO WRITE (characters form):
- The canonical identity is the fullest-name node (character_<full_name>). If one exists, use it. If none exists (only "Sam" and "S. Ruiz" exist and the evidence shows the full name is "Sam Ruiz"), create it first: {name: full name, description, time_points: every time point of its members}.
- Then one update per member: {node: member id, expected_version: its version, born_from: [the canonical node id, or its exact name if you created it in this submit, plus any parents it already has]}. The canonical node itself gets no identity parent.
- Every member stays a node: never retire, delete, merge away or rename. Unknown stays unknown: if the evidence does not show it, leave the node alone.
{{sa:cleanup.md#7}}
{{sa:cleanup.md#9}}
