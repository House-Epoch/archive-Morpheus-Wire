# Offline Studio recovery evidence

Base: `f82f020a0a0d74e74f306dbfe841038283ce6a2c`, branch `codex/pipeline-contract-alignment`, plus the exact files hashed below. Root integration owns the eventual candidate commit.

This fixture mounts the actual Navigation, ProductionRunModal, DetailPanel and store. API responses and saved-media Storage access are doubles; no backend mutation, provider call or live recovery is proved. The accepted image is an existing static fixture, not a new generated product. Exhausted-allowance classification is supplied by the API double; this test proves rendering and safe commands, not server classification or admission.

Commands, executed from apps/morpheus-studio:

```text
npm run dev:web -- --host 127.0.0.1 --port 5187
PLAYWRIGHT_BASE_URL=http://127.0.0.1:5187 npx playwright test e2e/studio-recovery.spec.ts --reporter=list --output=output/studio-recovery-playwright
npx vitest run src/components/ProductionRunModal.test.tsx src/components/ProductionRunModal.refresh.test.tsx
npx eslint e2e/fixtures/studio-recovery.tsx e2e/studio-recovery.spec.ts src/components/ProductionRunModal.tsx
git diff --check
```

Results: Playwright 3 passed, modal tests 52 passed, ESLint and diff checks exit 0. See [Playwright log](studio-recovery-e2e.txt) and [modal log](studio-recovery-modal-tests.txt). The fixture proves stopped-plan review, closure, a new plan and one resume dispatch despite duplicate commands, with a decoded accepted image visible before and after. Both stopped-state text locations remain truthful. The exact exhausted-allowance operator_attention explanation disables Navigation dispatch; a separate expired-evidence review_production_plan case preserves the modal explanation and permits plan review without dispatch. Missing checkpoint policy remains a separate backend test; no fabricated missing-policy UI classification is included.

SHA-256 of tested files (raw worktree bytes):

- `src/components/ProductionRunModal.tsx`: `baf3db42adffde68f68f9e76f10e2b849af764861d93df515c040dfdfd2fed4f`
- `e2e/fixtures/studio-recovery.html`: `17fe1ebc9b57cddce67c587f5701ff450debeee1cddaa3e20ce749c07e8521bf`
- `e2e/fixtures/studio-recovery.tsx`: `b8a172a0f5ec62c7c8df1ff5c37b0b2403f38d269c4184b794eaf5ce4b50fb19`
- `e2e/studio-recovery.spec.ts`: `f342368959c7b3a5bb404a6835e5e663d191828ca82aab2ee14dc637e35cc9e8`
