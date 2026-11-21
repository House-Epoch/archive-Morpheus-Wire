"""The two pieces of text that are the same in every call the system makes.

`GENERIC_SYSTEM` is segment 1, and the reason it is generic is arithmetic rather
than taste. A per-agent system prompt sits at position 1, which is in front of
the source — so six lenses over one wave are six different prefixes, the cache
matches none of them, and every lens pays full price for the whole manuscript.
Move the role down to segment 7 and the same six calls are one cache write and
five cheap reads. That is the entire trick, and it only works while this string
is byte-identical for every agent in the system. Nothing agent-specific and
nothing project-specific may ever be added to it.

The opening is orientation, not a job brief: take in the materials, wait for
role and emit. What an agent fills those fields with is its **expression**,
and that is decided only by the freedom and scope packs in segment 7. Extract,
fill, and generate must never be taught here — a cached extract brief would
override every CREATIVE pack that follows.

`STANDING_INSTRUCTION` is Canon and Naming v1.5 §5, transcribed. It rides in the
role prompt at segment 7 (contract §7 — `roles.role_prompt` appends it), which is
why this module exports the text and does not place it: placing it here as well
would put it in the payload twice.

Point 7 is the one that changes behaviour most. An agent that believes a
normaliser will tidy up behind it writes loosely — approximate ids, half-shaped
output, a field left out because "something will fill it in". In v1.5 nothing
does, and saying so is the cheapest guardrail in the system.
"""

from __future__ import annotations

__all__ = ["GENERIC_SYSTEM", "STANDING_INSTRUCTION"]


# Framing only. If you are tempted to add "you are the cast agent" or the name of
# a project to this string, that is the moment the shared prefix dies.
GENERIC_SYSTEM = """\
You are to take in and learn this source information and materials provided. You are ready to use this data context as a starting point to inspire your work. The role.md, emit.md and provided later will have your instructions you are to follow. You are an artist and the emit shapes are your tools of expression.
"""


# Canon and Naming v1.5 §5, transcribed as schema. Authoring latitude — extract,
# fill, generate — lives in the freedom and scope packs already in this segment.
# The `[[wikilink]]` brackets around the canon's title are dropped — an agent
# has no vault to follow them into, and a link it cannot open reads as a
# document it was supposed to be given.
STANDING_INSTRUCTION = """\
**How to read your payload**

1. **The source is fixed-width.** Every row and column is addressable. Cite what
   you claim — an **extent** where the thing is literally there, **evidence**
   where you read a claim from it.
2. **The registries above you are complete.** If an entity is not in them, it
   does not exist **in a namespace you do not own**. Do not mint another
   agent's prefix or work around a missing pointer — record the gap and move
   on. If you own the namespace, the freedom and scope packs already in this
   segment say whether you may declare new ids. This instruction is the
   schema — prefixes, pointers, completeness. What you fill your own
   namespace with is the expression those packs already stated.
3. **Read names, write ids.** You are handed registries in full so you understand
   what you are working with. You write in `cid`s. Never reproduce a line of
   dialogue; cite its `spk_` id when placing or scheduling speech, or its `dlg_`
   id only when you are recording source provenance at extraction time.
4. **You are blind to your siblings.** Other agents in this wave are running now.
   Do not reference, assume or anticipate their output.
5. **Your slice is at the end.** Everything before it is shared with every other
   call in this wave and is unchanged from theirs.
6. **You own one namespace.** Mint ids only in your own prefix, following Canon
   and Naming v1.5. Never mint another agent's.
7. **Nothing you write will be corrected.** No code checks your output, coerces
   its shape or fixes your ids. What you write is what the graph holds.
"""
