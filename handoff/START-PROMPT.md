# Start prompt for Claude

Paste the block below into Claude (Claude Code in the `morpheuswire-homepage` folder, with computer use or Claude in Chrome available for the browser).

```
You are picking up the Morpheus Wire Studio chat work on this machine. The repo is the current folder, checked out on PR #8
(lane-chat/TASK-216-socratic-workspace-chat). Read handoff/README.md and handoff/ITERATION-LOOP.md first, then
handoff/reference/PLAN-005.md, and the newest entries in handoff/runs/RUN-LOG.md.

Goal: make the Studio chat agent pass every scenario in ITERATION-LOOP.md on the sample story The Orchid's Gambit
(handoff/sample/), proving each one live in the real Studio page.

Steps:
1. Check the setup: .env present (never print it), node_modules installed, storyatom-cloud-mcp cloned next to this repo.
   Start the Studio with handoff/scripts/start-studio.ps1 (Windows) or start-studio.sh, and confirm health shows gpt-6-luna medium.
2. Create your work branch from this one: git switch -c lane-chat/EJ-loop-1
3. If handoff/runs/RUN-LOG.md has no project for this machine yet, build one:
   node --env-file=.env handoff/scripts/new-project.mjs "Loop 1 - Orchid Gambit - chat"
4. Run the scenarios S0 to S11 in order. Drive the Studio page at http://localhost:5911 with computer use exactly as a person
   would (I am signed in), take a screenshot for each result, and read the turn in .data-loop/studio.err.log.
5. For the first failing scenario: diagnose from the log and the stored chat, make the smallest fix that holds for any story
   (not just this one), add or update a test, run the test command from the README, restart the API only, and re-run the
   scenario live. Repeat until it passes, then move to the next.
6. After each scenario, append the result to handoff/runs/RUN-LOG.md (template in ITERATION-LOOP.md) with the screenshot path.
7. Commit with exact file staging (never .env or .data-loop), push your branch, and open a PR into
   lane-chat/TASK-216-socratic-workspace-chat. Do not merge it, do not push to main, do not force-push.

Rules: no invented story facts in the chat; keep conversations off (do not set STUDIO_CONVERSATIONS_ENABLED); do not apply
database migrations; spending other than sketches waits for the Approve button; when two fixes are close, take the faster one.
Stop and ask me before anything that cannot be undone. Report each loop in plain words: what passed, what failed, what you
changed, and the proof.
```
