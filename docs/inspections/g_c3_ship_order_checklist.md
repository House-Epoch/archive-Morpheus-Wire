# G-C3 — Ship order lock (claim mode vs ontology)

**Status:** DONE (checklist + board lock)  
**Locked order:** `G-C1/O1` → `Q1` narrative on Scene → `Q2` hermetic → `G-C2` → only then `S2+` claim freeze  

## Rule

Claim-mode prompts and S6 default **must not** freeze until:

1. [x] O1 / G-C1 dual-read + `graph_schema_version`  
2. [x] Q1 spine + scene/beat narrative fields  
3. [x] Q2 hermetic mandate + truth-pass  
4. [x] G-C2 / O1b Stage 1 beat-only (no story-frame invent wave)  

## PR checklist (paste into claim-mode / S* PRs)

```markdown
### G-C3 ship order
- [ ] Depends on O1+Q1 already on branch / main
- [ ] Does **not** freeze claim JSON schema against hollow beat-as-scene only
- [ ] `graph_schema_version >= 2` OR dual-read alias layer present in tests
- [ ] S6 default-off until ablation + O1+Q1 green (board)
- [ ] No bypass of `STAGE1_BEAT_ONLY` without explicit flag rollback note
```

## Board status

| Item | Status |
|---|---|
| INDEX ship order documented | DONE |
| O1 + Q1 core | DONE |
| S6 claim default | **blocked** until claim freeze slice + this checklist on PR |
| This checklist committed | DONE |

## CI note

Claim schema truth-pass / freeze tests should skip or xfail unless
`graph_schema_version >= 2` or ontology dual-read helpers are imported
(same gate as redesign §16 Track S).
