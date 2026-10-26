PROCEDURE: DIALOGUE (Round 2)

Goal: who speaks each line, and which pieces form one line. Run Steps 1, 3 and 5 only.
Input: the dialogue nodes of a stretch of the story (id and the time points it is at) and the characters who may speak.

For each line in story order, tests in order (first hit decides):
1. CUE: a speaker cue in capitals just before the line names the speaker. (V.O.), (O.S.), a voice on the phone, a journal or a narrator means: name the speaker and set off_screen true.
2. ATTRIBUTION: "she said", "he asked" or a name in the same or the next sentence names the speaker.
3. CONTINUATION: no new cue and no action since the previous line means the same speaker. If it is the same sentence cut across time points, list the pieces as one line, first piece first.
4. TURN ORDER: only when exactly two characters speak in this stretch, an exchange alternates between them.
None passes: leave the speaker out. Never guess. Never join two different lines, even from one speaker.

ANSWER: "lines" = one entry per dialogue node (node, speaker = the character id, off_screen, evidence = time point ids). "continuations" = the pieces of one line cut across time points, first piece first.
