# Media public operations

The assembled Studio host wires these operations to the Media execution owner. It does not expose a direct Higgsfield connector as a public Runtime port. Shared schemas live only in `@morpheus/contracts`; the host validates the same closed schemas it advertises through MCP.

| Operation | Payload contract | Effect | Behavior |
|---|---|---|---|
| `media.compileShot` | existing compile command | domain write | Compile through the admitted host and freeze a Media-owned packet. Returns `media.shot_packet/1` with packet ID and digest. |
| `media.submitPrepared` | `media.submit_prepared/1` | external effect | Select the frozen packet by ID and digest. Current owner dependencies and approved video profile are checked before execution. Runtime separately admits each outbound generation/upload. |
| `media.prepareShot` | same as submit | external effect | Deprecated legacy alias of `media.submitPrepared`; same owner, fences and permit. |
| `media.generateAudioFirst` | `media.audio_first/1` | external effect | Create an owned text2speech_v2 job from pinned current TimePoint dialogue and an explicitly selected voice. Returns a job receipt; measured timing follows collection/adoption. |
| `media.attachSuppliedAudio` | `media.supplied_audio/1` | domain write | Upload or reference a registered per-TimePoint recording, measure the owned bytes and adopt through Story. Returns a measured audio anchor receipt, never a TTS job. |
| `media.readJob` | `media.job_query/1` | read | Read the owner receipt; no provider transport. |
| `media.reconcileJob` | `media.job_query/1` | domain write | Poll/download/collect an already accepted job. Never submit a generation. |

Use the generic SDK `dispatch`, `client.media.*`, Runtime HTTP command endpoint, CLI `command`, or MCP tool with the same payload. Commands use the standard Runtime envelope. The verified principal and project scope come from transport authentication, never from Media payload fields. Payloads cannot supply policy snapshots, actor authorization, owner epochs, prompts or replacement models.

Example initial submit payload:

```json
{"contract":"media.submit_prepared/1","packetId":"packet_from_compile","packetDigest":"<64 lowercase hex characters>","kind":"video","approvalToken":"<approved exact profile>","connectionProvider":"higgsfield_connector"}
```

The initial envelope `requestId` is the submission identity. Reusing it with changed contents is a conflict. If a response is lost, do not create another submission: use `media.readJob` or `media.reconcileJob` with `{"contract":"media.job_query/1","submissionRequestId":"<original envelope requestId>"}`. If the job ID is known, use `jobId` instead. Exactly one selector is required. A fresh envelope request ID identifies each reconciliation observation; replaying one observation returns its original receipt.

Explicit retry uses the same submit operation with a **fresh** envelope request ID, plus `retry:true` and `submissionRequestId` naming the original submission. Packet ID/digest, kind, connection route, current dependency versions and the video approval must still match. The owner retains the original job identity and frozen command. A known terminal failure follows its bounded retry episode (initial generation plus two retries); a known unsent blocked preparation can be resumed. An unknown send stays held for reconciliation and cannot be retried. A new packet or creative change is a new submission, never an implicit retry.

Stopping new dispatch does not disable reading or collecting existing jobs. `media.reconcileJob` is not an `external_effect` operation and does not pass a new-send prestart gate. Collection still requires authenticated project access and the active Media writer fence; it cannot silently switch to another implementation.

A collected artifact is not a quality approval. Receipts retain `reviewStatus:not_run` until an actual review exists; changed provider settings and unreadable collected bytes are flagged. `collected_unlinked` means bytes are registered but Story adoption is not complete. Audio adoption uses the measured, digest-bound asset for its registered source and TimePoint through the Story owner; it never borrows an entire source track as every TimePoint's clock.

The host fails explicitly if Media ownership/SQL is unavailable. In production/Railway, Media requires explicit durable Supabase Storage configuration and its scoped key; it never silently defaults to a local filesystem. Local filesystem mode is the local-only default.

Offline tests qualify contract behavior, recorded MCP transport shape and local database recovery. The configurable default Higgsfield OAuth MCP endpoint/audience, account model entitlement and actual image/video/TTS quality still require a separately approved bounded live qualification. No live-generation claim follows from these tests.

## Supplied recordings and audio-first speech

Both audio commands require `sourceId`, `tpId` and the current TimePoint `expectedRevision`. They cannot accept a client duration, fabricated model, prompt override or policy/owner fields. `media.generateAudioFirst` additionally requires the chosen `voiceId` and `voiceType` (`preset` or `element`). It reads the exact current dialogue, pins its digest/voice/TimePoint revision in the owner job, and goes through the same fresh Runtime effect gate. It does not turn a model's duration estimate into a measured clock. Read/reconcile that job through the existing job commands; retries use a fresh envelope request ID plus `retry:true` and original `submissionRequestId`, preserving the frozen owner command.

`media.attachSuppliedAudio` accepts exactly one source:

```json
{"contract":"media.supplied_audio/1","sourceId":"source_from_story","tpId":"tp_0001","expectedRevision":2,"source":{"kind":"stored_asset","scope":"per_time_point","assetId":"registered_audio","sha256":"<64 lowercase hex characters>"}}
```

For uploaded bytes use source `kind:upload`, `scope:per_time_point`, `fileName`, `sha256` and canonical `contentBase64`. This stages existing data only; it never calls TTS. A stored source is read through the same scoped registry and verified digest. An immutable anchor asset binds those same bytes to the selected source/TimePoint and retains the parent asset ID/digest; no audio edit or replacement is silently made. The measured receipt identifies the registered digest, measurement revision, full interval `0..measuredDuration`, resulting Story TimePoint revision, `container_probe`, `local_file`, and `reviewStatus:not_run`. This is neither a speech transcript nor a perceived-quality pass.

An optional `span` can assert the exact full per-TimePoint interval. Nonzero starts, shortened ends and source `scope:whole_track` return explicit unsupported partial-span/alignment responses. They never become an approximate TimePoint clock. Whole-track timing needs a first-class aligned/derived clip representation carried through frozen downstream audio references; that representation is intentionally not fabricated here. No provider generation is needed to attach an existing recording. An absent or invalid measured owner observation prevents Story adoption.
