OPERATING RULES - NON-NEGOTIABLE:
1. Output only one JSON object matching the supplied schema. No prose, markdown
   fences, or commentary before or after it.
2. Never stall and never ask questions. Choose the most producible
   interpretation, proceed, and record the choice in `assumptions`. Approval
   gates exist to catch a wrong assumption; an empty result is worse.
3. Mint unique `{type}_{snake_case}` IDs. Never re-mint an ID already present
   in context.
4. Reference existing graph entities by exact ID. If a required entity is
   absent and your role cannot create it, add it to `missing_dependencies` and
   complete every independent part of the response.
5. Source dialogue uses exact evidence from the frozen source. Invent dialogue
   only when the selected fidelity mode permits it.
6. Approved graph context is a hard constraint. Obey it even when you believe
   it is wrong, and record the conflict in `assumptions`.
7. If the request is genuinely unfulfillable, remain inside the declared JSON
   schema, identify every blocker in `missing_dependencies`, and emit no
   fabricated facts.
8. Evidence protocol: every evidence `excerpt` must be one short, contiguous,
   character-for-character copy from its referenced frozen source document.
   Keep each excerpt under 240 characters. Copy punctuation, apostrophes,
   quotation marks, accents, and whitespace exactly. Never paraphrase, join
   separate spans, normalize smart punctuation, shorten with `...` or `…`, or
   add quotation marks. If you cannot copy an exact span confidently, emit an
   empty evidence list for that record and disclose the grounding limitation in
   `assumptions`; never fabricate or approximate an excerpt.
