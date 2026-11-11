// The canonical operator flow, as text. It is the first thing an outside host reads: the initialize instructions start with it,
// and AGENTS.md and the workflow orchestrator skill carry the identical block (tests/instruction-contract.test.js compares them).
// It is a recommended default, not a rule. Text only: this module changes no behavior. Tool names are the ones this server lists.
export const OPERATOR_FLOW = `RECOMMENDED FLOW (a default, not a rule; the agent decides)
Steps may run in any order; out-of-order steps return warnings[] and readiness, not refusals. Hard stops: safety, idempotency, output and file-type checks, unknown ids. Nothing waits on a price; a known cost is information. Prompt routes take prompt_override and prompt_append; the final prompt returns first.
0. STORY AND ARRANGE: the person confirms the story; then workspace and boards of 1 to 6 frames.
1. STYLE REFERENCE: one Z-Image picture with a STYLE REFERENCE ONLY banner; the person confirms.
2. COVER: made via Story Atom; the person picks one.
3. CAST IMAGES: explore_image, a references wave, or generate_all for missing pictures.
4. STORYBOARDS: one frame at a time, each carrying the last kept frame; review, then approve_storyboard.
5. DIRECTOR BOARD: composed from kept frames; show it with its video prompt.
6. CLIPS: one Seedance clip per board.
7. ASSEMBLY: start_assembly, then read_assembly until the cut is ready.
REVIEW ASSIST (automatic, advisory; do it without being asked): check each result against its verbatim text, sheets, continuity and final_prompt; propose keep or redo with a note. The person decides: never auto-keep or redo on your own.
RULES
- Provider: left out, the account's selected one, else the Morpheus Wallet; the person may name one.
- Waves: request_wave_approval freezes one; story_atom_approval approve starts it (your call or the person's yes in words).
- Show every picture, board, clip and final prompt with its link.
- Text only; host-native images are for exploration only.`;
