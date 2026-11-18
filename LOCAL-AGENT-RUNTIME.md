# Operating the local Story House

Open a project, add a source, and prepare its story. Preparation returns a draft Class Lexicon and Time Graph. Inspect the draft, any checker notices and the source before choosing Adopt. Adoption publishes the graph for the other surfaces. A second agent can reopen the same proposal by ID.

## Dependencies and ownership

| Surface or owner | Receives | Produces and owns |
|---|---|---|
| Studio, external CLI, SDK and MCP | Verified person, project and command | The same Runtime command envelope. Studio owns navigation, preferences and its versioned workspace view in `studio_private`. |
| Runtime | Command, request ID, read revisions, current project policy | Dispatch to the owner, run/checkpoint, hooks, diagnostics and effect admission. Public transports live in `@morpheus/runtime`. |
| Story Atom | Immutable source revision, project authority, Anthropic connection | Entity Cards, aliases, relationships, TimePoints, speaker turns, estimated duration, checker notices and adoption in `story_private`. |
| SpatialLang | Authored world, selected occurrences, camera, action and time span | Versioned WorldBundle and staged scene in `spatial_private`, deterministic samples and an evidence-bound CheckReport. A capture is an explicit operation. Registered capture bytes belong to Media. |
| Media | Selected story occurrences, spatial or storyboard references, audio timing and requested medium | Immutable asset identity, frozen shot packet, ordered references, job/attempt history, collection and output links in `media_private` and private storage. |
| Skills and Contracts | Role, task, version and operation | Small scoped instructions from Skills and the shared wire vocabulary from Contracts. Neither writes project state. |
| CallMesh | Bounded room or session work | Engine-local session and room state. Runtime retains authority to admit effects and accept work. |

**Install order.** Contracts first. Runtime, Skills, Story Atom, Media and SpatialLang each consume Contracts. Studio installs all six packages and supplies domain ports at startup. The pinned CallMesh artifact travels inside Runtime. During execution a request may cross from Media back to Runtime for a permit. The callback does not add a reverse package import. The six package names, versions and digests are in the [installed release manifest](vendor/morpheus/release.json).

**Control plane.** Follow the command's `projectId` and `requestId` through the authenticated dispatcher, owner receipt, policy revision, fence/epoch and permit. On a provider failure, inspect the admitted request, provider request ID and observed outcome. For an uncertain submission, retrieve or reconcile its existing attempt before considering another request.

**Data plane.** Read truth through the owner's port. A Story source digest links the draft to exact text. A spatial revision and asset digest identify which scene was compiled. A frozen shot packet identifies the prompt, interval, reference slots and provider inputs reviewed for dispatch. Studio can rebuild its view from these records. Dialogue uses separate utterance and speaker-turn IDs. A checker notice asks for an edit and leaves adoption with the author.

## Start on a disposable local database

Use Node 24 and the physical Studio checkout. Install with `npm ci`, run `node scripts/verify-release.mjs`, then `npm run build`. The verifier checks the six archives, npm lock integrity, public exports and every pinned CallMesh vendor file. Production builds and CI should use the same lock.

Configure a dedicated local Supabase stack with PostgreSQL and Storage. Apply the numbered SQL files from Runtime's `migrations/` in order to that database. The owner connection needs its corresponding application role, transaction-scoped JWT settings and the grants from those migrations. Use separate role-scoped credentials in a deployed environment. Integration tests use an isolated local database administrator to exercise role switching and verify isolation.

| Setting | Use |
|---|---|
| `MORPHEUS_STORY_DB_URL`, `MORPHEUS_SPATIAL_DB_URL`, `MORPHEUS_MEDIA_DB_URL`, `MORPHEUS_STUDIO_DB_URL`, `MORPHEUS_RUNTIME_DB_URL` | Explicit owner connections. Set all five for the full local candidate. Each configured owner is checked for compatible catalog fields at startup. |
| `MORPHEUS_LOCAL_PG_URL`, `STUDIO_COLD_LOCAL=1`, `STUDIO_DEV_NO_AUTH=1`, `FILE_DIR` | Disposable loopback development profile. Use a new private data directory shared by processes that need the same filesystem assets. Choose a stable vault key for a persistent local installation. |
| `MORPHEUS_VAULT_MASTER_KEY` | Host-only encryption key. Store it with the operator. Users add their provider connections through Connections & Keys. |
| `MORPHEUS_SOURCE_ASSET_DIR`, `MORPHEUS_MEDIA_ASSET_DIR` | Filesystem roots for local assets. For Supabase Storage configure the service origin and owner-specific storage credentials. |
| `MORPHEUS_RUNTIME_URL`, `MORPHEUS_PROJECT_ID`, `MORPHEUS_BEARER_TOKEN` | Settings for a separate agent client. Use the authenticated bearer for a remote origin. |
| `MORPHEUS_SCOPED_TOOLS` | Comma-separated MCP tool names for the job. The stdio adapter applies the same filter to discovery and invocation. Server authorization remains authoritative. |

Start Studio with `node studio/server.mjs`. The default port is 3106. From the Studio checkout, use the installed clients:

```powershell
$env:MORPHEUS_RUNTIME_URL = 'http://127.0.0.1:3106'
$env:MORPHEUS_PROJECT_ID = '<owned project ID>'
.\node_modules\.bin\morpheus.cmd capabilities --json
.\node_modules\.bin\morpheus.cmd catalog tools --json
```

For an MCP client, configure the installed `morpheus-mcp` executable over stdio with the same project and origin. Start a Story job with just `story.comprehend,story.readComprehension,story.adoptComprehension`. Discover their argument schemas through `tools/list`. Submit an owned source ID and stable proposal ID. Retain that ID for inspect, resume and adopt.

For an unfamiliar task, tell `skills.discover` the goal in ordinary language and supply the participation mode. Use `medium` when an output format such as a film or comic matters. An existing beat's timing can be edited without choosing an output format. Open the suggested task with `skills.read`, then the relevant contract fragment. Pin the returned version and release digest. `story.inspect` returns the current revision and bounded Story data. The installed Skills catalog includes a manual timing edit for this workflow. A stale pin requests a scoped reread.

| Task | Public operations |
|---|---|
| Prepare and review a shot | `media.compileShot` freezes the selected packet and references. |
| Submit approved work | `media.submitPrepared` requires the frozen packet and digest. The legacy name `media.prepareShot` also submits and can incur spend. |
| Resume an uncertain job | `media.readJob` and `media.reconcileJob` accept an owned job ID or original submission request ID. Collection can continue while new dispatch is stopped. |
| Attach a recording | `media.attachSuppliedAudio` binds a measured per-TimePoint clip at the expected source/point revision. A partial selection or whole-track alignment gets an explicit unsupported result. |
| Request audio first | `media.generateAudioFirst` is a TTS effect. It requires the current source/point revision, dialogue, selected voice and project admission. The resulting measured asset needs a Story adoption receipt. |
| Operate an isolated room | Launch `morpheus-callmesh --state-dir ABSOLUTE_DIR serve --port PORT`. Set Studio's `MORPHEUS_CALLMESH_LOOPBACK_PORT` to observe its health. The launcher isolates the state and pins the engine. A room discussion has no power to adopt a draft or spend. |

## Local proof and release decisions

For hands-on Story preparation, call `story.prepareLexicon` with the owned source and a proposal ID. Review the frozen Entity Cards and retain the returned source SHA-256 and lexicon digest. `story.resumeTimeGraph` uses those two pins and the same source and proposal IDs. A stale pin asks for a new review. A fresh client can inspect the saved checkpoint before resuming. Use `story.comprehend` for the combined workflow. Both paths require the same effect admission.

When diagnosing an event that failed to arrive, inspect the owner receipt before repeating the user action. Runtime records the receipt and its event in one transaction. Delivery acknowledgements are scoped by account, project, consumer and producing domain. Replaying the same request can repair pending notifications. The Studio startup check requires migration 0008 for that cursor key.

The default policy has `DARK_LAUNCH=true`. An operator can explicitly enroll an isolated project for text-only Story comprehension with `node scripts/local-story-policy.mjs enable PROJECT OWNER` from Studio. Use `stop` to revoke the grant. The underlying permission check occurs again before every paid send. The policy change is separate from user participation or approval of a draft.

The installed canary creates its own project and returns it to the stopped state. Supply a short text file and a **new** receipt path. The default mode exercises intake, dark refusal and local enrollment without contacting a model.

```powershell
$env:MORPHEUS_CANARY_PG_PORT = '<disposable port>'
node scripts/installed-story-canary.mjs .\short-source.txt .\preflight.json
```

The explicitly authorized live variant adds `MORPHEUS_LIVE_STORY_CANARY=true` and keys loaded by the operator. Its OpenAI process receives only scoped public tools. Studio resolves the temporary Anthropic connection from the encrypted vault after admission. Production pool size is 50, so an 11-point fixture uses one Time Graph worker. The separate overlap test sets a small host-side pool to measure four overlapping workers with one cached lexicon prefix. Both receipts matter for different questions.

For a failed job, start with its receipt and the owner boundary. A draft with a wrong speaker calls for a prompt or author edit. A failed storage hash calls for asset reconciliation. A stopped policy calls for the operator. A passing compile or prepared request covers input shape. Motion, timing and speech require observation of the corresponding output.
