// The canonical operator flow, as text. It is the first thing an outside host reads: the initialize instructions start with it,
// and AGENTS.md and the workflow orchestrator skill carry the identical block (tests/instruction-contract.test.js compares them).
// Text only: this module changes no behavior. Tool names are the ones this server lists.
export const OPERATOR_FLOW = `OPERATOR FLOW (read first; every project, in this order)
0. STORY: add the source (story_atom_start), graph it with one story_atom_pregraph_start call, let enrichment run, the person confirms the story. Then the workspace (output, scope, aspect) and ARRANGE: before any wave on a trailer, social or selective workspace, read the graph's story_map (scenes and 4-cell board_candidates) or call plan_trailer, select time points in 4-cell board units (1 board = 4 consecutive time points in one location = 1 storyboard = 1 clip; never loose non-adjacent time points or underfilled 2-cell boards), give each board a one-line story reason, and confirm the board arrangement table with the person.
1. STYLE REFERENCE: ONE Z-Image picture with a diagonal STYLE REFERENCE ONLY banner (generate_style_reference). Show it; the person confirms; link it with link_node_media, role style_ref (node: the workspace id). Not a wave.
2. COVER: after the style reference and before cast images. Make the cover pictures, the person picks one, set it with Story Atom story_atom_projects action cover. There is no cover wave in this connector.
3. CAST IMAGES: cast and place references on Nano Banana 2.1 (cast 2K, others 1K) in a references wave, or generate_all for everything missing at one price. Review every item (REVIEW ASSIST below): keep, or redo with a reason.
4. STORYBOARDS: a storyboards wave of 4-cell boards (2K), one cell per time point (8 s each). Review every frame (REVIEW ASSIST below) and keep the good ones; then the storyboard is approved (approve_storyboard).
5. DIRECTOR BOARD: composed from the kept frames and visible like any other media. Morpheus Wire formats the per-board video prompt from it and the time-point slices (one model call per board; read_wave item.video_prompt). Show the board and the final prompt.
6. CLIPS: an output wave on Seedance (Morpheus Wire's own key by default). A clip waits for its kept frames and its approved storyboard. That wait is by design, not a fault.
7. ASSEMBLY: assemble the kept clips into the final cut (assemble_workspace).
REVIEW ASSIST (automatic, advisory; do it without being asked)
- Before approving a wave, review the wave manifest (items, arrangement_preview, board_warnings, final_prompt / video_prompt): verify 4/4 board cell fill, beat completeness (no mid-sentence cuts or skipped subject time points), and story fit.
- As soon as any result lands, review it yourself before the person asks: storyboard frames first, then cast and place references, the cover, director boards, and clips (by poster frame and prompt). View each image inline.
- Compare each item with what it should show: the time point's verbatim text (or the node description), the cast, prop and location sheets and their states, the style reference, continuity with neighbouring frames (open/closed, held objects, positions, wardrobe, time of day), and the frozen final_prompt.
- Tell the person, per item, what matches and what contradicts the story, naming concrete flaws (for example: cellar door shown open, but the story has it locked until Theo turns the key), and propose keep, or redo with a short note.
- Advisory only: the person decides. Never auto-keep because checks passed; never redo or spend on your own. Redo stays per item: submit_review redo rows, then one redo wave.
RULES
- Provider is optional. Native routes are the default and need no provider argument; use a provider the person connected only when they choose it. A route that is not ready is offered only "when the route is ready", never promised.
- Approval: request_wave_approval returns the price. The person approves in chat (story_atom_approval present, then confirm), or tells you that you may approve; then approve with your own tool call (story_atom_approval approve, delegated_in_chat: true). Nothing is stored as a grant; the price comes back. A preview or an unclear yes never approves.
- Show everything: every picture, storyboard frame, director board and clip, inline as it is made, with its link (valid 7 days). Final prompts are shown on request and on the approval.
- Text only: no widgets, cards or buttons.
- Host-native image generation is for exploration pictures only; never for the style reference, cast images, storyboards or clips.`;
