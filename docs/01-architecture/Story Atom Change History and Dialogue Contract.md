# Story Atom change history and dialogue contract

Reviewed 2026-10-09 (America/Phoenix). This records source-control history, not
deployment dates or proof that a remote service ran a given commit.

## Story Atom repository changes

Story Atom is the `story_atom` skill (`skills/story_atom/engine`), owned here; it started from `houseepoch/story-atom`.
At audit start it was checked out at `89f5281` with local changes. Author and
committer dates below match for the listed commits unless otherwise stated. This audit found these
dates with relevant Story Atom changes from 2026-09-09 through 2026-10-09:

| Date | Commit(s) | Change scope and contract effect |
|---|---|---|
| 2026-09-10 | `36de54a`, `4a3a4dd`, `18f87da`, `0bfb4ba` | Viewer changed to sequential assigned intervals, refused partial traces, and made `chr_` the story-time axis; downstream director context became revision-bound. Narrative coverage/runtime contract. |
| 2026-09-11 | `a4d7c06`, `c8a7f38`, `f730347`, `bd93638`, `c765aed`, `9a15103` | Validated source spans before extent-bearing writes; tightened sequential coverage, replay, look binding, assignment-owned identity and opt-in Director semantics. Source admission, production validation and director contracts. |
| 2026-09-12 | `84fbb57`, `0cba3ca`, `5dfacb8`, `457aa73`, `2157e4d` | Restored single-call authoring with bounded artifact recovery, compacted complete authorship, persisted semantic submission identity, and preserved accepted Viewer inputs across recovery. Dialogue prompts/runner and persistence/replay. |
| 2026-09-13 | `322d7db`, `e96a60e`, `d9438e1`, `7549871`, `cd73b64` | Added exact appearance resolution and overlap evidence; repaired chained appearance transitions; filtered list-form authored-by tags from required context. Context/validation, not source-grid normalization. |
| 2026-09-14 | `5f2b513`, `52b7f07` | Removed director-side locks on delegated clip duration/dialogue floor and aligned duration checks with ClipIntent. Director semantics. |
| 2026-09-15 | `77aad54` | Accepted Morpheus visual-catalog PDF as attached input. Visual input contract. |
| 2026-09-17 | `0fceb83` | Added explicit v2 policy composition for assignment-owned director fields. Director contract. |
| 2026-09-21 | `d2ef296` | Removed `has_more` and thematic `extent` from output contracts. General emit contract. This did not remove source-coordinate extents from source-owning agents. |
| 2026-09-22 | `6c753d1`, `1f00263` | Allowed director choice of visible variants after graph creation. Direction/video validation. |
| 2026-09-24 | `98ac152`, `71aeb9c`, `787a53c` | Added source-safe wardrobe handoff, aligned comic page edge spans with grid row labels, and closed comic page tiling emit/writer contract. Source-span consumer and production validation; no intake normalizer change. |
| 2026-10-03 | `33ad3c9` | Derived choreography source extents from unique request-bound quotes. A different source consumer was changed; it did not migrate the shared grid or establish dialogue `source_quote` as the canonical source store. |
| 2026-10-05 | `bf1434c` | Changed `dialogue_agent` from existing coordinate `extent` to model-emitted `source_quote`, explicitly to avoid coordinate hallucination. This altered the producer contract and made text quote matching the dialogue admission route. |
| 2026-10-05 | `89f5281` | Refined repeated source-quote dialogue resolution to follow reading order and ignore case. This preserved the quote-based architecture introduced earlier that day. |
| 2026-10-05 | `5e1b1e3`, `a432098`, `04808ac`, `1d4804f` | Nested sublocation parents/timeouts, fallback lane, candidate sandbox cleanup, and tests for cache/load-bearing changes. No dialogue source-authority change. |

No commits in that window changed the core intake normalization or persisted
grid representation. Existing `storyatom.intake` normalization and coordinate
parsing predate this window and remain the shared source authority. Source-span
admission was actively strengthened on Sep 11 and then used in several later
consumers.

## Morpheus adoption and pin history

These are Morpheus repository commits that changed its vendor gitlink or
consumer, not Story Atom upstream commits. Most recent relevant adoptions:

| Date | Morpheus commit | Adoption/change |
|---|---|---|
| 2026-09-10 | `44d7f668`, `0accc729`, `2d62362d`, `58b3956c`, `b7390196` | Pinned Viewer emit/runtime, incomplete-authoring classification, exact receipts/`chr_` clock, and director graph-cache integration. |
| 2026-09-11 | `725f5ab6`, `019e1806`, `6e56ce87`, `0f92ef47`, `7ae93e81` | Adopted source validation plus sequential coverage, look binding, assignment identity, and Director v2 semantics. |
| 2026-09-12 | `6e1e79c5`, `0673cf1d`, `c3cbfd02`, `029852d4`, `1de85158`, `8e2cabc7`, `a1a0936c` | Adopted source authority split, compact/recoverable authoring, stable submissions and bounded Viewer recovery. |
| 2026-09-13 to 2026-09-15 | `59203c50`, `878f1308`, `c5646c10`, `0e6d0a1b`, `70ba39e4`, `7ea6df50` | Adopted context filtering, appearance, clip-lock/duration and attached visual-catalog contracts. |
| 2026-09-21 | `89a7cc6c`, `db7c6102` | Pinned merged content-v2 contracts and removed `has_more`/thematic extent from model asks. |
| 2026-09-24 | `75a227c9`, `654fae4f`, `1266f3cb` | Pinned source-safe wardrobe/page-span work and classified extent refusals. |
| 2026-10-03 | `0483aaa0` | Pinned quote-anchored Outline producer and terminal retry authority; parent gitlink moved to `33ad3c9`. |
| 2026-10-05 | `45968cfe`, `3fd77170`, `953da7e1`, `eaf0e27c`, `33eaa1fa` | Initially pinned upstream dialogue quote change, ported it to Morpheus dialogue, updated submodule for tests/intake cleanup, then advanced gitlink to `89f5281`. |

At audit start the parent gitlink was `33ad3c9`, the vendor `HEAD` was
`89f5281`, and local `FETCH_HEAD` was `89f5281`. The dirty vendor tree included
pre-existing `config.py` and `llm/client.py` changes plus the local dialogue
repair. All were saved to `output/recovery/storyatom-presept-baseline/` before
checkout. The active vendor checkout now points at the pre-September baseline
below; the working-tree pin file agrees, while the parent gitlink is an
uncommitted local change. No commit or push was made.

## Contract diagnosis

The Oct 5 quote change was not an intake or normalization migration: it changed
the dialogue producer output and used quote matching to resolve source text.
Morpheus subsequently ported that producer choice to its own wrapper. The
existing coordinate parser, grid, and other extent consumers stayed in place.
That split created two source-resolution behaviors. ADR-015 now restores one
owner: shared intake produces the persisted grid, model returns `extent`, and
runtime derives canonical DLG text from that grid. DLGX remains a distinct
creative rewrite stage.

The superseded coordinate-restoration attempt is not accepted end-to-end. Two bounded
responses returned 463 and 412 proposals, with extensive bounds and quote
boundary refusals. A third request against the same 1,413-row source timed out
before a response; it wrote no new DLG records (`call_count=0`). No stronger
model fallback was used.

Read-only inspection of the current Store found 125 current `dlg_` nodes from
the earlier partial run. Their 125 source receipts match the persisted grid
digest, and their 125 `line` values exactly equal their receipt-addressed source
slices. That establishes byte-for-byte slice fidelity for those records only.
Only 37 of the 90 quote-bearing slices begin and end at quotation marks; 35
records contain no quote marks, and there are 30 adjacent source-order
inversions when sorted by `dlg_` ID. The current IDs extend to `dlg_0463` with
338 missing ordinals. A simple straight-quote scan finds 382 quoted spans in the
grid, but it is only a diagnostic heuristic, not a gold dialogue annotation.
These results show partial/misbounded coverage and attribution/order problems;
they do not establish a complete dialogue layer. The third retry added no new
evidence or nodes.

The runner artifact audit found that prompts were only written after the
provider returned. Local regression coverage now checks hash-versioned prompt
artifacts and that a timed-out fake request still leaves its exact prompt and
prefix. The focused unit suite passed 87 tests after this evidence-path change.
This test does not backfill missing historic prompt artifacts.

At Nik's direction, the recovery target changed to the latest Story Atom
upstream-history commit before 2026-09-01: `bdecc4c1b0d3ba942ab10fd7c2dc62d79372c149`,
Aug 30, “Send configured xAI service tier on requests.” Its dialogue contract
uses model-emitted `line` plus row-range `extent` and splits performable
utterances at fifteen words. That baseline is materially different from the
October coordinate-character contract and must be checked at the Morpheus
consumer boundary. The earlier dialogue repair is saved as a local patch and
is not applied to this baseline checkout. The snapshot contains current
vendor/root diffs and a full copy of the incomplete Last Fall project at
`output/recovery/storyatom-presept-baseline/`.
