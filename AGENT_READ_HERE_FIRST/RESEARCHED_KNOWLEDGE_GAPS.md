# Researched Knowledge Gaps

> **Priority 0 — Agents read this FIRST.**
>
> This file logs researched knowledge, corrections to outdated information,
> and external tool/API/protocol changes discovered during agent sessions.
> If you discover something that contradicts your training data or find
> updated information about an external dependency, LOG IT HERE.

## Categories
- `api` — API endpoint changes, new versions, deprecations
- `tool` — External tool updates, CLI flag changes, new features
- `protocol` — Protocol or schema changes (REST, GraphQL, WebSocket, etc.)
- `schema` — Data schema changes, new fields, type changes
- `cli` — CLI tool updates, new commands, changed flags
- `ssh` — SSH/auth/credential changes
- `webinfo` — Web resource changes, URL changes, documentation updates
- `external` — Any other external dependency change
- `correction` — Correcting known outdated knowledge from training data

---

## 2026-05-02 — Ripple Effect Protocol (REP) — authoritative source + our drift

**Category:** `correction` + `protocol`

**Source.** *Ripple Effect Protocol: Coordinating Agent Populations* —
Chopra, Sharma, Ahmad, Muscariello, Pandey, Raskar (MIT Media Lab,
Project Iceberg, Cisco). October 2025.
- PDF: https://iceberg.mit.edu/protocol.pdf
- arXiv: https://arxiv.org/abs/2510.16572 · HTML mirror: https://arxiv.org/html/2510.16572v1
- Reference SDK: https://github.com/AgentTorch/rep
- Retrieved 2026-05-02 from the arXiv HTML mirror because the PDF
  served from `iceberg.mit.edu/protocol.pdf` only returns compressed
  binary streams; `iceberg.mit.edu/protocol.html` is 404.

**What REP actually is.** A coordination protocol that sits *above*
agent-messaging substrates (A2A, ACP, SLIM). The premise: most
multi-agent stacks emphasise *communication* over *coordination*, so
populations of individually-smart LLM agents land on poor group
outcomes. REP fixes this by having every agent broadcast not just a
**decision** but also a **sensitivity** — a lightweight signal
(usually natural-language text) describing how that decision would
change if key environment variables shifted. Sensitivities propagate
through the local neighbour graph, "rippling" until the population
aligns. The paper formalises a required **message schema**, leaves
the **aggregation function φ** explicitly optional and pluggable, and
reports 41–100% improvement over A2A on Beer Game / Movie Scheduling /
Fishbanks benchmarks.

**The core loop.** Synchronous rounds (paper uses 20). Each round, each
agent i:
  1. **Receives** `{(d_j, s_j)}` from neighbours j ∈ N_i.
  2. **Generates** its own decision `d_i` and sensitivity `s_i` via
     internal policy π_i (LLM or rule-based).
  3. **Aggregates** neighbour sensitivities into a coordination variable
     `θ_i` via φ.
  4. **(Optional) consensus** via deterministic rules (e.g. coordinate-
     wise median, or an LLM-judge pass).

Termination is **domain-dependent** — fixed round budget, θ-stability,
or a consensus threshold (e.g. 70% agreement). The paper provides no
closed-form stopping theorem; convergence is empirical.

**Key constraint we must respect.** REP "assumes cooperative,
non-malicious agents and synchronous interactions, which simplifies
reasoning but limits applicability to fully open, decentralized
networks." Byzantine-robust + asynchronous extensions are listed as
future work. Our worker pool is cooperative + synchronous-per-round
already, so we're inside the spec's safe envelope.

### How our codebase maps to the spec

We implement REP with a few Morpheus-Wire extensions. Names matter —
future agents reading our code should know which terms come from the
MIT paper and which we coined.

| Module | Status |
|---|---|
| `graph/coordinator.py` | **On-spec.** Phase 2 prose coordination helpers. `ProseDecision` + `ProseSensitivity` map directly to MIT's `(d_i, s_i)` message schema; `run_pipeline.py` owns worker fan-out. |
| `graph/schema_keeper_sensitivities.py` | **On-spec extension.** Schema keepers are deterministic agents whose π is rule-based and whose sensitivity is an invariant violation. The MIT spec permits non-LLM agents; the **name** "schema keeper" is ours, not MIT's. |
| `graph/prose_schema_counterwave.py` | **Naming drift.** "Counter-wave" is not in the MIT paper. REP has rounds + sensitivities, no wave/counter-wave duality. The implementation is fine engineering but the name implies authority it does not have. Treat as a Morpheus-Wire-specific class of deterministic sensitivity emitter. |
| `graph/guiding_agents.py` | **Naming drift.** Functionally these are content-aware sensitivity emitters that diff seed-expectation vs. current graph state — perfectly valid REP agents. The name "guiding agent" is ours. Future rename candidate: `content_sensitivity_agents.py`. |

**Net.** Our coordinator is on-spec. Our surrounding agents are useful
and inside the spec's permitted policy types — they just wear borrowed
labels. We are NOT off-spec; we are extended-and-mislabelled. When
explaining REP to a new agent or contributor, attribute the **core
loop, message schema, and round-based aggregation** to MIT, and flag
**schema-keepers / counter-waves / guiding-agents** as our additions.

### Model assignment — codified, repo-wide

The MIT spec leaves φ pluggable; we pin two models with strict
non-overlapping roles for **every REP loop in this codebase**.

**`grok-4-1-fast-reasoning` — primary model for ALL REP operations
EXCEPT the judge.** This is the writer/specialist/sensitivity-emitter
seat. Every parallel writer, every content-aware sensitivity agent,
every per-axis specialist (world, cast, scenes, frames, prose, frame
enricher) runs on `grok-4-1-fast-reasoning`. Its strengths — parallel
JSON-schema-strict output, low latency, low cost, ~256k context —
match exactly what the REP swarm needs at scale, and pinning a single
writer model keeps the round-by-round comparison apples-to-apples
inside the loop.

**`grok-4.20-multi-agent-0309` — judge ONLY.** φ = one pass per round
acting as the LLM-judge across the round's collected sensitivities.
This is the *only* place in any REP loop that grok-4.20 should appear.
Rationale:

- The multi-agent variants of grok-4.20 are designed for exactly this
  arbitration role — surveying parallel agent outputs and emitting a
  reconciled decision with a justification.
- Pinning `0309` (not the floating `multi-agent` alias) keeps the
  judge call replay-deterministic and shows up as a distinct line in
  cost tracking.
- Putting grok-4.20 in a writer seat overpays the call; putting
  grok-4-1-fast in the judge seat under-serves the arbitration. The
  separation is load-bearing.

**Cost tracking.** The existing pricing table tags both models
distinctly:
- `xai/grok-4-1-fast-reasoning` at $0.20/$0.50/M input/output tokens
- `xai/grok-4.20-multi-agent-0309` at $2.0/$6.0/M input/output tokens

Resolution-tier metadata is stamped on every Replicate row already; we
should add a `rep_role` metadata field (`"writer"` / `"judge"`) to
xAI rows so Team Console can split REP spend by role too.

**Override path.** If a future workload needs a different model in
either seat, set it via env (`MORPHEUSWIRE_REP_WRITER_MODEL` /
`MORPHEUSWIRE_REP_JUDGE_MODEL`) — but do not bake alternates into
module code. The defaults above are the standing repo-wide
convention.

### Implications for Phase 1 outline redesign

**Goal of the redesign — narrow and specific.** This is not "make
outlines better" in the abstract. The REP loop in Phase 1 exists to
**keep story alignment + fine detail consistent across all axes of
the skeleton in a single pass**, so continuity errors get caught and
healed *before* the outline is handed to Phase 2. Today's single-agent
`creative_coordinator` writes the outline once, top-to-bottom, and any
contradiction it commits (a cast member's age changing between scene 1
and scene 4, a prop appearing without an introduction, a location's
time-of-day flipping mid-act) survives into Phase 2 and downstream.
Phase 2 prose REP can mask some of these, but it cannot retro-fix
contradictions baked into the skeleton's tags.

REP applied at Phase 1 is the right surgical fix: parallel writers
each emit a section, neighbours read each other's sensitivities every
round, and the φ judge reconciles cross-section contradictions in one
coordinated arbitration. The win is **continuity-error healing in one
pass**, not faster generation.

The MIT spec licenses replacing single-agent `creative_coordinator`
with N parallel writer-agents (one per outline axis: world, cast,
scenes, frame seeds), each emitting `(d_i, s_i)` per round, neighbours
defined by the cross-axis dependency graph (cast neighbours world,
scenes neighbour both, etc.).

For any candidate architecture (A/B/C/D from the prior planning
memo), the MIT-compliant minimum specification must name:

  1. The **agent set** + neighbour graph topology
  2. The **message schema** — decision + sensitivity per round
  3. The **aggregation function φ** — defaulted to a grok-4.20-multi-
     agent-0309 judge pass per the section above
  4. The **termination criterion** — fixed rounds, θ-stability, or a
     consensus threshold
  5. Which Morpheus-Wire extensions ride alongside (schema-keepers,
     content-aware sensitivities) and what role they play

With `grok-4-1-fast-reasoning` as the writer policy and grok-4.20-multi-
agent-0309 as φ, the natural fit is **3–5 parallel writers, 5–10
rounds, textual sensitivities, LLM-judge aggregation per round**.
Diminishing returns past ~4 reconcile rounds and ~3 parallel writers
per axis-cluster.

### Direct quotes from the source (for verification)

> "agents share not only their decisions but also lightweight
> sensitivities — signals expressing how their choices would change
> if key environmental variables shifted."

> "These sensitivities ripple through local networks, enabling groups
> to align faster and more stably than with agent-centric
> communication alone."

> "We formalize REP's protocol specification, separating required
> message schemas from optional aggregation rules."

> "Agents think: Each agent uses its internal reasoning (LLM or
> rule-based) to decide on domain actions and generate sensitivities."

> "REP improves coordination accuracy and efficiency over A2A by 41 to
> 100%, while flexibly handling multimodal sensitivity signals from
> LLMs."
