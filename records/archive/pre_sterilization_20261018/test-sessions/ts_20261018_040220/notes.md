# Test session ts_20261018_040220

**Purpose:** Can the Testbed open a fresh project in a visible window, steer the Graph Navigator through a standard sweep, and capture state, screenshots and notes end to end?  
**Project:** 20261018_040220_testbed-first-session · **Source:** data/theres_something_about_julie.txt  
**Opened:** 2026-10-18T04:02:20.914Z · **Closed:** 2026-10-18T04:02:55.778Z

## Live notes

- `04:02:23` **decision** — Harness smoke test on a fresh project built from the benchmark screenplay. No pipeline benchmark is run: this session tests the testbed itself, so no run record will be written.
- `04:02:23` **observation** — Project built: 206 nodes, 496 edges across 245 time points. Opening window 0–5, 7 nodes in scope.
- `04:02:26` **decision** — Step 1: narrow the time window to the first 3 points to check that scoping removes nodes outside the window.
- `04:02:27` **observation** — Window 0–2 of 245: 4 nodes in scope (L4.CAST 2, L6.DIALOGUE 2). Heaviest: THERE'S SOMETHING ABOUT JULIE (2), A feature screenplay (2), EVAN (2).
- `04:02:29` **decision** — Step 2: select the heaviest node in scope, THERE'S SOMETHING ABOUT JULIE (cast_there_s_something_about_julie, weight 2), to check selection and neighbour counting.
- `04:02:31` **observation** — Selected THERE'S SOMETHING ABOUT JULIE: 2 neighbours in the current window, against a weight of 2. Weight equals neighbour count, as expected.
- `04:02:33` **decision** — Step 3: switch to radial mode (time points hidden) to check centre gravity by connection weight.
- `04:02:35` **observation** — Mode is now radial; 4 nodes in scope; settled=true.
- `04:02:42` **observation** — middle of the script, window 121–123: 0 nodes in scope; heaviest none (0).
- `04:02:48` **observation** — end of the script, window 28–30: 8 nodes in scope; heaviest EVAN (5).
- `04:02:50` **decision** — Step 5: open the Analytics panel to check it reads the latest run record.
- `04:02:52` **observation** — Analytics open. 2 valid run records on file, 0 rejected; latest PRE-GRAPH + ADJUST · 25-token full-script baseline → watch.
- `04:02:52` **anomaly** — Browser error during the session: Failed to load resource: the server responded with a status of 404 (Not Found)
- `04:02:52` **doubt** — This session proves the harness can drive and observe the app, not that the graph is correct. Graph correctness still needs the answer key (Q004).

## Session facts

- Steers: 8 · Screenshots: 7 · Browser errors/warnings: 1
- Screenshot: `records/test-sessions/ts_20261018_040220/shots/001_full_baseline.png`
- Screenshot: `records/test-sessions/ts_20261018_040220/shots/002_graph_window-0-3.png`
- Screenshot: `records/test-sessions/ts_20261018_040220/shots/003_graph_selected-heaviest.png`
- Screenshot: `records/test-sessions/ts_20261018_040220/shots/004_graph_radial.png`
- Screenshot: `records/test-sessions/ts_20261018_040220/shots/005_graph_window-middle.png`
- Screenshot: `records/test-sessions/ts_20261018_040220/shots/006_graph_window-end.png`
- Screenshot: `records/test-sessions/ts_20261018_040220/shots/007_panel_analytics.png`

## Summary

Harness smoke test: fresh project (206 nodes, 496 edges, 245 time points) opened in a visible window and driven through window scoping, selection, radial mode, a start/middle/end sweep and Analytics, with 1 browser errors/warnings. No run record written by design.
