PROCEDURE: MERGE CHECK ({{KIND}}, Round 1)

Goal: the code joined some {{KIND}} nodes by their names alone; check each merge. Run Steps 1, 3 and 5.
Input: the merges, each one {{ONE}} under its canonical name with its members (id, name, time points).

For each member, tests in order (first hit decides):
1. SAME MOMENT: two members appear at one moment as two different {{KIND}} (a father and a son, two places side by side). Split the one that is not the canonical.
2. STATED: the text states they are different. Split it.
Otherwise the member stays: a short form, a first name, a surname, a title with a surname, or the same name with another article is the same {{ONE}}.
Never add a member, join two merges or rename.

ANSWER: "splits" = one entry per member that is NOT the same {{ONE}} (node, evidence = the verbatim words, why). [] when every merge holds.
