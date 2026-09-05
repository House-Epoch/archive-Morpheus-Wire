# MS Director Media Input

The adaptive pipeline must direct **every logical frame**. Generate, edit and
reuse are decisions made at that frame's turn. For a continuous sequence, the
next frame is directed after the prior take has been persisted, observed and
accepted. The opening frame uses approved references with an explicit absence
of a predecessor. Existing static frame descriptions and selected reuse-image
bindings do not satisfy this requirement.

## Implemented input boundary

`pipeline/directing/media.py` prepares and restores the image director's exact
multimodal input without calling a provider. It uses the pinned Story Atom SDK
for ContextManifest, FrameIntent and ArtifactObservation validation, and retains
the supplied director instruction leaves byte-for-byte in their required order.

- Load each selected image by immutable Supabase artifact identity, with project
  ownership, hash, MIME, byte and decoded-pixel checks. No local file lookup or
  fallback predecessor is allowed. Limits reject oversized selections instead
  of trimming references; per-object byte limits apply before download.
- Always require every predecessor in the context manifest, in addition to the
  scheduler's explicit required visual IDs. Pair each predecessor with a durable
  observation of that exact image and source frame. Record actual availability
  and attach actual image bytes as multimodal parts.
- Preserve image order, frame/variant source mappings and allowed reference
  roles. Annotated analysis boards remain distinguishable and cannot become a
  clean predecessor or provider reference by relabeling the input.
- Store the exact instruction, task JSON, image/observation references and
  `input_digest` as an immutable cloud manifest. A fresh process can rebuild
  identical multimodal input using only this cloud identity. It refuses changed
  instructions, hashes or mappings. No data URL is persisted in this manifest.

`input_digest` identifies the director input, **not** a complete billed provider
request. The future dispatch adapter must also bind model, route, parameters and
token limits into the budget service's `request_digest` and perform its fence/
revision check. Restoring a historical input does not make its board current.

The runtime view uses `TARGET_FRAME.intent` for the canonical FrameIntent.
`CONTINUITY.observations` and `observation_artifacts` are populated from verified
cloud observation records. `MEDIA.artifacts` is populated from the bytes actually
loaded. Other canonical sections remain supplied by the pinned context builder;
this media boundary does not invent or certify their producer/approval state.

## Verification and remaining work

39 focused media, artifact, prompt-release and tariff tests passed. Cases cover
missing predecessor/observer, mismatched observation source, stale selection,
wrong project, corrupt bytes, hash drift, excessive bytes/reference count,
annotated-reference misuse, unchanged instruction text and exact recovery.

All five real cloud probe assertions passed after a new Python process restored
the input solely from Supabase: matching input digest, matching complete
multimodal transport digest, exact image bytes, paired observation and full-media
representation. See
[MS Director Media Evidence.json](../05-reports/MS%20Director%20Media%20Evidence.json).
The image and observation are explicitly synthetic evaluation fixtures. No LLM
or image provider was called; this is not cinematic-quality evidence.

The live image executor does not yet call this boundary for every frame. Durable
take acceptance and board advancement now have a tested cloud boundary in
[[MS Frame Acceptance]]. Observer execution, canonical context producers and
the paid director/image adapter remain open. No complete adaptive
pipeline or browser generation proof is claimed. Acceptance must commit before
the next frame's director is scheduled; an unavailable observer waits explicitly.
See [[MS Production Budget]] and [[MS Authoring Refusal Proof]].
