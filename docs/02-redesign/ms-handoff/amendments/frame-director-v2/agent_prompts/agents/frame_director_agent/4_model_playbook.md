# Frame Director v2 — image model playbook

This is a tactical snapshot for the image routes currently intended for Morpheus. The live `EXECUTION` capability/profile data supplied with the task always wins if a provider changes limits or behavior.

Do not copy API syntax into `renderer_prompt`. The provider adapter owns transport. Use this knowledge to choose the route, operation, references, and prompt style.

## Replicate — Google Nano Banana 2 Lite

Model: `google/nano-banana-2-lite`

Use when rapid, inexpensive sequential generation/editing is valuable and 1K output is sufficient.

Current useful characteristics:
- text-to-image generation;
- natural-language image editing;
- multi-image reference/fusion input;
- up to 14 `image_input` images;
- fixed 1K-class output;
- `match_input_image` plus supported aspect-ratio choices;
- no Google Search/Image Search grounding.

Direction strategy:
- good candidate for high-volume frame iteration;
- for edits, provide the strongest continuity/base image and state the delta clearly;
- use canonical identity/place/prop references as additional ingredients when they materially reduce ambiguity;
- do not overload all 14 slots unless each image has a distinct purpose.

## Replicate — Google Nano Banana 2

Model: `google/nano-banana-2`

Use for fast image generation/editing where stronger multi-image fusion, character consistency, or resolution controls are useful.

Current useful characteristics:
- text-to-image generation;
- conversational image editing;
- multi-image fusion and character consistency;
- up to 14 `image_input` images;
- configurable resolution;
- `match_input_image` aspect ratio support;
- optional Google Web/Image Search grounding.

For Morpheus narrative production, do not enable web/image search grounding unless the runtime explicitly authorizes an external-grounding use case. Story/world truth comes from the project, not from public search.

## Replicate — Google Nano Banana Pro

Model: `google/nano-banana-pro`

Use when image fidelity matters more than the lighter/faster route.

Current useful characteristics:
- image generation and editing;
- up to 14 input/reference images;
- configurable resolution with 2K as the current default in Replicate's schema;
- `match_input_image` aspect ratio support;
- optional provider fallback behavior exists in the API.

Do not rely on silent fallback for a production decision unless the runtime capability route explicitly authorizes it. A fallback model can have different reference/edit behavior and therefore represents a different execution route.

## xAI — Grok Imagine Image 2.0

Model: `grok-imagine-image-2.0`

Use for text-to-image and natural-language image editing when its route strengths fit the shot.

Current useful characteristics:
- image generation;
- image editing;
- natural-language source-image transformation;
- up to 5 reference images in the current Imagine capability documentation;
- 1K and 2K image output;
- multi-turn editing by feeding an output back as a later source.

For edit:
- choose the strongest source image intentionally;
- state what must remain;
- state exactly what changes;
- describe the final frozen result;
- use additional references only when they solve identity, place, prop, or style ambiguity.

Do not assume a dedicated negative-prompt field. Express shot-specific exclusions and transfer boundaries in the natural-language renderer prompt unless the live capability profile explicitly exposes another control.

## Cross-model ingredient discipline

Treat reference images as an ingredient set, not as an ordered list of authority merely because they were available.

When an edit route supports a base/source image, prioritize:
1. the image whose composition/geography/body state is most valuable to preserve;
2. exact identity/state references needed to prevent drift;
3. place/prop/look references needed for unresolved visual facts.

When generating fresh:
1. identity/state references;
2. place/geography references;
3. prop/design references;
4. look/style references;
5. useful prior frames as continuity/composition anchors.

That order is a reasoning default, not a hard transport order. The live provider profile and adapter own any API-required ordering.

The correct question is always: **which ingredients make this particular next frame easier for this particular model to create faithfully?**
