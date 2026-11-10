// The canonical operator flow, as text. It is the first thing an outside host reads: the initialize instructions start with it,
// and AGENTS.md and the workflow orchestrator skill carry the identical block (tests/instruction-contract.test.js compares them).
// It is a recommended default, not a rule. Text only: this module changes no behavior. Tool names are the ones this server lists.
export const OPERATOR_FLOW = `RECOMMENDED FLOW (a default, not a rule; the agent decides)
Steps may run in any order; out-of-order steps return warnings[] and readiness, not refusals. Hard stops: the person's go-ahead, safety, idempotency, output and file-type checks, unknown ids. No price blocks; known costs are information. Prompt routes take prompt_override and prompt_append; the final prompt returns before spend.
0. STORY AND ARRANGE: the person confirms the story; then workspace and boards.
1. STYLE REFERENCE: one Z-Image picture with a STYLE REFERENCE ONLY banner; the person confirms.
2. COVER: made via Story Atom; the person picks one.
3. CAST IMAGES: explore_image, a references wave, or generate_all for missing pictures.
4. STORYBOARDS: a storyboards wave, board by board; review, keep the good frames, approve_storyboard.
5. DIRECTOR BOARD: composed from kept frames; show it with its video prompt.
6. CLIPS: a Seedance output wave from the director board and references.
7. ASSEMBLY: assemble_workspace for the kept clips.
REVIEW ASSIST (automatic, advisory; do it without being asked): check each result against its verbatim text, sheets, continuity and final_prompt; propose keep or redo with a note. The person decides: never auto-keep, never redo or spend on your own.
RULES
- Provider is optional.
- Approval: request_wave_approval freezes the list; the person approves in chat (story_atom_approval present, then confirm) or delegates it. A preview or unclear yes never approves.
- Show every picture, board, clip and final prompt with its link.
- Text only; host-native images are for exploration only.`;
