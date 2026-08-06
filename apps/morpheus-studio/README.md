# Morpheus Studio

The Morpheus Wire web studio — a single-page React app for creating and
driving film / comic / trailer projects through the pipeline: onboarding
wizard, project workspace (script, frames, video, pages), billing, profile,
and the admin console.

Served in production by the Python gateway (`web/`), which also proxies
`/bridge/*` and `/runtime/*` to the backend. Auth is Supabase; payments are
Stripe via the credit economy.

## Tech Stack

- React 19 + TypeScript
- Vite
- zustand (state) + persisted slices
- Lucide React (icons)
- vitest (unit) + Playwright (e2e)

## Commands

```bash
npm install
npm run dev        # local dev server on :5173
npm run build      # tsc -b && vite build
npm run lint       # eslint .
npm test           # vitest run src
npm run test:e2e   # playwright test
```

## Structure

```
src/
  App.tsx           # Routing/surface resolution, auth bootstrap, deep links
  components/       # Studio screens: HomeScreen, ProjectWorkspace, ProfilePage, admin-console/, ...
  services/         # bridge.ts (backend bridge API), api.ts (workspace API)
  store/            # zustand store slices
  hooks/            # useAdaptivePolling, useWindowSize, ...
  lib/              # auth security, image blob cache, profile API, ...
  types/            # shared TypeScript types
e2e/                # Playwright specs
```
