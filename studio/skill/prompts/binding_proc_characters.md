PROCEDURE: CHARACTERS (Round 1)

Goal: which records are the same person; aliases linked, not merged.
Input: the list of character nodes (id, name, time points) and hints the code noticed (candidates, a clue and not a proof). Pronouns and vague mentions are not in this list; the mention calls resolve them.

Name key first: lower case, drop articles, titles (Mr., Dr., Captain, King) and suffixes (Jr.). Records with the same key are one bin.

Tests, in order (first hit decides):
1. SAME KEY: same name key means the same person, unless the text shows two of them at the same moment.
2. SHORT FORM: a first name, last name or title + last name of a full name in the story means the same person as that full name (Stark = Mr. Stark = Tony Stark).
3. ROLE NAME: a role-only name ("the bartender") joins a named person only when a quote in the same or an adjacent time point names them.
4. TWO PERSONAL NAMES: different personal names are one person only when the text states it. Quote it. Read these first in Step 2.
5. ALIAS: a disguise, persona or code name stated in the text goes in `personas`, never in `groups`.

Canonical name: the fullest proper name as written, else title + last name, else first or last name, else role. A pronoun or a descriptive clause never wins.
Never: two people sharing a title are one person only when tests 1 to 4 say so.

ANSWER: "groups" = one entry per person with two or more nodes (canonical, members = node ids, evidence = time point ids, why). "personas" = the ALIAS pairs (a, b, evidence).
