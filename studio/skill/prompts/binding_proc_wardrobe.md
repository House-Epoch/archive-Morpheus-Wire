PROCEDURE: WARDROBE (Round 2)

Goal: who wears each outfit, and which outfit nodes are one outfit.
Input: the wardrobe nodes (id, name, time points) and the characters who may wear them.

For each outfit, WEARER tests in order (first hit decides):
1. NAMED: the time point names the wearer with the garment ("her red coat" with her named, "Tony's jacket").
2. SUBJECT: the sentence that puts the garment on is about one named character.
3. MENTION: the wearer is a pronoun and the same or the previous time point names the one it points at.
None passes: leave the wearer out. Never guess.

SAME OUTFIT, to merge (all must hold): the same person, the same garment, the same stretch of story. Two people in similar clothes are two outfits.

ANSWER: "wardrobe" = one entry per wardrobe node (node, worn_by = character ids, evidence = time point ids). "groups" = the SAME OUTFIT merges (canonical = the fullest name; members = node ids).
