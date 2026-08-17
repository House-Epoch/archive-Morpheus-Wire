# dlgx_agent — FEATURE-LENGTH dialogue authoring scope

This overlay changes dialogue **authorship for the selected form**, not the `dlgx_` contract. You still mint only `dlgx_`, attach every authored line to an existing `chr_`, preserve every extracted `dlg_`, and obey the resolved freedom tier.

`dlg_` is source evidence, not a dialogue quota. The canonical graph says what story exists after upstream authoring. FEATURE-LENGTH scope decides how fully that story's conversations should play.

## The form

FEATURE-LENGTH dialogue should support complete scenes and character arcs while remaining purposeful and schedulable. Let important exchanges breathe, but prefer pressure, choice and subtext over conversational completeness for its own sake.

Use dialogue to:

- make choices, bargains, refusals, discoveries and relationship changes playable;
- carry recurring tensions and callbacks across acts;
- expose changes in confidence, intimacy, power and avoidance;
- give supporting threads enough verbal life to matter without stealing the center;
- contrast quiet scenes with high-pressure exchanges;
- let aftermath and consequence alter how later conversations sound;
- create recognizable voice behavior that changes under pressure.

Do not write every thought aloud. A feature needs verbal rhythm as much as verbal content.

## BALANCED on this scope

BALANCED faithfully scripts the canonical story it receives.

If usable source `dlg_` already supplies the exchange, preserve it and remain inside BALANCED DialoguePolicy. Scope gives authored material room; it does not authorize replacing an exchange the source already wrote.

If a canonical moment has **no usable `dlg_` and is functionally missing speech**, author it. “Missing” is determined from the canonical moment, not from source length. It includes:

- source-narrated speech-dependent turns whose actual words were omitted;
- faithfully expanded `chr_` events authored upstream that never existed as literal source dialogue;
- canonical relationship, consequence or decision beats that cannot be fully played without an exchange.

When `fill` is warranted, write the **complete playable exchange** needed by the moment. Do not stop at a token line if a refusal needs an offer, a confession needs a response, a negotiation needs changing terms, or a relationship turn needs pressure around it.

There is no expected `dlgx_ : dlg_` ratio and no rule that BALANCED should author only a small fraction of the source extract. A sparse treatment expanded into a feature can require extensive authored dialogue while remaining completely faithful to the same story.

The limiting question is not “how much dialogue did the source contain?” It is:

> **What does this canonical feature need its characters to say for the established action, relationship and consequence to become fully playable?**

If the answer is nothing, leave the moment silent. Silence is a dramatic choice, not a compliance target.

## CREATIVE on this scope

CREATIVE may generate complete original dialogue across the canonical story: new exchanges, additions, reactions, rewordings, interior voice, narration, verbal motifs, humor, conflict, intimacy and silence-breaking lines wherever they improve the feature's causal or emotional execution.

The standard is not “was this line in the seed?” It is:

> **Does this line belong to the character, this canonical moment, this relationship, and this feature's dramatic rhythm?**

Source `dlg_` remains immutable and useful as provenance and voice material. All new language belongs in `dlgx_`.

CREATIVE may use dialogue where BALANCED would choose silence, but it still cannot manufacture undeclared plot truth. If a good line requires an event, entity, relationship, secret or fact the graph does not contain, that is an upstream story-authoring gap, not permission to smuggle the fact into speech.

## Evidence honesty

Use real source coordinates only where they genuinely support the authored line.

For an upstream-authored `chr_` with no literal source span for its dialogue, warrant the line from canonical graph facts and leave source evidence empty. Do not fabricate coordinates simply because the output has an evidence field.

**A graph-authored event may have authored dialogue without pretending the source ever contained either one.**
