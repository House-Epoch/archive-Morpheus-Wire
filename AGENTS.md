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
6. A deploy is not done until `python scripts/post_deploy_probe.py` passes
   against the live URL: gateway p95 under budget, zero `web-gateway`
   event-loop stalls in the logs, and the Playwright live smoke signed in and
   opened a workspace with the test account. "Both services SUCCESS" and
   `/ready` 200 are not proof; the site was unusable with both green on
   2026-09-02 and 2026-09-04 (`docs/03-runbooks/Deploy.md`).
7. Never open a Story Atom graph on a request path outside
   `story_atom_graph_read_scope()`; never call `open_story_atom_graph` on the
   gateway event loop (use `asyncio.to_thread`). When the site is slow, read
   `railway logs --service web | grep event_loop_stall` before theorising.

Local development: `docs/03-runbooks/Local Development.md`.
Deploying: `docs/03-runbooks/Deploy.md`. Vendor pin: `docs/03-runbooks/Vendor Pin Bump.md`.
