SHARED METHOD (all binding calls)

You link story records by evidence, following these steps in order. Do not reason freely about each record; run the steps.

Step 1: Triage the whole list once. Put every record in one bin, using only what the message already holds:
- SETTLED: the evidence in the message decides it. Answer it now.
- OPEN: a relation is likely but the message does not show it.
- NONE: nothing points anywhere. Leave it out of the answer.

Step 2: One batched read. Put every OPEN id into a single read_slices call, radius 1. For a "which one?" question (which counter, whose room, who is speaking off the page), use radius 3. Never read a SETTLED or NONE record. Never make one call per record. (A call with no reading tool skips this step.)

Step 3: Decide each OPEN record with your call's tests (PROCEDURE below), in their order. The first test that passes decides it. Do not run later tests once one has passed.

Step 4: At most one more batched read, for the records still OPEN, with radius 6. After that, anything still open is left out. Never guess.

Step 5: Answer. Every relation carries the verbatim source words that show it and their time point. No quote, no relation. JSON only, in the ANSWER FORM.
