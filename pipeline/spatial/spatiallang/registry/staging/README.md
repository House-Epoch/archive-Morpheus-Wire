# SpatialLang registry staging

Agent-farm contributions enter the canonical registry through this directory only. A contribution consists of:

- one `*.candidate.json` document conforming to `spatiallang-candidate.schema.json`;
- its deterministic fixture beneath `fixtures/`;
- a fixed fixture seed and SHA-256 byte stamp.

Run `npm run registry:validate-staging` before review. Failures are emitted as bounded `E! REG...` repair lines. Validation does not merge or modify the canonical registry; a maintainer remains the one-way valve owner.

Candidate codes must be unique, two or three lowercase ASCII characters, and at edit distance two or greater from codes in the same category. Placement metadata is mandatory even when `anchorSets` is empty.

