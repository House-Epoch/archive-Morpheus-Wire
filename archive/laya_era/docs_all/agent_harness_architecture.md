# Living Harness & Agent Interaction Evaluation

This document outlines the optimal operational harness for an external LLM agent to interact with the **Story Atom Graph** as a living, contextually delivering cognitive partner.

For the full detailed architecture, diagrams, and telemetry schemas, see the complete specification artifact:
👉 [agent_harness_architecture.md](file:///C:/Users/Nikoles/.gemini/antigravity/brain/84c97496-a5bf-4beb-8068-1b6118b1e8bd/agent_harness_architecture.md)

## Summary of the 4-Phase Living Loop
1. **Orientation (`storyatom_contract`)**: The agent loads the warm L1–L3 World Trunk (Time spine, Genre, Theme, Principles) + compact L4 Signposts in ~300 tokens.
2. **Focus & Epistemic Alignment (`storyatom_pack`)**: For any beat, the engine opens only active Temporal Points, runs Boundless LAYA to filter irrelevant entities, and masks spoilers (`unknowing` vs `knowing`).
3. **Reasoning & Creation**: The agent creates content and attaches a structured mutation manifest in a single turn.
4. **Consolidation & Pruning (`storyatom_unpack_commit` + `storyatom_advance_time`)**: L2 World Principles gate the commit, Disjoint-Set Coalescence automatically unifies AKAs, and completed beats roll up into L3 events—freeing working memory.
