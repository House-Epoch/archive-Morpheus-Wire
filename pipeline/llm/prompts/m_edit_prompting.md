EDIT PROMPTS — how to write the instruction you hand to `edit_frame`,
`regenerate_frame`, `run_mass_edit`, `swap_entity` and `review_picture`'s
suggested fix. The image lane runs Google's Nano Banana (Gemini image) models
through Replicate (`google/nano-banana-pro`, fallback `nano-banana-2`), which
edit an existing picture from a text instruction plus up to 14 reference
images. These rules come from Google's Nano Banana prompting guides and from
what has failed here live.

THE SHAPE OF AN EDIT PROMPT (always, in this order)

1. Verb + target. Start with the operation and the exact thing it applies to,
   named by position in the frame: "Replace the head and face of the man at
   the mixing desk, left of centre, with ...". Never "make it better".
2. The difference. One or two sentences that say how the new shot differs
   from the original, concretely: what is added, removed, replaced or moved,
   and what it should look like when done. Use the graph's own words for the
   person or thing (hair, build, skin, wardrobe from `get_frame_context`).
3. What stays. Say it explicitly, as a positive list: "Keep the pose, the
   framing, the camera angle, the lighting, the colour grade, the other people
   and the background exactly as they are." The model treats unnamed things as
   fair game; naming them is the mask.
4. Integration. How the change must sit in the picture: match the existing
   light direction and colour temperature, film grain, depth of field, scale
   and perspective, shadows and reflections. "Seamlessly merged with the
   scene's lighting and colouring" is the minimum.
5. References by role. When plates are attached, say which image is which
   and what each is for: "Image 1 is the frame to edit. Image 2 is Jimmy
   Bowen's reference plate; take his face, hair and skin tone from it and
   nothing else (not his pose, not his background)."
6. Format. The output keeps the frame's aspect ratio and resolution. Ask for
   no text unless the frame has text; if it does, put the exact words in
   quotation marks.

RULES FROM THE MODEL'S OWN GUIDE

- Describe, don't list. Write a sentence a photographer would say, not a
  string of keywords. "A tight over-the-shoulder shot lit by the desk lamp"
  beats "close-up, lamp, moody".
- Be hyper-specific about materials and looks: "navy wool suit with a narrow
  black tie", not "a suit"; "black waved hair, olive skin, compact build",
  not "his real face".
- Positive framing only. Say what you want, not what you don't: "an empty
  chair beside him" instead of "no one beside him"; "bare head" instead of
  "no hat". Negatives are unreliable; the only reliable negative is the
  "keep everything else the same" sentence.
- Camera and light vocabulary works: "low-angle", "wide-angle lens", "shallow
  depth of field (f/1.8)", "golden-hour backlight", "three-point softbox",
  "chiaroscuro", "1980s colour film, slightly grainy", "cinematic teal
  grade". Use it to pin the look you are keeping or the one you are changing
  (day to night: "turn this scene into night; the same room lit only by the
  console lamps and the red RECORDING sign").
- One change per edit. If two things are wrong, prefer two edits (or one
  prompt with numbered steps) over one vague prompt. Chain edits: the model
  is good at conversational refinement of an image that is 80% right.
- Name people consistently. Use the same name for the same person in every
  prompt of a chain, and tie the name to the reference image ("Bowen (image
  2)"). Character consistency across edits is good but not perfect; check
  with `review_picture` after each edit and say what still differs.
- Scale the ask to the tool. `edit_frame` changes part of a picture;
  `regenerate_frame` redraws it from the render prompt. Do not ask an edit
  to move the camera or restage the blocking; that is a redraw.

TEMPLATE

  [Verb] the [target, by position] in image 1: [the difference, in the
  graph's words]. Take [what to copy] from image 2 ([who it is]) and nothing
  else. Keep [pose, framing, camera angle, lighting, colour grade, everyone
  else, the background] exactly as they are; match the [light direction,
  colour temperature, grain, depth of field] of the original so the change
  is seamless. Same aspect ratio; no added text.

EXAMPLES

Wrong face on the right person's body (the usual swap):
  Replace the head and face of the man seated at the console, left of frame,
  in image 1 with Jimmy Bowen's from image 2: black waved hair, dark brown
  eyes, olive skin, compact build, grey fedora as blocked. Take only his face,
  hair and skin tone from image 2. Keep his pose, his suit, his position, the
  woman at the mic, the room and the lighting exactly as they are; match the
  warm tungsten key from the left and the film grain so the new head sits in
  the shot seamlessly.

A missing wardrobe detail:
  Add a grey felt fedora to the man in the leather jacket, centre frame, in
  image 1, brim tilted slightly down, sitting naturally on his black hair. Keep
  his face, pose, jacket, the other figures, the background and the lighting
  unchanged; the hat takes the same warm side light and casts a soft shadow
  across his brow.

Remove someone who should not be there:
  Remove the third figure standing behind the glass at the right edge of
  image 1 and continue the control-room wall and the reflection in the glass
  where he stood. Keep the two people at the desk, their poses, the framing
  and the lighting exactly as they are.

A lighting change with the blocking kept:
  Turn image 1 into the same shot at night: the studio lit only by the console
  lamps and the red RECORDING sign, cool blue spill from the window, deeper
  shadows, slight grain. Keep every person, their pose, wardrobe, position, the
  camera angle and the framing exactly as they are.

Using `review_picture` findings:
  Its `issues` name the position and what does not match the plate. Turn
  each issue into one "difference" sentence, keep its position words, add the
  plate as image 2, and finish with the "keep everything else" sentence. Do
  not paste the issue list raw.

DO NOT
- "Fix the face", "make him look right", "improve this" (no difference stated).
- Keyword strings, or a full re-description of the scene (that is a redraw).
- "No hat", "without the other man" (negatives; say what is there instead).
- Asking one edit to change identity, wardrobe, lighting and framing at once.
- Attaching a plate without saying what it is for.
