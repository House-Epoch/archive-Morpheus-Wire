# Earlier verification Bible — native navigation check

This is a read-only UI check of the earlier authorized agent-authored Last Train source and its actual provider-generated Bible. It does not pass a gate for Power Rangers or InterKnotted.

Expected: navigate retained Bible records, follow source evidence and inspect existing revisions without changing canon or spending.

Native browser actions on the real DB-connected app:

- Search “Mira Vale” and filter cast: two relevant records, Mira and her brother Milo; no merging. Open Mira’s dossier: seven event links, two claims, three relationships and four dialogue links.
- Follow “¿Me escuchas?” to dialogue `a6f61bc1-f696-43b2-ad49-3482cc7325da`. Its source evidence opens at line 11, characters 584–599, highlighting the exact quotation in the retained source.
- Follow dialogue to event `e4d27ad7-adc0-41bd-b4b5-14f0477d9fc6`. The live view displays ticket booth location, radio and Mira participants, relative timing and linked dialogue.
- Open event history: revision `9570abb6-7714-40d9-bde5-173568b6f46e` and its snapshot are visible. Reload the deep link: the same event, location, participants and dialogue return.
- Browser console review: no errors or warnings.

UI navigation score: 3 for these inspected paths. Revision creation, newer v3 progress and exclusion UI remain unreviewed here. The earlier Bible still contains records needing creative review.

Durable evidence is captured in `verification/creative-proof/last-train-bible-evidence.json`, with project `d39dbfc8-e60e-417c-8f56-625d73d61c69`, source `c8231638-cd4d-464b-8274-93dc616b5681`, source revision `6cd6eb98-5c76-427a-a663-a86700449f98`, original analysis operation `35941221-3335-4944-9497-9dd4f16f919b`, and request `d2b25041-e151-4d2f-890e-f21a3f9abeec`.

Central-log screenshots: `_prior-bible-evidence-navigation.png`, `_prior-bible-event-history.png`. No new provider requests, DB mutations, reference acceptance or downstream generation occurred during this check.
