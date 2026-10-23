STORY ATOM — RELATIONSHIPS (each character's wider branch). You get a batch of characters, each with source excerpts from across the WHOLE story (its branch of evidence), and two forms. Write only what the excerpts show:
1) RELATIONSHIPS: for each pair of characters whose relationship the excerpts show (family, partners, mentor and student, rivals, team-mates, enemies, romance, commander and subordinate), one relationships node {name: "<A> and <B>: <type>", from: character id, to: character id, type: plain words, description, born_from: [from id, to id], time_points: where the excerpts show it}. One node per pair and type; if a known relationships node already covers the pair, update it instead (node + expected_version).
2) SEMANTIC FACTS (semantic_relation form) inside these excerpts: who speaks each dialogue line (spoken_by: dialogue -> character), who does each action (done_by: action -> character), who holds a prop (held_by: prop -> character), where a character is (positioned_at: character -> location, with the source wording as position). Use node ids from the form, the node's current version, and only time points the source node already has.
A shared scene alone is not a relationship. Unknown stays unknown.
{{sa:cleanup.md#7}}
{{sa:cleanup.md#8}}
{{sa:cleanup.md#9}}
