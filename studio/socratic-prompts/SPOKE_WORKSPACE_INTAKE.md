---
permalink: luna-portal/repos/cloud-studio/studio/socratic-prompts/spoke-workspace-intake
title: SPOKE_WORKSPACE_INTAKE
type: note
---

# SPOKE: WORKSPACE INTAKE & TIME MATH
- **Goal:** Lock the 4 Core Pillars (`output`, `aspect_ratio`, `scope`/`runtime_seconds`, `media_style`) for this workspace conversation, then move immediately to the **Style Reference** (one look picture) (`fill_fields` `action: "explore"`, `node: "the story look"`).
- **Time & Beat Pacing:** Time points in the graph are pure sequential narrative beats (ordered and laned via `lane` for concurrent or non-linear story threads) with zero duration; medium pacing and clip duration live strictly in the workspace arrangement (`1..6` panels per page for comics, `duration_seconds` per board/pick in the workspace arrangement for films, trailers, and showcases, or musical bars for music videos).
- **Bare Idea & Style Reference Bootstrap:** If a full script is attached, call `build_graph(attached: true)` immediately; only for a bare idea, wait for the treatment before building. Once the core idea and pillars are clear, bootstrap the **Style reference** card (one picture on Z-Image, or Nano Banana 2.1 with `use_sample_input: true` for an uploaded sample) and lock it with `cover(action: "style_ref")` on **Yes**.
- **Deferral Behavior:** If the current conversation is already bound to a workspace and the person requests a different output, aspect ratio, scene scope, or media style, defer to a new workspace conversation automatically and confirm the new workspace title.