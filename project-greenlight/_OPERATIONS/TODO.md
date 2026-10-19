# TODO — v2/beta

> **Active sprint tasks only. Read at session start. Update after every task.**
> **For full sprint details see BETA_PLAN.md**
> **For completed v1 history see COMPLETED_V1.md**

---

## STATUS: Post-Sprint 3 — Polish Phase

```
UPDATED: 2026-02-12
BRANCH: v2/beta
PLAN: _OPERATIONS/BETA_PLAN.md
HANDOFF: _SESSIONS/SESSION_HANDOFF.md
```

---

## ◉ SPRINT 1: CLEAN GREENLIGHT — COMPLETE

### Backend — Remove Deprecated Code
```
[x] CLEAN-001 │ ◉🅑 │ Remove greenlight/pipelines/outline_generator.py
[x] CLEAN-002 │ ◉🅑 │ Remove greenlight/pipelines/director.py
[x] CLEAN-003 │ ◉🅑 │ Remove greenlight/pipelines/storyboard.py
[x] CLEAN-004 │ ◉🅑 │ Remove greenlight/api/production.py (old proxy)
[x] CLEAN-005 │ ◉🅑 │ Remove greenlight/core/external_services.py (old clients)
[x] CLEAN-006 │ ◉🅑 │ Remove greenlight/core/production_transform.py (old format)
[x] CLEAN-007 │ ◉🅑 │ Clean pipelines.py — keep world-builder + references only
[x] CLEAN-008 │ ◉🅑 │ Clean main.py — remove production router, keep admin
```

### Backend — Add New Architecture
```
[x] ARCH-001  │ ◉🅑 │ Add orchestration.py (POST /api/projects/:id/produce)
[x] ARCH-002  │ ◉🅓 │ Migration 007: Add current_phase + output_format to projects
[x] ARCH-004  │ ◉🅑 │ Update dal.py for new schema
[x] ARCH-005  │ ◉🅑 │ Update config.py — service URLs (CINEPRO internal now)
```

### Frontend — Phase-Based Navigation
```
[x] UI-001    │ ◉🅕 │ Update sidebar.tsx: Write | World | Produce | Edit | Export
[x] UI-002    │ ◉🅕 │ Update workspace.tsx: route by project phase
[x] UI-003    │ ◉🅕 │ Update store.ts: phase-based state (remove old modes)
[x] UI-004    │ ◉🅕 │ Update header.tsx: remove Quick Gen + old Produce button
[x] UI-005    │ ◉🅕 │ Add format-picker-modal.tsx (Video / Comic / Storyboard)
[x] UI-006    │ ◉🅕 │ Remove production-view.tsx (old Lucidboard proxy view)
[x] UI-007    │ ◉🅕 │ Remove produce-modal.tsx (old production modal)
[x] UI-008    │ ◉🅕 │ Remove storyboard Quick Gen from storyboard-view.tsx
```

---

## ◉ SPRINT 2: CINEPRO AGENT — COMPLETE

```
[x] CINEPRO-001 │ ◉🅑 │ Created greenlight/cinepro/ as internal module
[x] CINEPRO-002 │ ◉🅑 │ engine.py — stage_project() orchestration
[x] CINEPRO-003 │ ◉🅑 │ storyboard_engine.py — frame-based staging
[x] CINEPRO-004 │ ◉🅑 │ comic_engine.py — page/panel staging
[x] CINEPRO-005 │ ◉🅑 │ video_engine.py — scene-based staging
[x] CINEPRO-006 │ ◉🅑 │ prompts.py — prompt generation templates
[x] CINEPRO-007 │ ◉🅓 │ Migration 008: staged_prompts table
[x] CINEPRO-008 │ ◉🅑 │ Integrated into orchestration.py produce flow
```

---

## ◉ SPRINT 3: LUCIDBOARD — COMPLETE

```
[x] LUCID-001 │ ◉🅑 │ generation.py API — image generation endpoints
[x] LUCID-002 │ ◉🅕 │ Lucidboard UI — timeline, image viewer, detail panel, toolbar
[x] LUCID-003 │ ◉🅕 │ ProduceView — format picker → staging → lucidboard
[x] LUCID-004 │ ◉🅕 │ Image preload pattern across all image components
[x] LUCID-005 │ ◉🅕 │ Job progress stack (sidebar notifications)
```

---

## ◉ POST-SPRINT REFINEMENTS — COMPLETE

```
[x] REFINE-001 │ ◉🅕 │ Remove all LLM/image model selectors (hardcode z_image_turbo)
[x] REFINE-002 │ ◉🅑 │ Fix world builder hallucinated characters (source text root cause)
[x] REFINE-003 │ ◉🅓 │ Migration 009: ingestion_source_text
[x] REFINE-004 │ ◉🅕 │ Replace Progress tab with sidebar job notification stack
[x] REFINE-005 │ ◉🅑 │ Optimize live updates + API performance for deployed environment
```

---

## ◇ SPRINT 4: MORPHEUS — QUEUED

```
[ ] MORPH-001 │ ◇🅑 │ Create morpheus writing engine (idea → script)
[ ] MORPH-002 │ ◇🅑 │ Outline generation (relocated from old greenlight)
[ ] MORPH-003 │ ◇🅑 │ Script drafting with revision support
[ ] MORPH-004 │ ◇🅕 │ Write view (frontend, currently placeholder)
[ ] MORPH-005 │ ◇   │ Deploy + test
```
NOTE: Beta works without this — users upload scripts directly.

---

## ◇ SPRINT 5: INTEGRATION + BETA HARDENING — QUEUED

```
[ ] INTEG-001 │ ◇🅣 │ E2E: Upload → Entities → World Bible → CinePro → Lucidboard
[ ] INTEG-002 │ ◇🅣 │ Test all 3 output formats end-to-end
[ ] INTEG-003 │ ◇🅕 │ Error handling across service boundaries
[ ] INTEG-004 │ ◇🅕 │ Loading states / empty states / error states in all views
[ ] INTEG-005 │ ◇🅕 │ Edit view (editor workspace)
[ ] INTEG-006 │ ◇🅕 │ Export view (download center)
[ ] INTEG-007 │ ◇   │ First-run user experience
[ ] INTEG-008 │ ◇   │ Security audit + rate limiting
[ ] INTEG-009 │ ◇   │ Beta launch
```

---

## ◆ UNCOMMITTED WORK

```
[ ] UNCOMMIT-001 │ ◆🅕 │ Commit image preload pattern changes (4 files)
[ ] UNCOMMIT-002 │ ◆   │ Commit conversation log trim
```

---

## SPRINT PROGRESS

```
Sprint 0: Context Restructure  ◉ COMPLETE
Sprint 1: Clean Greenlight     ◉ COMPLETE
Sprint 2: CineProAgent         ◉ COMPLETE
Sprint 3: Lucidboard           ◉ COMPLETE
Post-Sprint: Refinements       ◉ COMPLETE
Sprint 4: Morpheus             ◇ QUEUED
Sprint 5: Integration          ◇ QUEUED
```

---

TRACE: ●◆_POST-SPRINT3
VERSION: 3.0 (v2/beta)
