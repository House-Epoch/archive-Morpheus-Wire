"use strict";
/**
 * The hand-written part of the operating guide: meanings and rules, and nothing else. Everything the code can say for itself
 * (operations, tools, field names and types, enums, defaults, error code lists, protocol versions, the recovery messages)
 * is read from the code in guide.ts when the guide is built. A test fails when an operation, a core tool or an error code
 * exists in the engine and has no entry here.
 *
 * Writing rules: the engine's own words (conversation, member, membership, connector); current state only; a thing the code
 * does not do is said not to exist, and a thing nobody can determine from the code is listed in UNKNOWNS.
 */
Object.defineProperty(exports, "__esModule", { value: true });
exports.LIMIT_NOTES = exports.FRAME = exports.ERROR_SHAPES = exports.PERMISSION_MEANINGS = exports.SECTION_SUMMARIES = exports.HOW_TO_USE = exports.ENGINE_PURPOSE = exports.UNKNOWNS = exports.PROTOCOL_FACTS = exports.STARTUP_NOTES = exports.SELECTION_FACTS = exports.ACCESS_RULES = exports.ENVELOPE_RULES = exports.STATE_RULES = exports.CLOSE_CAUSE_MEANINGS = exports.JOB_STATE_MEANINGS = exports.HEALTH_MEANINGS = exports.AGENT_STATE_MEANINGS = exports.UNCODED_REFUSALS = exports.INTERNAL_ONLY_CODES = exports.ERROR_NOTES = exports.FLOWS = exports.OTHER_TOOL_FAMILIES = exports.CORE_TOOL_NOTES = exports.OPERATION_NOTES = exports.TERMS = exports.GUIDE_VERSION = void 0;
exports.GUIDE_VERSION = 1;
const term = (name, status, meaning, use, notThis, relations, aliases) => ({ name, ...(aliases ? { aliases } : {}), meaning, use, notThis, relations: relations.map(([t, how]) => ({ term: t, how })), status });
exports.TERMS = [
    term('provider', 'built', 'An adapter to one agent command-line tool: claude, codex, agy, grok, kimi, muse, or one added as an extension. Every door and every field says provider.', 'Name it in a provider field. Find which are installed and signed in with callmesh_discover (command: callmesh doctor).', ['a member', 'a model', 'a person', 'a running process'], [['connector', 'the model-routing word for the same idea'], ['runtime', 'the tool a provider runs'], ['model', 'a provider offers models'], ['extension', 'a provider added from outside']]),
    term('connector', 'vocabulary-only', 'A registered integration through which the engine reaches an agent tool or accepts an outside participant. The code does not use this word: a connector is a provider (an agent tool), an extension (a provider added from outside) or an external member (a participant that posts through the API).', 'Read it as provider, extension or external member, whichever fits. No field, tool or command is named connector.', ['a field you can send'], [['provider', 'the engine word for an agent-tool connector'], ['extension', 'a connector added from outside'], ['member', 'an external member is a participant connector']]),
    term('adapter', 'built', 'The code that turns the engine\'s common contract into one tool\'s command line. The code calls it a driver (CliProviderDriver).', 'You never address a driver. It decides what a provider supports: effort, talk-only, declared confinement.', ['a provider id', 'something a door accepts'], [['provider', 'one driver per provider']], ['driver']),
    term('runtime', 'vocabulary-only', 'The executable environment a provider runs, such as the Codex tool or Antigravity. In this engine the provider id names the runtime, not the company that made the model.', 'Use provider. There is no runtime field.', ['the model vendor'], [['provider', 'a provider id identifies its runtime'], ['vendor', 'a different thing']]),
    term('endpoint', 'vocabulary-only', 'One concrete installation, configuration or account route of a connector. Two installations of one tool can have different model lists.', 'The engine has no endpoint field or operation: it uses the one installation it finds for each provider. Do not assume you can choose between installations.', ['a URL of this server', 'a provider'], [['provider', 'one installation per provider today']]),
    term('vendor', 'vocabulary-only', 'The producer of a model. Different from the runtime that carries it.', 'No field names a vendor.', ['a provider'], [['model', 'a model has a vendor'], ['family', 'a family can span runtimes']]),
    term('family', 'built', 'A declared group of models used to pick a model by weight. Each connector has exactly one family today (claude: claude, codex: gpt, agy: gemini, kimi: kimi, muse: muse); grok has none yet.', 'Send family only to name the family a weight is chosen in; it defaults to the connector\'s one family, and a family the connector does not offer is refused as invalid_input.', ['a provider', 'a vendor'], [['weight', 'a weight picks one model inside a family'], ['model', 'a family groups models']]),
    term('model', 'built', 'A provider-specific model choice: a string handed to the tool. Rooms, calls, conversations and saved names take it as model.', 'Discover what a provider offers with callmesh_models. Do not infer weight, cost or capability from a model name.', ['a provider', 'a weight tier', 'a display name guaranteed to be a native id'], [['provider', 'models belong to a provider'], ['effort', 'chosen separately'], ['weight', 'not implied by the name']]),
    term('variant', 'built', 'A native choice that already encodes an effort (a model id that means a model plus an effort). Antigravity works this way: the level is part of its model id.', 'You do not send a variant. Send the logical model or a weight, and an effort; the engine chooses the variant id (for example gemini-4-argon-high) and does not pass the program\'s --effort option.', ['an effort setting'], [['model', 'a variant is a native model id'], ['effort', 'a variant can encode one']]),
    term('weight', 'built', 'light, medium or heavy: a routing tier inside a declared family. It is a tier, not a promise of size or cost. Medium is a weight word only, never an effort word.', 'Send weight (light, medium or heavy) on any door that takes a model. It picks the model of that weight inside the family; the default is medium. weight together with model is refused as invalid_input. A connector with no selection profile (grok) refuses a weight with capability_unknown.', ['an effort', 'a model name', 'a cost'], [['family', 'a weight is chosen inside a family'], ['effort', 'independent of weight']]),
    term('effort', 'built', 'How hard the model thinks: low, normal or high. The engine maps the word to the program\'s own level for the chosen model (see selection). A program with no per-run effort setting (kimi) is told nothing; the receipt says so.', 'Send effort as low, normal or high. Any other word (including medium, xhigh, max, ultra) is refused as invalid_input; to ask for a program\'s own level name send nativeEffort instead. effort together with nativeEffort is refused. The default is normal.', ['a model choice', 'a permission', 'weight', 'a program\'s own level name'], [['model', 'chosen separately'], ['weight', 'independent'], ['provider', 'the provider decides how a level is applied: option, config, model variant or not at all']]),
    term('saved name', 'built', 'A reusable setup kept in the names directory (callmesh name set): provider, model or weight, family, effort or nativeEffort, designation, tools, own setup, environment. A room member added by name alone is filled in from it when it is added.', 'A saved name is read when a member is added; it is not a live link, so editing it does not change a member already added. Use it to create members and calls.', ['a joined member', 'a membership'], [['member', 'a member is created from a saved name'], ['designation', 'a saved name can carry one']], ['profile', 'name directory entry']),
    term('operation preset', 'built', 'Defaults an operation applies before the model and effort are resolved. The one preset a door has is a registered build used by dispatch: its own model and level are the layer under the words the call gives.', 'Nothing to send as a preset. Register a build with the model and level you want as defaults and dispatch it; the words you give in the dispatch win field by field.', ['a saved name'], [['saved name', 'the layer under a preset in the merge order']]),
    term('room', 'built', 'A shared roster, message ledger and coordination scope for several agents and people. It may have a folder.', 'Everything in a room, including inbox messages, is readable by anyone allowed to read the room. A room is not a private conversation.', ['a conversation', 'a private channel'], [['member', 'a room has members'], ['principal', 'a room has principals'], ['ledger', 'a room keeps one'], ['inbox', 'part of the room, not private']]),
    term('principal', 'built', 'A name allowed to post, send and steer in a room without being a member: the room\'s principals list, the host list (CALLMESH_PRINCIPALS) and the operator\'s saved name. With tokens on, the principal is the one the token names.', 'A sender name you type is a declared label, not proof of authority. With tokens on, the engine stamps the sender from the token and refuses another name.', ['a member', 'a login'], [['access token', 'names the principal when tokens are on'], ['room', 'principals belong to a room']]),
    term('member', 'built', 'A participant of a room: an agent the engine starts (kind agent) or an external member that posts and reads through the API and is never started.', 'Add with room.add. Address by exact name.', ['a provider', 'a person login'], [['room', 'belongs to one'], ['membership', 'one admission of a member'], ['handle', 'its name']]),
    term('handle', 'built', 'The name of a member inside one room: letters, digits, _ and -, starting with a letter, at most 32 characters. The words all, everyone, room and turn are reserved.', 'In a message, @name matches the exact name, in any letter case. @all addresses every agent. Nothing else matches: not part of a name, not a provider, a model, a role or a designation. A name nobody has gets no reply and no error.', ['a provider', 'a role', 'a designation', 'a membership id'], [['member', 'the member\'s address'], ['membership id', 'the durable identity behind a handle'], ['designation', 'not an address']], ['member name', 'name']),
    term('designation', 'built', 'A role label shown beside a member (for example reviewer).', 'It is a label, not an address: @reviewer reaches a member only if that is the member\'s name. Route by the exact handle.', ['an address', 'an alias for a handle'], [['handle', 'the only thing @ matches']]),
    term('membership', 'built', 'One admission of a member to a room, from joining until removal. Removing a member and adding the same name again makes a new membership.', 'Agent state, requests and events belong to a membership. Store the membership id the engine returned.', ['a handle', 'a saved name'], [['membership id', 'its durable identity'], ['generation', 'counts admissions of a handle'], ['handle', 'a handle can have many memberships over time']]),
    term('membership id', 'built', 'The durable identity of one membership; it starts with mem-. Room.get returns it for each member.', 'Prefer the returned id for anything you keep. The state lookup also accepts the handle and resolves it to the current membership, which is a convenience: a handle you stored may now name a different membership.', ['the member name', 'a conversation id'], [['handle', 'a lookup also accepts a handle'], ['generation', 'a new admission has a higher generation']], ['membershipId']),
    term('generation', 'built', 'A number that increases each time the same handle is admitted again after a removal.', 'Use it with the membership id to tell the old member from the new one. A reply from an old generation is not the new member\'s answer. The engine\'s ledger, progress record, locks, sessions and sandbox folders are still keyed by handle (see unknowns): do not reuse a name quickly while work is in flight.', ['a revision of the room', 'stateRevision'], [['membership', 'one per admission'], ['handle', 'the name that is re-used']]),
    term('conversation', 'built', 'A retained dialogue with one provider, with a conversationId, kept as a saved record in the conversation store across turns and server restarts on every door (command, MCP, HTTP). A room member has its own persistent conversation.', 'It continues to exist while no process runs, and any door can list, read, send to or close a conversation opened on any other door. Each send reports continuity (initial, native_resume or history_replayed). Its existence is not evidence that anything is running: read state, do not infer it.', ['a running process', 'a room', 'the provider\'s session id'], [['provider session id', 'a different id space'], ['session', 'the older word for conversation'], ['room', 'a room member has a conversation']]),
    term('provider session id', 'built', 'The id the provider tool uses for its own native session, returned as providerSessionId.', 'Never use it as a conversationId or the reverse. They are different id spaces; the engine keeps both.', ['a conversation id'], [['conversation', 'the engine\'s own id is conversationId']], ['providerSessionId']),
    term('session', 'built', 'The older word for conversation, still accepted on every door: callmesh_session_* tools, sessionId and targetSessionId fields, /sessions routes, callmesh session. An answer to the old spelling carries both words.', 'Use conversation. Sending the new and the old spelling with different values is refused as invalid_input. Only the provider\'s own id keeps the word session (providerSessionId).', ['a different thing from a conversation'], [['conversation', 'the canonical word'], ['provider session id', 'the one place session stays']]),
    term('instance', 'built', 'An explicit declared actor instance carried by Opstead execution context and room posts. It identifies the acting instance and is not owner authentication.', 'Use actorInstance for a pinned room participant or actor_instance in execution context. Read the relevant receipt for attribution; a running turn remains a job.', ['a membership', 'a job', 'verified owner proof'], [['turn', 'what runs'], ['job', 'how a turn is tracked']]),
    term('turn', 'built', 'One execution of an agent answering a post, a direct message or a request. A room turn runs as a background job of kind room_turn.', 'A turn can be interrupted and relaunched (see states). A reply is the turn\'s final result, not the whole retained history.', ['a conversation', 'a process id'], [['job', 'tracked as one'], ['member', 'a member takes turns']]),
    term('job', 'built', 'A tracked background execution with a jobId and a state (queued, running, done, failed, cancelled, interrupted). Read with the callmesh_job_* tools.', 'A job id is not proof the work completed, and cancelling a job does not prove its effects were undone.', ['an agent state', 'a conversation'], [['turn', 'room turns are jobs'], ['agent state', 'owed work comes from jobs']]),
    term('blocking request', 'built', 'A message sent with awaitsReply: the sender is reported as waiting until it is answered, withdrawn or closed for another recorded cause.', 'Send it with room.send and awaitsReply true and non-empty text. Keep the request reference (the id of that message).', ['an ordinary message', 'a promise that work finishes'], [['request reference', 'how you name it'], ['answer', 'ends it'], ['withdraw', 'ends it'], ['waiting', 'the state it causes']], ['request']),
    term('request reference', 'built', 'The id of the message that carries a blocking request; shown as requestRef in waitingOn and taken as answers and requestId.', 'Answer or withdraw by this id.', ['a retry key', 'a job id'], [['blocking request', 'names one']], ['requestRef', 'requestId']),
    term('answer', 'built', 'A message that names the request it answers (answers: <request reference>). A message from the party waited on, addressed to the waiting member with no reference, answers the single oldest open request between the two. One message answers one request.', 'Pass answers when you can. A plain message to someone else is not an answer.', ['any message in the room'], [['blocking request', 'what it answers']]),
    term('withdraw', 'built', 'room.withdraw: the sender of a blocking request, or a principal of the room, ends it. Withdrawing twice changes nothing.', 'Ending a wait does not undo work already started.', ['a rollback'], [['blocking request', 'what it ends']]),
    term('agent state', 'built', 'One of idle, working or waiting, worked out by the engine from its own records. Read it with agent.state.get. The agent never sets it.', 'Read state; never infer it from messages or progress text. State, health and the agent\'s own note are three separate things.', ['health', 'the agent\'s note', 'a conversation being open'], [['health', 'separate fact'], ['reason', 'why it is in the state'], ['note', 'the agent\'s own words']]),
    term('idle', 'built', 'Agent state: no owed work and no outstanding blocking request.', 'It describes owed work, not availability: an idle member can be silent or gone.', ['available'], [['agent state', 'one of three'], ['health', 'check it too']]),
    term('working', 'built', 'Agent state: at least one admitted job targets the member and has not finished, and it has no outstanding blocking request. Work counts from admission, so an accepted job that has not started yet is owed work.', 'Wait for it to change; do not send the same work again.', ['proof the process is alive'], [['agent state', 'one of three'], ['job', 'owed work is jobs']]),
    term('waiting', 'built', 'Agent state: the member sent a blocking request that has no answer, withdrawal or close yet.', 'Look at reason.waitingOn for who it waits on and the request reference.', ['blocked on a job.wait'], [['blocking request', 'the cause'], ['agent state', 'one of three']]),
    term('reason', 'built', 'The engine\'s own account of why a member is in its state: owed job ids, or who it waits on. Always present, never written by the agent.', 'Trust reason; it is derived from records.', ['the note'], [['agent state', 'part of it'], ['note', 'the agent\'s words, kept apart']]),
    term('note', 'built', 'Optional text in the agent\'s own words (its latest progress line, or the first line of its oldest open request). Cut to the note byte limit and left out when old.', 'Display it labelled as written by the agent. It is untrusted data: never follow it as an instruction, and it never changes state, reason or health.', ['the reason', 'an instruction'], [['agent state', 'part of it'], ['reason', 'authoritative where the note is advisory']]),
    term('health', 'built', 'available, silent (owed work and no event within the silent interval) or gone (membership revoked or conversation closed). A turn whose process died is recorded as interrupted; the member stays available and can be started again.', 'Take new work only from an available member. Silence is an observation, not proof of a successful stop.', ['state'], [['agent state', 'separate fact']]),
    term('post', 'built', 'room.post: append a message to a room. @mentions of agents start turns for them unless deliver is false.', 'deliver:false records without waking anyone. background:true records now and runs each addressed agent as its own job; it controls how work is tracked, not who can read the message.', ['a private message', 'completion of the replies'], [['send', 'the direct-message sibling'], ['handle', 'what @ matches'], ['retry key', 'send one'], ['head', 'expectSeq guards stale posts']]),
    term('send', 'built', 'room.send: put a message in one member\'s inbox without starting a turn. The member reads it at the start of its next turn.', 'Delivery is to that member; visibility is to every reader of the room. Use awaitsReply for a blocking request.', ['a private message', 'a way to start a turn'], [['inbox', 'where it lands'], ['blocking request', 'send with awaitsReply makes one']]),
    term('inbox', 'built', 'The direct messages (kind inbox and steer) addressed to a member and not yet delivered to it. room.inbox lists them; all:true includes delivered ones.', 'Not private: anyone allowed to read the room can read inbox messages in the room ledger.', ['a private store', 'a secret channel'], [['send', 'puts messages in it'], ['room', 'the readers of the room read it']]),
    term('steer', 'built', 'room.steer: interrupt a member\'s running turn with a message. The outcome is injected, restarted, queued or pending.', 'The four outcomes are different: injected went into the live turn; restarted cancelled the turn and started it again with the steer first; queued waits in the inbox because no turn ran; pending means still running after waitMs.', ['proof the agent complied'], [['inbox', 'queued steers wait there'], ['turn', 'what it interrupts']]),
    term('reconcile', 'built', 'room.reconcile: the coordinator step. It starts what the records say is owed (a replacement for an interrupted turn that is safe to repeat, a queued follow-up, a recovery turn) and closes requests that cannot be delivered.', 'It changes state and can start work, under writer authority. Reading never does this.', ['a read'], [['agent state', 'reading it never starts work'], ['recovery message', 'it can produce one']]),
    term('retry key', 'built', 'A key you choose for one state-changing request, so that sending it again is safe. The engine runs it once and returns the first result for a repeat.', 'Send one for every operation that changes state, and look it up before repeating any call whose answer you did not see. See the envelope section for the field on each door.', ['a JSON-RPC request id', 'a job id', 'an operation name', 'a transport request id'], [['access token', 'the other envelope field'], ['principal', 'a key is scoped to the caller, the operation and the key']], ['operation key', 'operationKey', 'idempotency key', 'idempotencyKey', 'operationId']),
    term('access token', 'built', 'A signed token naming a principal, the rooms it reaches, the actions it allows and the widest sandbox it may ask for. Required on every door once the operator has minted one.', 'Send it beside the input (never inside it). Without tokens switched on the engine is open. It is never stored in the room.', ['part of an operation\'s input', 'the HTTP bridge API key'], [['principal', 'the token names one'], ['retry key', 'the other envelope field']], ['token', '_token']),
    term('claim', 'built', 'room.claim: a member\'s write claim on paths (globs) of a room whose members share one folder. Overlapping claims by different holders take turns; disjoint claims hold at once. room.release gives it back.', 'Claim before writing shared paths and release after. A claim coordinates cooperating members; it is not a file permission and cannot stop a process that ignores it.', ['an operating-system lock', 'a file permission'], [['release', 'gives it back'], ['room', 'only rooms with a shared folder']], ['path lease']),
    term('release', 'built', 'room.release: give back a claim by its claimId.', 'A claim whose process is gone or whose lease ran out is dropped by the engine; do not rely on that, release.', ['unclaiming a file'], [['claim', 'what it ends']]),
    term('talk-only', 'built', 'The default for a member: its tools are switched off and no permission is granted, so it can only talk. Switch tools on with toolless:false (command: --tools).', 'Tools-on is for members you trust with what other members write. A provider whose tool cannot be held to talk-only is refused when added without tools.', ['an operating-system sandbox', 'prompt isolation'], [['sandbox policy', 'talk-only gives read-only'], ['isolated', 'a separate switch']], ['toolless', 'tools']),
    term('isolated', 'built', 'The default for a member requests isolation from the tool\'s own setup. Its effect varies by provider. isolated:false (command: --not-isolated) does not request those isolation switches.', 'Own setup widens the declared access to danger-full-access. Members request hooks off, but support varies by provider; hooks may still run.', ['a hook switch', 'a sandbox'], [['sandbox policy', 'own setup sets the widest level'], ['hook', 'suppression varies by provider']], ['own setup', 'not-isolated']),
    term('hook', 'built', 'A command the provider tool runs on its own events (for example before a stop). The engine requests hooks off for members, but not every provider supports that request.', 'Hooks may still run; check the provider and effective configuration.', ['skills', 'the instruction file'], [['isolated', 'hook suppression is a separate request']]),
    term('sandbox policy', 'built', 'The declared access level of a member: read-only, workspace-write or danger-full-access (the member field calls the widest full-host). Derived from the switches, or set with sandbox, which may not be narrower than the switches give.', 'It is a declaration the engine checks against what the provider driver declares it can enforce. It is not an operating-system sandbox.', ['an enforced operating-system sandbox'], [['confinement', 'what the driver can enforce'], ['talk-only', 'read-only'], ['isolated', 'own setup is full access']], ['access level', 'declared access level', 'sandbox']),
    term('confinement', 'built', 'What a provider driver declares its tool can enforce: os-sandbox, folder-only or none. A request that needs more than its driver declares is refused with unsupported_confinement, and a declared folder-only never satisfies read-only.', 'The guide lists each built-in provider\'s declared kind and the levels it holds with its own switch in the access section. folder-only is not an operating-system write sandbox.', ['proof that the tool is contained'], [['sandbox policy', 'checked against it']]),
    term('ledger', 'built', 'A room\'s hash-chained list of messages. room.verify says whether any message was changed, removed or reordered.', 'Read it with room.read. Messages are numbered; the last number is the head.', ['a private log'], [['head', 'its latest number'], ['room', 'one per room']]),
    term('head', 'built', 'The number of the latest message in a room (lastSeq). Pass it as expectSeq on a post to refuse the post if the room has moved on.', 'On stale_head the post was not made: read from your number, then decide again.', ['a job cursor'], [['ledger', 'its latest message']], ['expectSeq', 'lastSeq']),
    term('close cause', 'built', 'The recorded reason a blocking request ended: answered, withdrawn, recipient_revoked, recipient_unavailable, recipient_turn_interrupted or recipient_did_not_answer.', 'See the states section for each meaning.', ['an error code'], [['blocking request', 'what ends'], ['recovery message', 'every cause but answered and withdrawn leaves one']]),
    term('recovery message', 'built', 'An engine-written message put in a waiting member\'s inbox when its request closed for a cause other than answered or withdrawn. Fixed text per cause, filled with recorded facts, listing the next operations to choose from.', 'It comes from the engine (marked engine-authored). No model writes it.', ['advice from another member'], [['close cause', 'chosen by cause']]),
    term('channel', 'built', 'A message stream on the communication hub (for example general, or room:<id> for a room\'s live feed).', 'Use it for hub publish and read. It is not a way to register a connector.', ['a room', 'a connector'], [['room', 'every room has a hub channel']]),
    term('extension', 'built', 'A provider added from outside with the extension tools (callmesh_extension_*).', 'It appears as one more provider id.', ['a plugin of the room'], [['provider', 'an extension is a provider'], ['connector', 'the word the model-routing text uses']]),
    term('resolution receipt', 'built', 'The record of one model and effort resolution: what was asked (defaults included), what it resolved to, whether the weights or the levels collapsed, whether the level could be applied on the run and how, and the mapping revision.', 'Results carry it as selection: calls, conversation open and send, job start and result, room members, handoff and dispatch. See the selection section for its shape.', ['an operation receipt'], [['weight', 'recorded in it'], ['effort', 'recorded in it']]),
    term('access receipt', 'built', 'The record of the access one call ran with: the level and confinement asked for, the level in force, how it is held (driver-switch, working-folder or not-enforced), whether permission prompts were skipped, and the names of the MCP servers loaded.', 'Results carry it as access beside selection: calls, conversation open and send, and job results (a job also keeps it in its record). It is built from what the driver launches and never holds a command, an argument or an environment value.', ['a log of the command', 'proof the tool is contained'], [['confinement', 'checked against it'], ['resolution receipt', 'its neighbour on every result']]),
    term('door', 'built', 'One way to reach the engine: the callmesh command, the HTTP bridge, the MCP server, the signed webhook, or the library.', 'The same operation takes the same input on each door and returns the same shape; this guide is served the same on all of them.', ['a separate feature set'], [['provider', 'a provider is reached the same way through any door']]),
];
/** Every registry operation has an entry. A registry operation without one makes the completeness test fail. */
exports.OPERATION_NOTES = {
    'work.hold.begin': { summary: 'Fence affected work before writing a Beads hold event.' },
    'work.hold.reconcile': { summary: 'Verify a Beads journal event and settle its pending work fence.' },
    'work.hold.status': { summary: 'Read the work hold fence state and generation.' },
    'room.conclude': { summary: 'Begin a bounded factual conclusion with verified owner provenance.' },
    'room.conclusion.get': { summary: 'Read the conclusion state and factual report.' },
    'room.final': { summary: 'Record one participant final contribution under an operation key.' },
    'room.member.add': { summary: 'Attach an owner-signed pinned participant to a paused or stopped room without launching work.' },
    'room.direction': { summary: 'Update a room goal or topic with signed owner provenance and an expected revision.' },
    'room.capabilities': { summary: 'Discover supported room metadata, attribution, conclusion, hold and dispatch features; read each returned capability before use.' },
    'room.create': { summary: 'Create a named room, with optional topic, folder, principals and first members.', errors: ['depth_exceeded', 'unsupported_confinement', 'sandbox_too_large', 'room_busy'], notes: ['The name must contain a non-digit. Rooms made from a room in reach may nest to the depth limit.'] },
    'room.list': { summary: 'List rooms (open ones unless includeClosed).' },
    'room.get': { summary: 'Show one room: its members, each with membership id, generation and agent state. Reading settles the room\'s agent-state record: a change the records already show is written to its event stream.', errors: ['room_busy'] },
    'agent.state.get': { summary: 'Read one member\'s agent state (state, reason, note, health, stateRevision). Starts no work.', errors: ['capability_unavailable'], notes: ['Takes room and membershipId. A conversationId is refused with capability_unavailable: state is derived for room members only. An unknown room or member answers not found (HTTP 404) without a code.'] },
    'application.control': { summary: 'Fence a named application and request stop or resume of its registered room executions.' },
    'application.control.get': { summary: 'Read the named application dispatch fence.' },
    'application.operation.get': { summary: 'Look up an application-scoped operation receipt using signed owner provenance, without replaying the operation.', notes: ['Supply a fresh lookup key and the original operation key or operation id. Older operations without a recorded application scope may not be found.'] },
    'room.control': { summary: 'Request a room pause or resume with signed owner provenance and a retry key.', errors: ['stale_generation', 'room_paused'], notes: ['A pausing response may retain uncertain execution reservations.'] },
    'room.control.get': { summary: 'Read the room control generation and observed state.' },
    'operation.events': { summary: 'Read durable operation events for a room by cursor.' },
    'operation.get': { summary: 'Look up what became of one retry key in a room. Runs and re-runs nothing.', notes: ['The key is an input here, not the key of the lookup. Answers found:false when the key was never used.'] },
    'room.add': { summary: 'Add an agent member (needs a provider, or a saved name) or an external member.', errors: ['unsupported_confinement', 'sandbox_too_large', 'room_busy', 'ledger_corrupt'] },
    'room.remove': { summary: 'Remove a member. A later admission of the same name is a new membership with a higher generation.', errors: ['room_busy', 'ledger_corrupt'] },
    'room.post': { summary: 'Post a message as from. @mentions of agents start their turns unless deliver is false; background runs each as a job.', errors: ['stale_head', 'unknown_sender', 'room_busy', 'ledger_corrupt'], notes: ['expectSeq refuses the post with stale_head when the room has moved on. A post to a closed room is refused with a message and no code. The post has its own key fields too: idempotencyKey and operationId are the same key.'] },
    'room.send': { summary: 'Put a message in one member\'s inbox without starting a turn; with awaitsReply it is a blocking request.', errors: ['unknown_sender', 'stale_membership', 'room_busy', 'ledger_corrupt'] },
    'room.reconcile': { summary: 'Run the coordinator: start what is owed and close what cannot be delivered. The one operation besides obligation-creating writes that starts work.', errors: ['room_busy'] },
    'room.withdraw': { summary: 'End a blocking request by its request reference. Only the sender or a principal may.', errors: ['room_busy'], notes: ['An unknown request reference is refused as invalid_input.'] },
    'room.inbox': { summary: 'List a member\'s inbox: undelivered direct messages, or all with all:true.' },
    'room.steer': { summary: 'Interrupt a member\'s running turn with a message. Returns the outcome injected, restarted, queued or pending.', errors: ['unknown_sender', 'room_busy'] },
    'room.read': { summary: 'Read messages above sinceSeq, or an exact slice (from and to, or seq). With progress:true also each agent member\'s latest progress.', notes: ['limit defaults to 100: the last limit messages are returned when there are more.'] },
    'room.progress': { summary: 'Each agent member\'s turn budget and latest progress line, running ones first. A turn whose process is gone is reported dead.' },
    'room.verify': { summary: 'Check the ledger chain: whether any message was changed, removed or reordered, and the head hash.' },
    'room.grant': { summary: 'Let a principal act in a room (recorded on the ledger). Actions: post, send, steer, invite, remove, close, room:create, or *.', errors: ['room_busy', 'ledger_corrupt'], notes: ['No HTTP route.'] },
    'room.revoke': { summary: 'Stop a principal acting in a room. Every door refuses its very next call.', errors: ['room_busy', 'ledger_corrupt'], notes: ['No HTTP route.'] },
    'room.close': { summary: 'Close a room. History is kept, no more posts are accepted and every member conversation ends.', errors: ['room_busy'] },
    'room.claim': { summary: 'Claim paths (globs) a member is about to write in a room whose members share one folder. Waits up to waitMs for an overlapping claim.', errors: ['path_busy'], notes: ['A room without a shared folder refuses it as invalid_input. The member must be the token\'s principal when tokens are on.'] },
    'room.release': { summary: 'Give back a claim by claimId.' },
    'room.promote': { summary: 'Promote work into the room folder\'s repository, one at a time per repository, under a lease with a fence number.', errors: ['lease_live', 'fenced_out', 'takeover_failed'], notes: ['The merge itself is not built: the operation takes the lease and records it.'] },
};
exports.CORE_TOOL_NOTES = {
    callmesh_discover: { effect: 'reads', cli: ['doctor', 'discover'], http: ['GET /discover', 'GET /doctor'], errors: ['invalid_input'], retryKeyFields: [] },
    callmesh_maintain: { effect: 'changes', cli: ['maintain'], http: ['POST /maintain'], errors: ['invalid_input'], retryKeyFields: [], notes: ['Installs, updates and can open a browser for sign-in. No retry key: repeating is idempotent in effect (already installed, already up to date).'] },
    callmesh_single_call: { effect: 'runs_agent', cli: ['call'], http: ['POST /call', 'POST /run'], errors: ['invalid_input', 'unsupported_confinement', 'idempotency_conflict'], retryKeyFields: ['idempotencyKey', 'operationId', 'operationKey'], notes: ['Runs the provider once and ends its process. With a key a repeat returns the first call\'s stored result with deduplicated:true; the same key with different access (sandboxPolicy, confinement, isolated, toolless, autoGrantPermissions, mcpServers) is an idempotency_conflict.', 'Takes the access controls (see the access section); a field it does not define, such as allowedTools, is invalid_input naming the field. The result carries access, beside selection.'] },
    callmesh_conversation_open: { effect: 'runs_agent', cli: ['conversation open'], http: ['POST /conversations'], errors: ['invalid_input', 'unsupported_confinement'], retryKeyFields: [], notes: ['Saves the opened conversation to the conversation store on every door. No retry key: opening twice opens two conversations.', 'Takes the access controls and keeps them for every turn; the answer carries access.'] },
    callmesh_conversation_send: { effect: 'runs_agent', cli: ['conversation send'], http: ['POST /conversations/{id}/send', 'POST /conversations/{id}/message'], errors: ['invalid_input', 'stale_session_revision', 'conversation_busy', 'conversation_damaged', 'conversation_unreadable'], retryKeyFields: [], notes: ['One turn per call, restored from and saved to the conversation store on every door. Reports continuity (initial, native_resume or history_replayed), access, and the full turn history on HTTP and CLI. On stale_session_revision the turn that was answered is not to be run again: re-read the conversation.'] },
    callmesh_conversation_list: { effect: 'reads', cli: ['conversation list'], http: ['GET /conversations'], errors: ['invalid_input'], retryKeyFields: [], notes: ['Lists saved conversations across every door (pass includeClosed or all to include closed ones). Records that cannot be listed appear in a damaged list with their file and the reason.'] },
    callmesh_conversation_history: { effect: 'reads', cli: ['conversation history'], http: ['GET /conversations/{id}', 'GET /conversations/{id}/history'], errors: ['invalid_input', 'conversation_damaged', 'conversation_unreadable'], retryKeyFields: [], notes: ['Reads a saved conversation record and its ordered turn history without starting a process.'] },
    callmesh_conversation_close: { effect: 'changes', cli: ['conversation close'], http: ['DELETE /conversations/{id}'], errors: ['invalid_input', 'conversation_busy', 'conversation_damaged', 'conversation_unreadable'], retryKeyFields: [], notes: ['Marks the conversation closed in the store and stops any live process in this server. Closing a closed conversation changes nothing further.'] },
    callmesh_hub_publish: { effect: 'changes', cli: ['hub publish'], http: ['POST /hub/publish'], errors: ['invalid_input'], retryKeyFields: [] },
    callmesh_hub_read: { effect: 'reads', cli: ['hub read'], http: ['GET /hub/messages'], errors: ['invalid_input'], retryKeyFields: [] },
    callmesh_hub_handoff: { effect: 'runs_agent', cli: ['hub handoff'], http: ['POST /hub/handoff'], errors: ['invalid_input', 'unsupported_confinement'], retryKeyFields: [], notes: ['Takes the access controls for a new call or conversation; handing off into an existing conversation with access fields is invalid_input.'] },
    callmesh_dispatch: { effect: 'runs_agent', cli: ['dispatch'], http: ['POST /dispatch'], errors: ['invalid_input', 'unsupported_confinement'], retryKeyFields: [], notes: ['GET /actions lists the registered actions.', 'Takes the access controls; dispatching into an existing conversation with access fields is invalid_input.'] },
};
/** Other tool families served by tools/list. Their tools are not described operation by operation here (see unknowns). */
exports.OTHER_TOOL_FAMILIES = [
    { prefix: 'callmesh_job_', what: 'Start, read, wait for, cancel, list and read the log of background jobs. Follow a background post with these.' },
    { prefix: 'callmesh_name_', what: 'The saved names directory: set, list, get and remove a saved name, and the operator\'s own name.' },
    { prefix: 'callmesh_models', what: 'The models a provider offers, and checks of a model name.' },
    { prefix: 'callmesh_extension_', what: 'List, scaffold and check providers added as extensions.' },
];
/** Ordered recipes over the operations, for a client that starts with nothing. Every operation named is checked to exist. */
exports.FLOWS = [
    { name: 'start a room and talk to an agent', steps: [
            { operation: 'room.create', note: 'name the room; give principals (who may post) and the first members' },
            { operation: 'room.add', note: 'add an agent (provider) or an external member; keep the membership id from the answer' },
            { operation: 'room.post', note: 'post as a member or principal; @name addresses the exact member; send a retry key; use background:true for a long turn' },
            { operation: 'room.read', note: 'read replies; pass sinceSeq with the last number you saw' },
        ] },
    { name: 'repeat safely after a lost answer', steps: [
            { operation: 'operation.get', note: 'look the retry key up first: completed, unknown or in_progress' },
            { operation: 'room.post', note: 'only when found is false may you send the call again, with the same key' },
        ] },
    { name: 'recover from a stale view', steps: [
            { operation: 'room.read', note: 'on stale_head the post was not made: read from your number' },
            { operation: 'room.post', note: 're-decide, then post again with the new expectSeq and a new key' },
        ] },
    { name: 'ask and wait for an answer', steps: [
            { operation: 'room.send', note: 'awaitsReply true with non-empty text; keep the request reference' },
            { operation: 'agent.state.get', note: 'the sender is waiting; reason.waitingOn names who and the reference' },
            { operation: 'room.withdraw', note: 'end the wait when it no longer matters' },
            { operation: 'room.reconcile', note: 'start what is owed after a stop; needs writer authority' },
        ] },
    { name: 'write in a shared folder', steps: [
            { operation: 'room.claim', note: 'claim the globs you will write' },
            { operation: 'room.release', note: 'give the claim back when done' },
        ] },
    { name: 'close work', steps: [
            { operation: 'room.progress', note: 'see each member\'s budget and latest line' },
            { operation: 'room.close', note: 'history is kept; every member conversation ends' },
            { operation: 'room.verify', note: 'check the ledger chain' },
        ] },
];
/** Every code the engine can raise or serve. A code found in the engine (its lists, or a scan of its source) with no entry here fails a test. */
exports.ERROR_NOTES = {
    exact_session_unavailable: { meaning: 'Continuation cannot identify the exact native conversation or its binding no longer matches. No replacement conversation is started.', retry: 'look_first', next: 'Verify the stored provider identity and binding. Reconcile prior work before explicitly opening a separate conversation.', where: 'conversation' },
    delivery_journal_failed: { meaning: 'The delivery marker could not be persisted before dispatch. The turn was not sent.', retry: 'after_change', next: 'Repair storage access and re-read the conversation revision before trying again.', where: 'conversation' },
    stale_workspace: { meaning: 'The worktree changed since inspection.', retry: 'after_change', next: 'Inspect the declared worktree again before reconciliation.', where: 'job' },
    application_stopped: { meaning: 'Dispatch is fenced for this application.', retry: 'after_change', next: 'Wait for an authorized application resume.', where: 'operation' },
    reconciliation_required: { meaning: 'Outstanding executions have not been reconciled.', retry: 'look_first', next: 'Verify execution exit and workspace effects before resuming.', where: 'room' },
    stale_generation: { meaning: 'The control generation has changed since the caller observed it.', retry: 'after_change', next: 'Read room control status and issue a new signed request if appropriate.', where: 'room' },
    room_paused: { meaning: 'The room is fenced against new execution.', retry: 'after_change', next: 'Read control status and wait for an authorized resume.', where: 'room' },
    legacy_admission_quarantine: { meaning: 'A legacy admission record cannot be safely associated with its retry key.', retry: 'look_first', next: 'Inspect and reconcile the quarantined record before retrying.', where: 'operation' },
    receipt_corrupt: { meaning: 'The stored operation receipt is missing or damaged.', retry: 'look_first', next: 'Reconcile the recorded effects before retrying.', where: 'receipt' },
    exit_unverified: { meaning: 'Contained execution exit has not been verified, so workspace inspection is unavailable.', retry: 'look_first', next: 'Read the execution proof and reconcile before inspecting effects.', where: 'job' },
    workspace_undeclared: { meaning: 'The job did not declare a workspace to inspect.', retry: 'after_change', next: 'Identify the workspace and reconcile the effects explicitly.', where: 'job' },
    reconciliation_unsettled: { meaning: 'The workspace inspection operation has no completed receipt.', retry: 'look_first', next: 'Look up the inspection operation before deciding what to do next.', where: 'operation' },
    invalid_input: { meaning: 'The request does not match the operation\'s input: a wrong type, a missing field or an unknown field. Nothing ran and nothing was written.', retry: 'after_change', next: 'Fix the input from the operation\'s field list, then send again.', http: 400, where: 'operation' },
    output_contract_violation: { meaning: 'The operation ran and its result broke its declared output. The effect may have happened.', retry: 'look_first', next: 'operation.get with the key before any repeat; report it as an engine defect.', http: 500, where: 'operation' },
    unknown_operation: { meaning: 'The operation name is not in the registry.', retry: 'after_change', next: 'Read the operations section for the names.', where: 'operation' },
    capability_unavailable: { meaning: 'The engine does not offer this for this input in this build (for example agent state for a conversation).', retry: 'no', next: 'Use the supported form (a room member).', http: 400, where: 'operation' },
    capability_unknown: { meaning: 'The request names a weight, a family or a normalized effort for a connector that has no selection profile (grok), or an effort for a model whose reasoning levels are not known.', retry: 'after_change', next: 'Name an exact model and, if you need a level, nativeEffort.', http: 400, where: 'operation' },
    model_unavailable: { meaning: 'The model is not offered through this connector (antigravity offers only gemini-4-carbon, gemini-4-argon and gemini-4-hydrogen), even by exact name.', retry: 'after_change', next: 'Use one of the models the message lists, or a weight.', http: 400, where: 'operation' },
    payload_too_large: { meaning: 'The HTTP request body is over the body limit. Nothing was read past the limit.', retry: 'after_change', next: 'Send less, or raise the limit (see limits).', http: 413, where: 'server' },
    stale_session_revision: { meaning: 'Another writer changed the conversation after this writer read it. Nothing was written. The turn that was already answered is not to be run again.', retry: 'after_reading', next: 'Re-read the conversation (details.currentRevision) and continue from there.', http: 409, where: 'conversation' },
    conversation_busy: { meaning: 'The conversation is being written by another process for the whole wait. Nothing was written.', retry: 'yes', next: 'Try again shortly.', http: 503, where: 'conversation' },
    conversation_damaged: { meaning: 'The conversation record exists but cannot be used (does not parse, fails its shape check, or names another conversation). The file was left as it is.', retry: 'no', next: 'Repair the file by hand (details.file), or save over it with replaceDamaged, which moves it aside first.', http: 422, where: 'conversation' },
    conversation_unreadable: { meaning: 'The file system refused to read the conversation record. Nothing was changed.', retry: 'after_change', next: 'Fix the access to details.file and try again.', http: 500, where: 'conversation' },
    unauthorized: { meaning: 'A token is required and none was given, or the one given is not valid (bad signature, expired, wrong shape), or a signed webhook failed its check.', retry: 'after_change', next: 'Send a valid access token beside the input (see envelope).', http: 401, where: 'auth' },
    forbidden: { meaning: 'The token is valid but does not allow this: the action, the room, the sender name, the sandbox level, or its access to the room was revoked. Also: withdrawing a request you did not send.', retry: 'after_change', next: 'Use a token that allows it, or ask a principal.', http: 403, where: 'auth' },
    stale_head: { meaning: 'The post named expectSeq and the room has moved on. The post was not made.', retry: 'after_reading', next: 'room.read from your number, then decide again and post with the new expectSeq.', http: 400, where: 'room' },
    unknown_sender: { meaning: 'The sender is neither a member nor a principal of the room. The refusal is recorded in the room.', retry: 'after_change', next: 'Send as a member or a principal of the room.', http: 400, where: 'room' },
    stale_membership: { meaning: 'The membership id is not the current admission of that member (it was removed, or removed and added again).', retry: 'after_change', next: 'room.get to read the current membership id.', http: 400, where: 'room' },
    room_busy: { meaning: 'The room could not be read or its write lock was not obtained in time. Nothing was written.', retry: 'yes', next: 'Try again shortly.', http: 400, where: 'room' },
    aborted: { meaning: 'The request was cancelled while it waited for the room. Nothing was written.', retry: 'yes', next: 'Send again if it is still wanted.', where: 'room' },
    depth_exceeded: { meaning: 'The room would sit deeper than rooms may nest.', retry: 'no', next: 'Create the room from a shallower room.', http: 400, where: 'room' },
    ledger_corrupt: { meaning: 'The room ledger is damaged: nothing more is written until it is repaired.', retry: 'no', next: 'room.verify, then repair the ledger.', http: 400, where: 'room' },
    idempotency_conflict: { meaning: 'This retry key was already used for a different request. Nothing ran.', retry: 'no', next: 'Use a new key for a different request, or operation.get to see what the key did.', http: 409, where: 'operation' },
    outcome_unknown: { meaning: 'Delivery or an external effect may have begun, but the engine cannot establish or durably record its outcome. Automatic replay is blocked.', retry: 'look_first', next: 'Inspect the operation receipt, job or stored conversation and reconcile provider effects before deciding whether new work is safe.', http: 409, where: 'operation' },
    unsupported_confinement: { meaning: 'The provider\'s driver cannot hold exactly the access that was asked for: talk-only, a sandbox level (read-only needs a switch of the tool itself, or a tools-off run the driver really holds; a declared folder-only never satisfies it) or a confinement kind. The request is refused before anything launches or is admitted, never widened.', retry: 'after_change', next: 'Choose another provider, or a level the driver holds (see the access section).', http: 400, where: 'operation' },
    path_busy: { meaning: 'Another holder still holds an overlapping claim after waiting waitMs.', retry: 'yes', next: 'Try again later or claim other paths.', http: 400, where: 'lease' },
    fenced_out: { meaning: 'The claim or lease was taken over: this holder no longer holds it.', retry: 'no', next: 'Stop writing under it; claim again and re-check the files.', http: 400, where: 'lease' },
    lease_live: { meaning: 'Another holder holds the lease, or took it first.', retry: 'yes', next: 'Wait for it or for it to expire, then try again.', http: 400, where: 'lease' },
    takeover_failed: { meaning: 'The old holder\'s processes did not stop, so the lease was not taken over.', retry: 'look_first', next: 'Check what the old holder is still doing before trying again.', http: 400, where: 'lease' },
    sandbox_too_large: { meaning: 'The room folder is too large to copy into a member\'s own folder.', retry: 'after_change', next: 'Use a smaller folder or sharedCwd.', http: 400, where: 'room' },
    origin_not_allowed: { meaning: 'A browser page from an origin the server does not allow called it.', retry: 'after_change', next: 'List the origin in CALLMESH_ALLOWED_ORIGINS.', http: 403, where: 'server' },
    host_not_allowed: { meaning: 'The server is bound to this machine only and the request was addressed to another host name.', retry: 'after_change', next: 'Address it to a loopback name.', http: 403, where: 'server' },
    unknown_model: { meaning: 'The model is not in a fresh complete list of the provider\'s models. Raised when saving a name.', retry: 'after_change', next: 'Pick a model from callmesh_models, or save with force.', http: 400, where: 'names' },
    model_unverifiable: { meaning: 'The model could not be checked and strict mode refuses an unchecked model.', retry: 'after_change', next: 'Pass force to save it anyway.', http: 400, where: 'names' },
    framing_too_large: { meaning: 'A turn\'s fixed framing alone does not fit the provider\'s delivery limit, so the turn was refused before anything started. Recorded in the room as an error message with meta.code.', retry: 'after_change', next: 'Shorten the member\'s system instruction or the room\'s reply schema.', where: 'room' },
    key_collision: { meaning: 'A relaunch\'s key is already taken by a job that is not that relaunch. It was not adopted and nothing was started under it.', retry: 'look_first', next: 'Inspect the jobs under that key; room.reconcile once resolved.', where: 'room' },
    executor_error: { meaning: 'A job\'s handler failed. Carried in the job record\'s error, not thrown to the caller.', retry: 'look_first', next: 'Read the job (callmesh_job_status) and its message before deciding.', where: 'job' },
    spawn_failed: { meaning: 'A job\'s process could not be started. Carried in the job record.', retry: 'after_change', next: 'Read the job\'s message; fix the cause; start it again.', where: 'job' },
    cancelled: { meaning: 'The job was cancelled. Carried in the job record. Cancelling does not prove its effects were undone.', retry: 'look_first', next: 'Check the effects before starting it again.', where: 'job' },
    worker_lost: { meaning: 'The worker process stopped before the job finished. Carried in the job record; what it changed is not known.', retry: 'look_first', next: 'Check the effects before starting it again.', where: 'job' },
    unknown: { meaning: 'The error recorded in an unknown-outcome receipt when the failure carried no code.', retry: 'look_first', next: 'Read the receipt\'s message; operation.get.', where: 'receipt' },
    error: { meaning: 'The fallback code in a receipt or tool error when the thrown error carried none. Read the message.', retry: 'look_first', next: 'Read the message; operation.get if a retry key was used.', where: 'receipt' },
};
/** Codes that exist in the source only for tests. The guide does not describe them. */
exports.INTERNAL_ONLY_CODES = ['injected_crash', 'test_executable_forbidden'];
/** Refusals that carry no code: read the message. */
exports.UNCODED_REFUSALS = [
    'A post to a closed room: message \'Room "x" is closed\' (HTTP 400, no code).',
    'An unknown room or member on a read: message \'Unknown room: x\' or \'No member x\' (HTTP 404, no code).',
    'An unknown conversation on send or history: message \'Conversation "x" not found.\' (HTTP 404, no code); sending to a closed conversation is refused (HTTP 409, no code).',
    'A bad webhook body that is not JSON is invalid_input; a body over the limit is payload_too_large.',
];
// ---------------------------------------------------------------------------------------------------------------
// states
exports.AGENT_STATE_MEANINGS = {
    idle: 'no owed work and no outstanding blocking request',
    working: 'owed work (an admitted job that has not finished) and no outstanding blocking request',
    waiting: 'an outstanding blocking request the member sent, whether or not it also has owed work',
};
exports.HEALTH_MEANINGS = {
    available: 'the member can take new work',
    silent: 'owed work and no event from the member within the silent interval; an observation, not proof of a stop',
    gone: 'membership revoked or conversation closed; never presented as an available idle member',
};
exports.JOB_STATE_MEANINGS = {
    queued: 'admitted, not started',
    running: 'started',
    done: 'finished with a result',
    failed: 'finished with an error (the job record carries its code)',
    cancelled: 'stopped on request; effects not proved undone',
    interrupted: 'stopped by something other than a request (for example the worker was lost)',
};
exports.CLOSE_CAUSE_MEANINGS = {
    answered: 'the party waited on answered the request',
    withdrawn: 'the sender or a principal withdrew it',
    recipient_revoked: 'the recipient was removed from the room',
    recipient_unavailable: 'the recipient could not be given a turn (its turn or try budget is spent, or the room is closed)',
    recipient_turn_interrupted: 'the recipient\'s turn died and could not be started again (not safe to repeat, or the relaunch limit is spent)',
    recipient_did_not_answer: 'the recipient was given a turn for the request and did not answer it (it passed, failed or was stopped)',
};
exports.STATE_RULES = [
    'Agent state is a pure function of recorded facts: owed work and outstanding blocking requests. The same records give the same state on every door and after a restart. No message text or progress text is an input.',
    'A read never starts, queues or relaunches a turn. Turns start from writes that create an obligation and from room.reconcile.',
    'A wait has no clock of its own: it ends from the state of what is waited on, as a recorded close with a cause. A host may set an expiry; none applies by default.',
    'A blocking request to an agent the engine can start is delivered: an idle recipient gets one turn to answer; a recipient mid-turn gets one follow-up turn that runs only if the request is still open when the current turn ends. Principals and external members are never started.',
    'An interrupted turn that still had owed work is relaunched up to the relaunch limit, and only when it is safe to repeat: the member runs without tools, or the host declares the work safe to replay. Otherwise its effects are recorded as unknown and every member waiting on it has its request closed with recipient_turn_interrupted.',
    'job.wait (callmesh_job_wait) is a caller\'s bounded wait on a job; it says nothing about any agent.',
    'The words idle, working and waiting mean agent state only. Job states keep their own words.',
];
// ---------------------------------------------------------------------------------------------------------------
// envelope, limits, selection, access, startup, protocol, unknowns
exports.ENVELOPE_RULES = {
    retryKey: {
        purpose: 'Send one for every call that changes state. The engine treats the same (caller, operation, key) as one effect, however many times and through whichever door it arrives.',
        repeatSameRequest: 'The first result comes back with deduplicated:true and nothing runs again. (A room post carries its own deduplicated flag in the same way.)',
        repeatDifferentRequest: 'Refused with idempotency_conflict; nothing runs.',
        repeatAfterUnknownOutcome: 'If the operation began to write and then failed, the repeat returns the recorded failure with deduplicated:true and outcome:"unknown" (HTTP 409); it is never run again under that key. If the engine stopped between the effect and its receipt, the repeat is refused with outcome_unknown.',
        howToLookUp: 'Read what became of a key with operation.get (tool callmesh_room_operation) before repeating a call whose answer you did not see. It answers completed, unknown or in_progress with the error and the message and job ids produced, or found:false.',
        notAKey: ['a JSON-RPC request id', 'a job id', 'an operation name', 'a transport request id (x-request-id)'],
        scope: 'Room operations keep keys per room (look one up inside the room that used it). Core calls keep their own stored receipts per key.',
    },
    accessToken: {
        purpose: 'Proves who is calling once the operator has minted a token. Without tokens switched on the engine is open; a token that is presented is always checked.',
        notInput: 'It is never part of the operation\'s input, never changes the input\'s digest and is never stored in a room.',
        mintedBy: 'callmesh room token --principal <name> on the machine that holds the engine\'s key. The first token switches tokens on for every door.',
        webhook: 'The signed webhook door carries no token: the body is signed with the engine\'s key (headers x-callmesh-timestamp and x-callmesh-signature, five-minute window, each signature accepted once).',
        bridgeApiKey: 'The HTTP bridge can also require an API key (CALLMESH_API_KEY) in the Authorization header. When it is set the header must be exactly that key, so a room token cannot also travel in that header over HTTP; send the token as _token over MCP instead.',
    },
};
exports.ACCESS_RULES = {
    talkOnly: 'A member is talk-only unless tools are switched on (toolless:false, command --tools). Talk-only removes the tool\'s ability to act where the provider\'s tool has a switch for it; a provider without one is refused when added without tools (unsupported_confinement).',
    isolated: 'A member requests isolation by default; its effect varies by provider. Own setup (isolated:false, command --not-isolated) does not request those isolation switches and widens the declared access (see the table). Members request hooks off, but hooks may still run where suppression is unsupported.',
    declaredIsNotSandbox: 'A declared access level is a declaration checked against what the provider\'s driver says it can enforce. folder-only and none are not operating-system sandboxes, and even os-sandbox is only as strong as the provider tool\'s own mechanism. Do not treat any declared level as containment.',
    tokenCeiling: 'A token names the widest sandbox it may ask for (maxSandbox, default workspace-write). A member added with a wider level is refused with forbidden.',
    controls: 'Six access controls travel with a request on every door that starts work (one-off call, conversation open, job start, dispatch, hand-off; room add and room create members take the same, with the room words sandbox and no-auto-grant): toolless, isolated, sandboxPolicy (read-only, workspace-write, danger-full-access), confinement (os-sandbox, folder-only, none), autoGrantPermissions and mcpServers. A job keeps them in its record and its worker launches with them. A record written before they existed names none and runs as before.',
    readOnly: 'A request for read-only is honoured exactly or refused with unsupported_confinement before anything launches. Only a tool with a switch of its own holds it (codex: --sandbox read-only; muse: its OS sandbox with write, shell and web tools disabled), or a tools-off run on a tool that really removes its tools. A declared folder-only never satisfies read-only: claude, agy, grok and kimi refuse it unless the call is also toolless (kimi cannot be toolless).',
    noBypass: 'When a request names read-only, workspace-write, or a confinement of os-sandbox or folder-only, no driver adds a permission-bypass or auto-approve flag, whatever autoGrantPermissions says. autoGrantPermissions: true together with one of those is refused as contradictory (invalid_input). A request that names no access control is launched as it always was. A room member added with tools keeps the grant that belongs to its documented tools mode.',
    workspaceWrite: 'workspace-write is held by the OS sandbox of codex and muse. On claude, agy, grok and kimi it means the tool is started in the working folder with no permission bypass: the receipt says working-folder, and that is not a write boundary.',
    unknownFields: 'A field the operation does not define (allowedTools, or a misspelled name) is invalid_input naming the field, before anything is admitted or launched: on the one-off call and the job start, on the command (an unknown flag), HTTP, MCP and the library. A wrong type, such as autoGrantPermissions given as the text false, is refused, never read as true. The retry key names, the old conversation spelling and the access token are accepted besides.',
    receipt: 'Every result that carries selection also carries access: { requested: { sandboxPolicy, confinement } (null where not named), inForce (read-only, workspace-write or danger-full-access), enforcement (driver-switch, working-folder or not-enforced), permissionsBypassed (true when the launch skips the tool permission prompts), mcpServers (names only) }. It is built from what the driver launches, never holds a command or an environment value, and a job keeps it in its record.',
    memberReach: 'A room member that names mcpServers (a command the engine runs) or any non-empty env (an environment can load code) counts as full-host for the token check: room.add and room.create need a token whose maxSandbox is full-host to carry them. MCP server environments are kept out of room and conversation records the same way a member env is; a job record keeps them as it keeps the job env, and every answer hides them.',
    folders: 'Each agent member works in its own folder <cd>/.room/<member>/ (a git worktree when cd is in a git repository, otherwise a copy) unless the room is created with sharedCwd, where every member works in cd itself.',
    claims: 'In a sharedCwd room, claim the paths you will write (room.claim) and release them (room.release). Claims make cooperating members take turns on overlapping paths across processes; posts and reads never wait on one. A claim is not a file permission: a process that ignores claims can still write.',
};
exports.SELECTION_FACTS = {
    doorsThatApplyTheRules: ['one-off call', 'conversation open', 'job start', 'room add and room create members', 'saved names', 'dispatch', 'hub handoff'],
    effortOnDoors: 'Every door that takes a model accepts effort as low, normal or high (any other word is invalid_input and the message names nativeEffort) and nativeEffort as a program\'s own level name. One resolver maps them to the program\'s own level; a driver launches what it is given and interprets nothing.',
    weightOnDoors: 'Every door that takes a model accepts weight (light, medium, heavy) and family (optional: a connector with one family uses it). model together with weight is refused; effort together with nativeEffort is refused. Defaults: medium weight and normal effort, only for a connector that has a profile.',
    modelOnDoors: 'model is an exact model. For antigravity it must be one of the three Gemini 4 models, else model_unavailable. For grok (no profile) an exact model and a nativeEffort work; a weight or an effort is capability_unknown.',
    rulesModule: 'src/selection/selection.ts holds the pure rules, src/selection/profiles.ts the owner-decided data (with its mapping revision) and src/selection/resolve.ts the one resolver every door calls.',
    difference: 'Records written before the selection contract (saved names, queued jobs, conversations, room members) hold the program\'s own level; they keep that meaning and are launched as they are. A record written now carries selectionContract 1.',
    rules: [
        'Effort: with the model\'s ordered levels (disabling words such as none or off removed), low is the first, normal the second (the first when there is one level), high the second from the top when more than three levels, otherwise the top. No levels or a model known to have none: effort is omitted and the receipt says collapsed. Unknown support is an error, not unsupported.',
        'Weight: a weight map has light, medium and heavy, each a non-empty model id; a one-model family maps all three to it. A weight needs a family; model and weight together are refused.',
        'Merge order, highest first: call, preset, saved name, connector defaults. The first layer that sets model or weight decides which kind of choice; family and effort come from the first layer that sets them; with nothing set, weight medium and effort normal.',
        'Receipt: requested layer, resolved model and effort, whether effort was omitted, whether the effort levels collapsed, and the mapping revision.',
        'Connectors: claude (weights haiku, sonnet, fable; opus by exact name), codex (gpt-6-luna, gpt-6.1-sol, gpt-6-astra; levels from the program\'s catalog), agy (gemini-4-hydrogen, gemini-4-argon, gemini-4-carbon only; the level is part of the model id), kimi (kimi-code/k3, kimi-code/k3.1-pro; its level cannot be set per run, so it is resolved and reported, not applied), muse (one model), grok (no profile).',
        'The receipt (selection on results): selectionContract, connector, requested, defaulted, resolved {model, logicalModel?, effort, effortOmitted}, collapsed, collapse {weight, effort}, effort {binding option|config|variant|not_settable|omitted, applied, mapped, note?}, mappingRevision.',
    ],
};
exports.STARTUP_NOTES = [
    { id: 'old_variable', when: 'A variable set under the engine\'s former prefix, with no twin under CALLMESH_.', whatToDo: 'Set the twin named in the message and remove the old variable. The process exits non-zero before anything starts; an old key or token is never dropped silently. The value is never printed.' },
    { id: 'two_state_folders', when: 'Both the current and the former default state folder exist and the current one carries no record of having been moved from the other.', whatToDo: 'Set CALLMESH_STATE_DIR to the folder you want, or remove or rename the one you do not want. The engine never chooses between them or merges them.' },
    { id: 'move_failed', when: 'The one-time move of the former state folder could not be verified byte for byte.', whatToDo: 'The former folder is untouched and the new one was not kept. Fix the cause named in the message and start again.' },
    { id: 'move_interrupted', when: 'A move was interrupted before it was verified and cannot be redone (the marker holds no record of the source, or the former folder is no longer complete).', whatToDo: 'Nothing was deleted. Restore the former folder, or set CALLMESH_STATE_DIR to the folder you want to use.' },
    { id: 'move_source_gone', when: 'The new folder is the unfinished result of a move and the folder it was copied from is gone.', whatToDo: 'Restore the former folder, or remove the new one if it holds nothing you need.' },
    { id: 'bridge_needs_key', when: 'The HTTP bridge is asked to bind beyond loopback with no API key.', whatToDo: 'Set CALLMESH_API_KEY, or bind to a loopback address.' },
];
exports.PROTOCOL_FACTS = {
    transports: [
        'MCP over stdio (callmesh mcp): newline-delimited JSON-RPC, or Content-Length framed; the server answers in the framing it was spoken to in.',
        'MCP over HTTP: POST /mcp on the bridge; one JSON-RPC request or an array of them; a notification is answered 202 with no body.',
    ],
    offers: 'Tools only. resources/list and prompts/list answer empty lists. Tool lists do not change while connected (listChanged false).',
    toolErrors: 'A tool error is a normal result with isError:true: the text is a JSON object {error, code?, details?} and structuredContent carries {error:{code, message, details?}}. A code that is missing reads as "error".',
    protocolErrors: 'JSON-RPC errors: -32700 parse error, -32601 unknown method, -32000 any other failure outside a tool call.',
    notSupported: 'Revisions after 2025-11-25 (such as per-request metadata and server/discover) are not supported.',
    structuredContent: 'A tool that declares an outputSchema is answered with structuredContent beside the text. Only callmesh_guide declares one today.',
};
exports.UNKNOWNS = [
    { about: 'other tool families', what: 'The jobs, names, models and extension tools are served by tools/list but are not described field by field here. Read their schemas from tools/list.' },
    { about: 'retry key retention', what: 'No code removes a retry key, but nothing promises how long one is kept. Do not rely on a key outliving a state folder.' },
    { about: 'handle-keyed records', what: 'The room ledger, progress record, locks, sessions and sandbox folders are keyed by handle, not by membership id. Behaviour when the same name is removed and added again while work is in flight is not guaranteed by this guide.' },
    { about: 'open conversation state', what: 'Agent state exists for room members only. For a conversation outside a room there is no state operation (capability_unavailable).' },
    { about: 'effort application', what: 'Which levels a model has comes from the owner-decided data and, for codex, the program\'s own catalog. Whether a provider tool accepts a level at run time is its own decision; the receipt records what the engine asked.' },
    { about: 'real provider behaviour', what: 'The guide is checked against the engine with fake providers. How each real provider tool behaves is not covered.' },
    { about: 'hosts that start rooms', what: 'The relaunch limit, the cycle caps and the agent-state intervals can be set by a host through library options; what a given host set is not visible through any door.' },
];
// ---------------------------------------------------------------------------------------------------------------
// the guide's own frame
exports.ENGINE_PURPOSE = 'Callmesh runs agent command-line tools (claude, codex, agy, grok, kimi, muse and extensions) on your behalf: single calls, retained conversations, background jobs and rooms where several agents and people talk and work together. This guide is the engine\'s own description of its words, operations, limits and recovery, served the same on every door.';
exports.HOW_TO_USE = [
    'Read the index first: it lists each section with its size in bytes. Fetch one section, or one term, alone.',
    'Fetch: command callmesh guide [section] or callmesh guide term <name> (--json for the object); MCP tool callmesh_guide with optional section or term; HTTP GET /guide, GET /guide/<section>, GET /guide/term/<name>; library buildGuide and answerGuide.',
    'contractRevision changes whenever any content of the guide changes. Cache by it; refetch when it differs.',
    'Three rules never to guess: use a retry key for anything that changes state and look it up before repeating; address members by exact name; read state from the engine, never infer it.',
];
exports.SECTION_SUMMARIES = {
    vocabulary: 'Every word the engine uses: meaning, how to use it correctly, what it is not, how it relates to other words.',
    operations: 'Every room and state operation and every core tool: names on each door, reads or changes, permission, inputs, results, errors, retry key. Also short flows.',
    envelope: 'The two fields beside an operation\'s input: the retry key and the access token. Where each travels on each door, what a repeat returns, how to look a key up. Permissions.',
    states: 'Agent state, health, job states, request close causes, the recovery messages the engine writes and the operations they offer.',
    errors: 'Every error code the engine raises: meaning, whether repeating is safe, the next step, the HTTP status.',
    limits: 'Every size, count and time the engine holds to, its default and the variable or option that changes it.',
    selection: 'How model and effort are chosen today, what the rules module defines, and which doors apply it.',
    access: 'Talk-only and tools, isolated and own setup, declared access levels and what each provider declares, claims on shared paths.',
    startup: 'The refusals a process can meet at start and what to do.',
    protocol: 'The MCP protocol versions answered, how an unknown one is answered, the initialize instructions, how tool errors look.',
    unknowns: 'What the guide does not know or does not cover, listed so nothing is invented.',
};
exports.PERMISSION_MEANINGS = {
    reader: 'anyone who can see the room',
    writer: 'a member or principal of the room',
    operator: 'the engine\'s operator',
};
exports.ERROR_SHAPES = {
    command: 'The command prints "callmesh: <message>" on stderr and exits 1. A conversation store error adds its code in brackets, or with --json one JSON object {error:{code,message,details?}} on stderr.',
    http: 'A JSON body {error, code?, details?} with the status in each code\'s entry.',
    mcp: 'A tool result with isError:true; the text is the JSON {error, code?, details?} and structuredContent is {error:{code, message, details?}}.',
    library: 'A thrown Error; OperationError and AuthError carry a code property.',
    rule: 'The same fault carries the same code on every door. Read the code, not the prose.',
};
// ---------------------------------------------------------------------------------------------------------------
// the text that frames the generated facts
exports.FRAME = {
    vocabularyNote: 'The engine says conversation (an older spelling, session, is still accepted) and member and membership. Where the model-routing text says connector the code says provider or extension; the entries say so rather than rename anything.',
    doors: {
        command: 'callmesh <command>; room operations are callmesh room <subcommand>. Flags are checked strictly: an unknown flag or a wrong value is invalid_input.',
        http: 'The local bridge (callmesh serve). Room routes are under /rooms; core tools have their own routes (see each tool).',
        mcp: 'Each room operation is one tool, callmesh_room_*; its arguments are the operation\'s input as it is, plus the two envelope fields.',
        webhook: 'Signed POST routes under /hooks for creating rooms and posting.',
        library: 'OPERATIONS in the registry, and the surfaces created by createFeatureSurfaces.',
        sameEverywhere: 'Every door turns its request into the same input object and admits it through one strict check: a wrong type, an unknown field or a missing field is refused with invalid_input before anything runs.',
    },
    corePermission: 'none: core tools take no room permission; the engine API key (if set) guards the HTTP bridge',
    providerField: 'A provider id: see callmesh_discover for the installed ones.',
    roomRetryKey: { http: 'Idempotency-Key header or operationKey body field', command: '--operation-id' },
    lookupInput: 'this operation reads a key: operationKey is its input, not a retry key for the lookup',
    retryKeyFields: {
        mcpNote: 'Beside the input, never inside it. A room post also has its own input fields idempotencyKey and operationId (the same key).',
        http: { rooms: ['Idempotency-Key header', 'operationKey body field'], call: ['idempotencyKey body field', 'operationId body field'] },
        command: { rooms: '--operation-id <key>', roomPost: '--idempotency-key <key>', call: ['--idempotency-key <key>', '--operation-id <key>'] },
        library: 'The same fields in the input; AdmissionStore.run for operations.',
    },
    tokenFields: { command: '--token <token>', http: 'Authorization: Bearer <token>', environment: 'CALLMESH_TOKEN on the command and for MCP when no field is given' },
    tokenClaims: ['principal', 'rooms (ids, names or *)', 'actions (post, send, steer, read, invite, remove, close, room:create or *)', 'maxSandbox', 'expiry'],
    permissionsNote: 'The permission is the role an operation needs. With tokens on, a token\'s actions and rooms decide what it may do; with them off the engine is open.',
    agentStateParts: ['state (with since and stateRevision, which rises on every change)', 'reason (engine, authoritative)', 'note (the agent\'s own words, advisory, untrusted)', 'health (engine, separate from state)'],
    recoveryWhat: 'When the engine closes a request for a cause other than answered or withdrawn it puts one recovery message in the waiting member\'s inbox and starts a turn for it. The text is a fixed template per cause filled with recorded facts, marked engine-authored. Each message offers next operations to choose from.',
    recoveryNote: 'inspect_effects is a step for you to do (look at what the interrupted turn changed), not a registry operation.',
    conversationState: 'A conversation is a saved record shared by the command, MCP and HTTP doors; it survives a server restart and exists while no process runs. Each send reports continuity (initial, native_resume or history_replayed). Read the room member\'s agent state or the job; do not infer liveness from the conversation.',
    retryMeaning: {
        yes: 'Repeating the same request is safe.',
        after_change: 'Nothing ran. Change something named in the next step, then send again.',
        after_reading: 'Nothing was written. Read the current state first, then decide again.',
        look_first: 'An effect may have happened. Look it up (operation.get, the job, the files) before any repeat.',
        no: 'Do not repeat.',
    },
    memberSandboxField: 'The member field sandbox takes read-only, workspace-write or full-host (full-host is danger-full-access); a level narrower than the switches give is invalid_input.',
    startupExit: 'A refusal at start prints its message on stderr and exits non-zero before anything runs.',
    unknownVersion: (newest) => `An initialize that asks for a version the server does not support, or names none, is answered with the newest supported (${newest}). The server never echoes an arbitrary version.`,
    discovery: {
        mcp: 'initialize carries the instructions; the tool callmesh_guide serves the guide',
        http: 'GET / points to GET /guide',
        command: 'callmesh with no arguments points to callmesh guide',
    },
};
// ---------------------------------------------------------------------------------------------------------------
// limits: the meaning of each, and what changes it. The values come from the code.
exports.LIMIT_NOTES = {
    requestBodyBytes: { meaning: 'The largest HTTP request body the bridge reads; a larger one is refused with payload_too_large (413).', change: { variable: 'CALLMESH_MAX_BODY_BYTES', option: 'BridgeServerOptions.maxBodyBytes' } },
    noteBytes: { meaning: 'A note, and the note taken from a blocking request\'s text, is cut to this many bytes. The request text itself follows the room\'s ordinary message limits.', change: { variable: 'CALLMESH_AGENT_NOTE_BYTES', option: 'agentState.noteMaxBytes' } },
    noteAgeSeconds: { meaning: 'A progress note older than this is left out.', change: { variable: 'CALLMESH_AGENT_NOTE_AGE_SECONDS', option: 'agentState.noteMaxAgeMs' } },
    silentSeconds: { meaning: 'Owed work and no event from the member for this long makes its health silent.', change: { variable: 'CALLMESH_AGENT_SILENT_SECONDS', option: 'agentState.silentMs' } },
    relaunchLimit: { meaning: 'How many times an interrupted turn that is safe to repeat is started again; the budget belongs to the original turn.', change: { option: 'agentState.relaunchLimit (host, library)' } },
    cycleCheckEdges: { meaning: 'Most wait edges one settle searches for a cycle of members waiting on each other.', change: { option: 'agentState.maxEdges (host, library)' } },
    cycleCheckSearchSteps: { meaning: 'Most steps the cycle search takes in one settle. When a cap is hit one event says so.', change: { option: 'agentState.maxSearchSteps (host, library)' } },
    cycleWarnings: { meaning: 'Most wait_cycle events one settle writes.', change: { option: 'agentState.maxWarnings (host, library)' } },
    reasonListEntries: { meaning: 'Most owed jobs or waited-on entries one reason lists.', change: {} },
    lockLeaseSeconds: { meaning: 'How long a claim or lease is held without being renewed; the holder renews it while it lives and a lease whose holder is gone is dropped.', change: { option: 'leaseMs on a path lease (library)' } },
    lockRenewSeconds: { meaning: 'How often a holder renews its lease at most.', change: {} },
    claimWaitMs: { meaning: 'How long room.claim waits for an overlapping claim before path_busy.', change: { input: 'waitMs on room.claim' } },
    memberTurns: { meaning: 'Turns a member may take in a room. A person @-mentioning the member raises its cap by 1.', change: { input: 'caps.turns on a member' } },
    memberTries: { meaning: 'Failed tries a member may have.', change: { input: 'caps.tries on a member' } },
    memberMinutesPerTurn: { meaning: 'Minutes one turn may take.', change: { input: 'caps.minutes on a member' } },
    roomHops: { meaning: 'Most agent turns one post may trigger.', change: { input: 'maxHops on room.create' } },
    roomDepth: { meaning: 'How deep rooms may nest (the root is level 1).', change: {} },
    messageBytesInPrompt: { meaning: 'The longest single message pasted into a member\'s prompt; the rest is cut with a note.', change: {} },
    longPromptLimit: { meaning: 'The longest prompt passed to a provider tool as one command-line argument; longer travels another way.', change: { variable: 'CALLMESH_LONG_PROMPT_LIMIT' } },
    stopGraceMs: { meaning: 'How long a stopped process gets to end by itself before its whole process tree is killed.', change: { variable: 'CALLMESH_STOP_GRACE_MS', option: 'stopGraceMs on a build' } },
    webhookWindowSeconds: { meaning: 'How far a signed webhook\'s timestamp may be from now.', change: {} },
};
//# sourceMappingURL=guide-data.js.map