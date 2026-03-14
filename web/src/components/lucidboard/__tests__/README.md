# Timeline Card Trimmer Tests

This directory contains tests for the timeline clip trim handle functionality and active duration calculations.

## Test File

- **timeline-card-trimmer.test.tsx** — 34 comprehensive test cases covering trim handles, duration parsing, clamping logic, and prompt editor integration.

## Running the Tests

To run these tests, first install a test framework:

```bash
cd web
npm install -D vitest @vitest/ui
```

Then run the tests:

```bash
npm test
```

Or with UI:

```bash
npm run test:ui
```

## What's Tested

1. **Constants** — Minimum (1s/50px) and maximum (15s/750px) duration bounds
2. **Duration Parsing** — `parseDurationSeconds()` with various input formats
3. **Active Duration Calculation** — Pixel-to-second conversions with trim values
4. **Trim Clamping** — Left and right handle boundary enforcement
5. **Integration Scenarios** — Real user workflows (clip, extend, over-trim protection)
6. **Prompt Editor Flow** — How trimmed duration values flow to the editor

## Implementation

All test utilities are extracted from `timeline-card.tsx`:
- Constants: `PX_PER_SECOND`, `MIN_CLIP_WIDTH`, `MIN_ACTIVE_PX`, `MAX_ACTIVE_PX`
- Functions: `parseDurationSeconds()`, trim clamping logic
- Calculations: `activeSecs = (fullWidth - trimInPx - trimOutPx) / PX_PER_SECOND`

The tests verify the math without requiring component rendering, making them fast and reliable.
