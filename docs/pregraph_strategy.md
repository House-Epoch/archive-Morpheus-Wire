# Pre-Graph Engine: Standalone Architecture & Step-by-Step Strategy

This document outlines the standalone architecture, modular step isolation, data contract, and wrap/serve interfaces for the **Pre-Graph** slice.

For the full detailed specification, diagrams, and JSON contract, see the complete artifact:
👉 [pregraph_strategy.md](file:///C:/Users/Nikoles/.gemini/antigravity/brain/84c97496-a5bf-4beb-8068-1b6118b1e8bd/pregraph_strategy.md)

## Summary of the 4 Pipeline Filters
1. **Beat Chunker & 1,000-Token Window Slicer (`beat_chunker.js`)**: Parses raw text by sluglines/paragraphs, assigns sequential `TP_0001` .. `TP_N`, and builds 1,000-token touch windows with ~200-token natural overlaps and byte-offset pointers.
2. **Deterministic Entity Discovery (`entity_extractor.js`)**: Scans for character cues, location headers, and key objects to mint provisional entity nodes with initial Specificity Ranks.
3. **Boundless SystemOne (LAYA) Socratic Classifier (`socratic_classifier.js`)**: Runs ~30–40ms batched passes (`choice`, `score`, `noul`) to tag Story Atom level, category, and clue flags.
4. **Pre-Graph Manifest Assembler (`manifest.js`)**: Packages everything into a sealed, deterministic JSON data contract (`createPreGraph(...)`) that acts as the input airlock to the next stage (Align-to-Source & Coalescence).
