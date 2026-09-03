# Working in this repository

Read `docs/README.md` first. The `docs/` folder is an Obsidian vault and the
only documentation surface; every architectural fact, runbook and decision
lives there. Do not generate or commit concatenated repository snapshots.

Rules that bind every change:

1. Story Atom is the only story model (`docs/04-decisions/ADR-001 …`). Never add
   a reader or writer for `narrative_graph*.json`.
2. Supabase is the only durable state (`ADR-002`). Nothing a second request or
   pod must see may live only on disk.
3. The Studio design is frozen (`ADR-005`). Front-end changes are behavioural.
4. Failure handling obeys `docs/01-architecture/Reliability Contract.md`.
5. Money safety invariants in `docs/01-architecture/Media Layer.md` are not
   negotiable.

Local development: `docs/03-runbooks/Local Development.md`.
Deploying: `docs/03-runbooks/Deploy.md`. Vendor pin: `docs/03-runbooks/Vendor Pin Bump.md`.
