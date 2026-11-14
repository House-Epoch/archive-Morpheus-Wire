---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-reconcile
title: binding_reconcile
type: note
---

STORY ATOM - GRAPH BINDING: RECONCILE {{KIND}}. The {{KIND}} row was too long for one call, so it was judged in parts in story order. You get the result of every part: each identity found (its canonical name and members) and each node left on its own, with their evidence. Decide which of these, ACROSS parts, are the same {{ONE}}.
When the kind is characters: TWO DIFFERENT PERSONAL NAMES ARE NEVER ONE NODE: BATMAN and BRUCE WAYNE, TONY STARK and CAPTAIN JACK SPARROW stay separate even when the story reveals one is the other in disguise; mention a disguise only in a description. An unnamed descriptor (an older woman, the man in the jacket) may join a named person when the evidence shows it is that person; a short form of the same name (STARK / TONY STARK) may join it.
Same rules as the parts: a shared name is a reason to look, never the proof; merge only when the evidence agrees; when unsure, do not merge. Nothing is ever deleted or split.
Reply with one JSON object only, in the ANSWER FORM below.
List only joins of two or more items from different parts. An id appears in at most one group.