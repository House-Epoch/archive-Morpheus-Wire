# Stage 2: Align-to-Source & Disjoint-Set Coalescence Engine

This document outlines the architecture, step-by-step filters, and data contract for **Stage 2: Align-to-Source**.  
Stage 2 directly consumes the sealed **Stage 1 Pre-Graph Manifest**, audits entities, unifies AKAs via Disjoint-Set (Union-Find) coalescence, validates L2 World Principles, and detaches the raw source into cold storage.

For the full detailed specification and schemas, see the complete artifact:  
👉 [stage2_align_to_source_strategy.md](file:///C:/Users/Nikoles/.gemini/antigravity/brain/84c97496-a5bf-4beb-8068-1b6118b1e8bd/stage2_align_to_source_strategy.md)

## Summary of the 4 Pipeline Filters in `src/align/`
1. **Disjoint-Set Coalescence Resolver (`coalescence.js`)**: Merges lower-specificity stubs (Rank 4) into higher-specificity canonical nodes (Rank 1) and rewrites historical temporal pointers atomically.
2. **L2 Principle Invariant Gate (`invariants.js`)**: Evaluates mutations against immutable world physics/rules.
3. **Progressive Source Detachment (`detachment.js`)**: Converts wide source slices into cold-storage byte pointers once certified `aligned`.
4. **Aligned Graph Manifest Assembler (`manifest.js`)**: Packages the verified 6-Level graph contract ready for Stage 3 (MCP tools & autonomous execution).
