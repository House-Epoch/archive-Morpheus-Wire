# `@morpheus/contracts`

Single Source of Truth for Morpheus Wire v2 contracts, JSON Schema 2020-12 closed validators, dual `worker_input` / `stored` schema generation, RFC 8785 JCS request digests, Higgsfield-only `ModelRegistry`, 100% BYO `studio.user_connection/1` projections, Comic Graphical Normalization & Flipbook contracts, and Tier 1/2 validations.

## Codegen & Verification

```bash
npm run generate
npm test
```

Outputs:
- `generated/schemas/*.json`
- `generated/types.d.ts`
- `catalog.json` (and `generated/catalog.json`)
