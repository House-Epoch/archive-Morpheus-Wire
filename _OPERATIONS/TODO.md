# TODO — v2/beta

> **Active sprint tasks only. Read at session start. Update after every task.**
> **For full sprint details see BETA_PLAN.md**
> **For completed v1 history see COMPLETED_V1.md**

---

## STATUS: ◆ SPRINT 1 — CLEAN GREENLIGHT

```
UPDATED: 2026-02-11
BRANCH: v2/beta
PLAN: _OPERATIONS/BETA_PLAN.md
HANDOFF: _SESSIONS/SESSION_HANDOFF.md
```

---

## ◆ SPRINT 1: CLEAN GREENLIGHT

### Backend — Remove Deprecated Code
```
[ ] CLEAN-001 │ ◇🅑 │ Remove greenlight/pipelines/outline_generator.py
[ ] CLEAN-002 │ ◇🅑 │ Remove greenlight/pipelines/director.py
[ ] CLEAN-003 │ ◇🅑 │ Remove greenlight/pipelines/storyboard.py
[ ] CLEAN-004 │ ◇🅑 │ Remove greenlight/api/production.py (old proxy)
[ ] CLEAN-005 │ ◇🅑 │ Remove greenlight/core/external_services.py (old clients)
[ ] CLEAN-006 │ ◇🅑 │ Remove greenlight/core/production_transform.py (old format)
[ ] CLEAN-007 │ ◇🅑 │ Clean pipelines.py — keep world-builder + references only
[ ] CLEAN-008 │ ◇🅑 │ Clean main.py — remove production router, keep admin
```

### Backend — Add New Architecture
```
[ ] ARCH-001  │ ◇🅑 │ Add orchestration.py (POST /api/projects/:id/produce)
[ ] ARCH-002  │ ◇🅓 │ Migration 007: Add current_phase + output_format to projects
[ ] ARCH-003  │ ◇🅓 │ Migration 008: Add scripts, entities, reference_images,
                       writing_sessions, prompt_packages, prompt_items,
                       assets, exports tables (v2 schema)
[ ] ARCH-004  │ ◇🅑 │ Update dal.py for new schema
[ ] ARCH-005  │ ◇🅑 │ Update config.py — service URLs (MORPHEUS/CINEPRO/LUCIDBOARD)
```

### Frontend — Phase-Based Navigation
```
[ ] UI-001    │ ◇🅕 │ Update sidebar.tsx: Write | World | Produce | Edit | Export
[ ] UI-002    │ ◇🅕 │ Update workspace.tsx: route by project phase
[ ] UI-003    │ ◇🅕 │ Update store.ts: phase-based state (remove old modes)
[ ] UI-004    │ ◇🅕 │ Update header.tsx: remove Quick Gen + old Produce button
[ ] UI-005    │ ◇🅕 │ Add format-picker-modal.tsx (Video / Comic / Storyboard)
[ ] UI-006    │ ◇🅕 │ Remove production-view.tsx (old Lucidboard proxy view)
[ ] UI-007    │ ◇🅕 │ Remove produce-modal.tsx (old production modal)
[ ] UI-008    │ ◇🅕 │ Remove storyboard Quick Gen from storyboard-view.tsx
```

### Testing + Deploy
```
[ ] TEST-001  │ ◇🅣 │ E2E: Upload → Entities → World Bible → Confirmed Package
[ ] DEPLOY-001│ ◇   │ Deploy clean Greenlight on v2/beta
```

---

## ◇ UPCOMING SPRINTS (queued)

```
Sprint 2: CineProAgent format modes (depends on Sprint 1)
Sprint 3: Lucidboard generation + editing + export (depends on Sprint 2)
Sprint 4: Morpheus writing engine (depends on Sprint 1)
Sprint 5: Integration + beta hardening (depends on all)
```

---

## SPRINT PROGRESS

```
Sprint 0: Context Restructure  ◉ COMPLETE (this session)
Sprint 1: Clean Greenlight     ◆ ACTIVE
Sprint 2: CineProAgent         ◇ QUEUED
Sprint 3: Lucidboard           ◇ QUEUED
Sprint 4: Morpheus             ◇ QUEUED
Sprint 5: Integration          ◇ QUEUED
```

---

TRACE: ●◆_SPRINT1
VERSION: 2.0 (v2/beta)
