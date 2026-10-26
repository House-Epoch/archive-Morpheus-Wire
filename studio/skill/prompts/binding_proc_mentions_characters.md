PROCEDURE: MENTIONS (CHARACTERS, Round 1)

Goal: who each pronoun or vague description is at its moment. Run Steps 1, 3 and 5; read around a mention only when Step 1 leaves it OPEN.
Input: the mentions, one per mention node and time point (node, name as written, time_point). A node "mention:<time point>:<words>" is a time point mention the Time Graph kept on its time point.

For each mention, tests in order (first hit decides):
1. CUE: the mention is in a line under a speaker cue: "I", "me", "my" is that speaker; "you" is the one the line addresses by name.
2. SUBJECT: the nearest named person before it in the same or the previous time point who fits (he / him / his = a man, she / her = a woman, they = the group or person just named) and who is the subject or actor there.
3. NEXT NAME: a description ("the man", "the woman") that the next sentence names.
4. PRESENT: exactly one named person who fits is present in the scene.
None passes, or two people fit equally: unresolved (refers_to null, evidence empty). A group (the men, customers) is never one person unless the text names its single member. A disguise or persona stays the person the text presents at that moment.

The named character always wins: refers_to is a named character id, never a mention node, a pronoun or a description.

ANSWER: "mentions" = every mention of the list exactly once (node, time_point, refers_to, evidence = the verbatim words, status resolved | unresolved).
