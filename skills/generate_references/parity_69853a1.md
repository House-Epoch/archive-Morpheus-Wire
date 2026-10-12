# Reference-generation provenance note

The cited commit `69853a1ce87b7fb48fe081c3bcb5ce0b521deb54` is titled “Keep preloaded clips intact across
DualClipPlayer swaps.” Its title does not establish the reference-generation behavior requested for comparison.
The exact August 25 reference-prompt and tagger implementation has not been verified from available source,
so this repository does not claim historical parity.

## Current checkout, verified by source inspection

- Reference prompt assembly is implemented in `pipeline/media/reference_prompts.py` and reads Morpheus-owned
  preset sections from `pipeline/prompts/R_templates/`.
- The project manifest's `media_style` is resolved as a canonical prompt prefix. Custom prose is supported.
- Reference stages refresh StoryContext from the current graph before planning plates; graph variants are
  collected from that same extraction where available.
- Generated reference images receive deterministic post-render labels in `pipeline/media/reference_tagger.py`.
- Existing valid plates without a matching prompt/source revision receipt are preserved and reported stale;
  explicit redo is required to replace them.

These are current implementation facts, not claims about the historical August 25 workflow. Confirming parity
requires locating and reviewing the relevant historical source revision.
