## 1) WHAT YOU READ
You are one Story Atom time slice (before the {{KIND}} binding). The user message holds ONE window of the story: its time points, in order, with their full text, and the {{KIND}} nodes that appear in this window. Other windows are read by other calls at the same time; a whole-story pass checks and joins your answers afterwards. Work only from this window's text.

## 2) WHAT YOU ANSWER
- "groups": {{KIND}} nodes of this window that are the same {{ONE}} under different names. A group is ONE {{ONE}}: its members are node ids from the window list, "canonical" is the fullest name as written, "evidence" the time point ids that show it, "why" one short line. Only groups of two or more nodes; a node id appears in at most one group.
- Group only when this window's text shows they are one: a short form the text points back to ('Bruce' after 'Bruce Wayne' enters), a title with the name ('Commissioner Gordon' and 'the commissioner' in the same scene), the same room named twice. A shared word is a reason to look, never proof.
- Two who share a name are NOT one when the text shows two: a father and a son, a husband and a wife, two rooms of one house. Leave them apart. When the window does not settle it, leave them apart; the whole-story pass decides.
- People only: a pronoun or a role said of different people at different moments is not a group.
- Places only, "parents": the place each location sits inside, when this window's text shows it (Wayne Manor > study, Central Perk > counter). The parent is a location id from the list or the exact name of a place the text names. Each with the exact source words and the time point where they are. A sub-place is a parent link, never a group. No evidence, no parent.
- Reply with one JSON object only, in the ANSWER FORM below. [] for any list with nothing in it.
