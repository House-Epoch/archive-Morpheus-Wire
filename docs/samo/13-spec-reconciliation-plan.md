---
permalink: luna-portal/repos/morpheus-media/docs/samo/13-spec-reconciliation-plan
title: 13-spec-reconciliation-plan
type: note
---

# 13 · Figma specification reconciliation plan

Added at Nik's request on 2026-10-21 after the full-board comparison. This is a tracked documentation backlog; adding an item does not mark it implemented or accepted.

## Scope and evidence

Source: [Story House → Story Atom + Morpheus Master Plan](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=141-884). All 39 sections are approved scope, irrespective of proposed/pending/status labels. Explicit newer decisions supersede earlier alternatives.

Comparison snapshots:
- Story Atom: `samo_build_sa1@7daa83ce17c476923e1b1dbf39bd0765e1af859b`.
- Morpheus: `samo_build_mw1@83d73be9a99d84e2d70b49838d70aa1565026f98`.
- Default branches inspected: Story Atom `a11b5d78`; Morpheus `53d2e960`.
- 34 plan/spec files compared; 16 shared files identical across build refs.
- Live page: 1,163 text-bearing elements, 424 connectors. File 12 contains 1,153 normalized text elements and 421 matching connector endpoint/label records. Counts establish preservation, not semantic completeness or runtime readiness.
- Hub evidence: `research/story-atom/story-atom-20261021-figma-spec-parity.md`; report `20261021_story-atom_codex_Reports_figma-spec-comparison.html`.

## Work packages

All items below are OPEN. Owners name responsible roles, not dispatched agents. Each completion must cite changed files, commit and comparison evidence in both repositories.

### F01 · Put the complete plan on the intended default branches
- [ ] Owner: both repository maintainers.
- At the audit pins, Story Atom main lacks the master/build/shared-contract and docs/samo corpus; Morpheus main has older root specs but no docs/samo.
- Plan a documentation-only integration that brings the resolved corpus to the intended default branches without merging unrelated runtime work.
- Done when: default-branch readers reach the complete current plan in each repo; shared documents match; changed paths prove the integration's scope. Keep runtime deployment acceptance separate.

### F02 · Establish one authority chain
- [ ] Owner: Story Atom specification maintainer, mirrored by Morpheus.
- Replace competing authority claims in README and root build documents with an explicit current-plan → resolved contract/spec → historical archive chain.
- Reconcile the Story Atom README's older hierarchy with the board: 40 kinds; Space at L1; Ambience and Wardrobe at L6; Action supersedes Movement.
- Done when: a new reader gets the same hierarchy and precedence from README, MASTER_PLAN, build specs and docs/samo; obsolete documents are clearly historical.
- Board: [Level DAG](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=231-3006).

### F03 · Reconcile the connector architecture in place
- [ ] Owner: both spec maintainers; gateway maintainer reviews the seam.
- Final board target: TWO public connectors, Story Atom and Morpheus, served by their own repos/services. Web-home is sign-in/gateway/OAuth surface, not an MCP router. Private service handoffs remain.
- Update MASTER_PLAN §9, DEPLOYMENT_PLAN, build-spec deployment sections, samo/07 and the numbered endpoint in samo/08. Do not rely only on a superseding banner above the opposite target.
- Done when: target topology and build steps everywhere describe two connectors and one shared sign-in.
- Board: [Final connector decision](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=245-2182).

### F04 · Reconcile project/user ownership and shared auth
- [ ] Owner: Story Atom contract maintainer + Morpheus/gateway maintainers.
- Story Atom owns projects, users and shared-token issuance; Morpheus verifies that token and keys operational records to Story Atom IDs. Widgets call Story Atom; it hands media jobs to Morpheus.
- Remove the obsolete sa_* → mwcp_projects ownership direction from deployment/build specs and samo/07. Distinguish gateway OAuth presentation, Story Atom issuance and Morpheus verification.
- Done when: schema ownership, service auth and widget handoffs agree across all normative documents.
- Board: [Gateway/token](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=245-2146), [data ownership](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=245-2162).

### F05 · Unify IDs and forms
- [ ] Owner: shared-contract maintainer in both repos.
- Code builds full-word lowercase snake_case IDs: character_<name>, wardrobe_<name>, location_<name>, prop_<name>, workspace_<name>, time_point_0001.
- Replace abbreviated cast_NNNN, ward_NNNN, loc_NNNN, ws_NNNN, chr_NNNN in current root contracts/examples. Preserve historical text as history.
- Done when: every current form/example uses the canonical scheme and says the agent supplies text while code builds IDs.
- Board: [Node forms](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=228-2908).

### F06 · Synchronize model routes
- [ ] Owner: Morpheus route/spec maintainer; shared docs mirrored.
- Board decision: Seedream 5 Flash for text-only base cast turnarounds and prop grids; Nano Banana 2.1 for edits and multi-ingredient images; GPT Image 2.5 for comic pages. Keep native free style trial distinct from paid provider jobs.
- Reconcile MORPHEUS_WIRE_SPEC §F and other normative route tables with samo/04 and explicit board decisions; identify historical routes rather than silently treating them as current.
- Done when: the authored route tables agree, including model, input order, ratio, fallback and cost-estimate role.
- Board: [Model routes](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=255-9005).

### F07 · Remove superseded financial instructions from the active plan
- [ ] Owner: both spec maintainers.
- Final rules: no credit ledger, budget ceiling or savings banner; show only the route-table estimate at approval.
- Reconcile root master/contract/build specs and active editor/flag instructions. Preserve archived wording with explicit historical status; do not let a frozen prompt reintroduce removed behavior.
- Done when: normative instructions contain no ceiling_hit flow, hard budget stop, credit ledger or savings banner; historical mentions are clearly excluded.
- Board: [Rules 5 and 12](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=227-2917).

### F08 · Unify tagged/clean storage rules
- [ ] Owner: Morpheus media/spec maintainer + Story Atom media-link maintainer.
- Final rule 18: store BOTH copies linked to the same node; generation receives the tagged copy; the person sees/downloads the clean copy.
- Reconcile the correct samo/04 header with its contradictory originals-only tail and old build-spec wording.
- Done when: storage, generation-input and display/download policies have one consistent meaning.
- Board: [Rule 18](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=227-2917).

### F09 · Carry final DAG and validator refinements into every spec
- [ ] Owner: Story Atom schema/contract maintainer.
- born_from may remain pending through extraction/cleanup; enforce completeness after living stage. Preserve required temporal links, source-supported facts and explicit kind rules.
- Reconcile root 14-rule contract/older forms with board rules 15–18 and the final 40-kind list. Correct the 39-kind row in samo/09.
- Done when: schema list, stage timing and validator contract agree; the two source ambiguities below are explicitly resolved or documented as distinct relations.
- Board: [Rules](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=227-2917), [DAG](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=231-3006).

### F10 · Separate graph concurrency from media supersession
- [ ] Owner: shared-contract and Morpheus job-spec maintainers.
- Graph nodes: first write wins against node version; stale-version loser rejects and flags.
- Media jobs: newest request wins; cancel an older queued job; an already-running job finishes into version history.
- Replace root no-cancel wording and the contradictory opening of samo/01 rule 14 with the already-recorded resolved distinction.
- Done when: queued, running and graph-write cases are unambiguous and identical in both contracts.
- Board: [Rules 13–14](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=227-2917).

### F11 · Make the condensed master cover the full approved workflow
- [ ] Owner: both master-plan maintainers.
- Add or explicitly trace: upload-to-text conversion; conversational GATHER PROJECT COVER after style confirmation; promotion/reuse of chosen exploratory references; one-location-per-board splitting with sublocations retained; Whisper dialogue check plus one approval-covered automatic extension; Story Atom-down finish/hold/no-new-work/reconnect behavior.
- Preserve source → extract → cleanup → L5 → living → rehydrate stages and workspace-scoped production, without turning cover exploration into a hard fixed chain.
- Done when: each requirement has an explicit master-plan step or controlling detailed link and is not lost through compression.
- Board: [Cover](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=261-9203), [board/dialogue rules](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=227-2917), [outage behavior](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=245-2174).

### F12 · Reconcile acceptance and port-before-delete order
- [ ] Owner: both spec maintainers + acceptance/release maintainer.
- Document the board's proof order: ChatGPT with both connectors → widgets → Claude OAuth/API-key fallback → mobile. Include the test-project reset and graph/flags consistency checks.
- Remove obsolete savings acceptance. Port the proven background-run pattern BEFORE deleting pregraph-test; make the numbered build steps reflect that order.
- Done when: root acceptance, samo/01, deployment steps and samo/08 give the same sequence. Recording this task does not execute tests, delete resources or authorize paid generation.
- Board: [Host proof order](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=263-9265), [acceptance/reset](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=228-2932), [port order](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=245-2174).

### F13 · Refresh the exact archive and preserve graph identity
- [ ] Owner: board-export/spec maintainer; mirror in both repos.
- Add the missing short Green Oct 19 header and nine-element build tracker (SA-1, MW-1, SA-2, HG-1, SDK-1, OPS-1, PROOF-1, legend and blocker).
- Preserve the two omitted semantic connectors: NODE FORMS + VALIDATOR → LIVING STAGE/REHYDRATE; WARDROBE NODES → LIVING STAGE/REHYDRATE. Account separately for the page-to-section connector with no semantic label.
- Export stable node/connector IDs and untruncated endpoints. File 12 currently records 60-character endpoint labels and cannot alone prove exact graph topology.
- Done when: refreshed live text/connector inventories reconcile with the archive; explain historical tracker status without treating it as current execution evidence. Keep verbatim source and resolved rules separate.
- Board: [Build tracker](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=278-9226), [forms box](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=230-2994), [wardrobe box](https://www.figma.com/board/BKy3xQMQcZ7bjM9f197yai/Story-House?node-id=230-2998).

## Source ambiguities: do not silently guess

- [ ] A01: board says no same-level parents, but explicitly draws Culture → World, Existence → World, Advancements → World and Events → World within L3. State whether the explicit allowed-edge table is an exception or revise the blanket rule. Keep the unresolved issue visible until a decision is recorded.
- [ ] A02: Time of Day is tied to Setting in prose but has Time of Day → Time in the explicit DAG. Distinguish contextual association from born_from, or record the chosen parent relation.

These are source ambiguities, not requirements lost by the archive. Resolve only the missing decision; already-approved board scope does not need reapproval.

## Later amendments: preserve and trace

- [ ] M01: record the dated 2026-10-20 saved-wave chat/voice approval revision as a later amendment to widget-only board wording. Preserve its exact contextual presentation/confirmation safeguards; do not revert it merely to match the older board.
- [ ] M02: cross-reference the dated native-media SDK handoff and semantic-repair additions in the v0.3 contract. Distinguish later additions from omissions.

## Execution order and closeout

1. Resolve the authority chain (F02) and record A01/A02 and M01/M02.
2. Reconcile contracts/schema/ownership (F04/F05/F09/F10), topology (F03), routes/storage/costs (F06/F07/F08).
3. Complete the condensed workflow and acceptance plan (F11/F12); refresh exact archive (F13).
4. Repeat the 39-section / 26-family comparison, check Markdown links and verify identical shared files.
5. Integrate documentation onto intended default branches (F01) through scoped reviewed changes; do not merge unrelated runtime work.

Definition of done: F01–F13 checked with evidence, A01/A02 resolved explicitly, M01/M02 traced, no contradictory current instructions, both repos synchronized, complete current plan reachable from their intended default branches. Documentation parity does not mark implementation, deployment or paid-media acceptance complete.