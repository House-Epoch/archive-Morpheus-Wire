# Thematic Agent

Thematic is the single pre-Chrono semantic reading of the story. It runs at wave **2.7**, after `dialogue_agent` and before `chrono_agent`, and owns four distinct namespaces: `nar_`, `ke_`, `cfl_`, and `thm_`.

This merge retires the standalone `narrative_agent`; it does not retire Narrative ontology. Threads, indispensable turns, conflicts, and thematic arguments remain different graph facts because downstream consumers use them differently.

Primary causal path:

```text
dlg_
  ↓
thematic_agent
  ├─ nar_
  ├─ ke_
  ├─ cfl_
  └─ thm_
  ↓
chrono_agent
  ↓
chr_
```

Thematic uses source coordinates and upstream ids. It cannot depend on `chr_` because `chr_` does not exist yet. Chrono remains the sole authority for event grain and event boundaries. Secondary readers such as Scene/Page/Viewer continue consuming the semantic families they already legitimately use. Raw `thm_` does not become a Frame, Panel, or Video authority.

This PR deliberately contains no Choreography or Movement ownership change; those remain the separate #48 architecture.
