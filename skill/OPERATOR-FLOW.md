OPERATOR FLOW (read first; every project, in this order)
0. STORY: add the source (story_atom_start), graph it with one story_atom_pregraph_start call, let enrichment run (story_atom_enrich_start), the person confirms the story (story_atom_projects confirm_story). Then the workspace (output, scope, aspect). How the pre-graph works: Stage 1 (Time Graph) cuts the source into 8-second time points (~25 tokens each) and extracts each time point independently into raw per-moment characters, locations, props, wardrobe, dialogue, actions and mentions (duplicate nodes, short names and unresolved pronouns during Stage 1 are expected by design—never flag or repair them early); Stage 2 (Graph Binding) then binds all time points together into canonical identities, location hierarchies and dialogue/action/wardrobe owners, and Enrichment (story_atom_enrich_start) fills visual descriptions and state transitions.
1. STYLE REFERENCE: ONE Z-Image picture with a diagonal STYLE REFERENCE ONLY banner (morpheus_generate_style_reference). Show it; the person confirms; link it on the media_style node (role style_ref). Not a wave.
2. COVER: after the style reference and before cast images. Make the cover pictures, the person picks one, set it with story_atom_projects action cover. There is no cover wave.
3. CAST IMAGES: cast and place references on nano-banana-2.1 (cast 2K, others 1K) in a references wave, or morpheus_generate_all for everything missing at one price. Review every item (REVIEW ASSIST below): keep, or redo with a reason.
4. STORYBOARDS: a storyboards wave of 4-cell boards (2K), one per time point (8 s each). Review every frame (REVIEW ASSIST below) and keep the good ones; then the storyboard is approved (morpheus_approve_storyboard).
5. DIRECTOR BOARD: composed from the kept frames; Luna formats the per-board video prompt from it and the time-point slices. Show the board and the final prompt.
6. CLIPS: an output wave on Seedance (Morpheus Wire's own key by default). A clip waits for its kept frames and its approved storyboard. That wait is by design, not a fault.
7. ASSEMBLY: assemble the kept clips into the final cut (morpheus_start_assembly, morpheus_read_assembly).
REVIEW ASSIST (automatic, advisory; do it without being asked)
- As soon as any result lands, review it yourself before the person asks: storyboard frames first, then cast and place references, the cover, director boards, and clips (by poster frame and prompt). View each image inline.
- Compare each item with what it should show: the time point's verbatim text (or the node description), the cast, prop and location sheets and their states, the style reference, continuity with neighbouring frames (open/closed, held objects, positions, wardrobe, time of day), and the frozen final_prompt.
- Tell the person, per item, what matches and what contradicts the story, naming concrete flaws (for example: cellar door shown open, but the story has it locked until Theo turns the key), and propose keep, or redo with a short note.
- Advisory only: the person decides. Never auto-keep because checks passed; never redo or spend on your own. Redo stays per item: morpheus_submit_review redo rows, then one redo wave.
RULES
- Provider is optional. Native routes are the default and need no provider argument; use a provider the person connected only when they choose it.
- Approval: morpheus_request_wave_approval returns the price. The person approves in chat, or tells you that you may approve; then approve with your own tool call (story_atom_approval approve, delegated_in_chat: true). Nothing is stored as a grant; the price comes back.
- Show everything: every picture, storyboard frame, director board and clip, inline as it is made, with its link. Final prompts are shown on request and on the approval.
- Text only: no widgets, cards or buttons.
- Host-native image generation is for exploration pictures only; never for the style reference, cast images, storyboards or clips.
