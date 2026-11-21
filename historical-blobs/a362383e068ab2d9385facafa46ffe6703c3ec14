# Morpheus editor source audit

**Status:** bounded source inspection, not implementation authority or runtime verification.

**Inspected repository:** `House-Epoch/morpheus-wire`.
**Pinned revision:** `2c37d69b6db320d2694565d0a636e030e44788c6`.
**Initial Suite review base:** `434f429f6817a1d8c78e17d78866abfda38a2f76` in `House-Epoch/lucid-suite`.

## User requirement being investigated

The continued voice/SRT discussion describes Morpheus Wire as a full editable video editor with one comprehensive media agent, AI generation and API/tool operations. The Suite is greenfield and local-first. This inspection identifies prior evidence worth considering; legacy coverage does not limit the new product's scope.

## Files actually read

| Source | Exact blob / scope | Supported observation |
|---|---|---|
| [README.md](https://github.com/House-Epoch/morpheus-wire/blob/2c37d69b6db320d2694565d0a636e030e44788c6/README.md) | `bed9334dff029995dc43be076c3b201216a8fe1d`; lines 1-210 | The repository describes a web studio and generation pipeline producing images, video clips and MP4 exports. It describes React/Vite, Python services and a hosted persistence architecture. This is a repository description, not a fresh deployment verification. |
| [ADR-008 Timeline player is an editor transport.md](https://github.com/House-Epoch/morpheus-wire/blob/2c37d69b6db320d2694565d0a636e030e44788c6/docs/04-decisions/ADR-008%20Timeline%20player%20is%20an%20editor%20transport.md) | `1f30bb4cc91642383ea3c2fa189d7e8683b4036a`; full file | The September 3 decision documents shared playback preferences, previous/play-pause/next controls, sequence scrubber, keyboard controls, shared pure playback decisions, truthful blocked-autoplay status and resume behavior. It describes unit testing; those tests were not run in this inspection. |
| [pipeline/agent/context/read_timeline_state.py](https://github.com/House-Epoch/morpheus-wire/blob/2c37d69b6db320d2694565d0a636e030e44788c6/pipeline/agent/context/read_timeline_state.py) | `f8ae1dc419b9c972164f9a50edebf34479b23bbf`; full file | The reader calls `build_workspace_snapshot`, extracts `timelineFrames`, and returns a ContextSnapshot with frames and frame count. This supports a shared Studio/agent timeline read path in this code, not exact-revision, persistence or mutation conformance to the new Suite. |

Search results also located timeline routes/helpers, workspace timeline code and a timeline-player test file. These were not fully inspected and are not counted as verified behavior.

## Reuse assessment

- Shared timeline reading: candidate EXTRACT/MIGRATE after revision, visibility and authority contract comparison.
- Documented transport behavior: candidate behavior to preserve and verify against the Suite preview contract. Its implementation and tests require inspection before reuse is classified as proven.
- Existing hosted web/runtime architecture: lineage evidence only; not an instruction to replace the Suite's local authoritative project store.

## Explicit limits

This pass does not establish a complete multitrack editor, comprehensive clip-editing commands, end-to-end persistence, undo/redo, audio/effect features, export fidelity, single-agent control completeness, or passing runtime tests. It did not inspect all Morpheus files, Story Atom, Lucid Lines or the full Roll Ignition engine. It made no changes in the Morpheus repository and ran no provider jobs.

## Current Suite authority and reconciliation

During this inspection, the PR advanced with LS-DEC-0036 and the [Morpheus editor and unified media agent review](../contracts/morpheus-editor-agent-review.md), introduced in commit `2b14270bac0bbde5df323d2eaa4efd694bcdc21d`. That existing packet is the editor review document; this source audit does not create a parallel editor contract or approval register. The [build-readiness review](../verification/build-readiness-review.md) remains the wider inspection/discussion agenda.

Requirements in the editor packet which exceed the evidence above are proposed greenfield design obligations, not recovered implementation facts. Field-level schema, writer/transaction, tool catalog, interaction, timing, concurrency, retry/recovery and acceptance closure remain subject to the existing implementation freeze gate.
