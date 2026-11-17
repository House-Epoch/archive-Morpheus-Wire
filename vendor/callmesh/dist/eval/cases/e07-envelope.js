"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.e07 = void 0;
const fs = __importStar(require("fs"));
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const room_manager_1 = require("../../rooms/room-manager");
const router_1 = require("../../router");
const conformance_1 = require("../../extensions/conformance");
const interaction_composer_1 = require("../../core/interaction-composer");
const media_manager_1 = require("../../media/media-manager");
/**
 * E7 (step 2, R9): every turn fits its envelope, and what was left out is accounted for.
 *  (a) every registered driver declares deliveryLimit() = {promptRoute, maxArgvChars, systemOnArgv, launcherPath};
 *      a driver without it fails the contract check
 *  (b) a 27,253-char turn on an argv route (maxArgvChars 24,000) is refused framing_too_large before dispatch:
 *      no process, no try spent, no cursor moved, a ledger note carrying a ContextReceipt.
 *      A flood (6 x 16 KiB inbox, 25 x 32 KiB history, 2 x 16 KiB queued steers) packs every turn into
 *      <= 24,000 chars and <= 65,536 UTF-8 bytes and drains across turns without a throw.
 *      (Claret's sketch was 20 x 16K / 100 x 8K / 5 x 16K: 125 ledger appends at ~20 ms each plus ~25 drain turns,
 *      about 5 s on its own. These counts keep every property: history far over the envelope, more direct
 *      bytes than one turn holds so the drain spans turns, messages at the 16 KiB cut, both lanes in use.)
 *  (c) a CJK/emoji flood holds both units; a 30,000-char systemInstruction is refused at member-add with
 *      invalid_input on an argv route and on a systemOnArgv route; a short multiline prompt through grok.cmd/kimi.cmd
 *      never travels as an argument with a line break (Windows only)
 *  (d) receipt section bytes sum to the delivered turn and included + omitted == unseen; read from/to and seq return
 *      exact slices; omitted-range pointers only for tool-enabled seats; inbox #1 held while steer #2 is handled is
 *      still delivered; mergeRoom keeps the per-lane max and a legacy directSeq writer cannot move the lanes
 *
 * Engine seams (step 2), all on RoomManager unless named:
 *   new RoomManager({ ..., deliveryLimit: (member) => DeliveryLimit })   the packer clamps to it
 *   member-add refuses an oversize briefing with an Error code 'invalid_input'
 *   a refused turn appends a system message with meta.code === 'framing_too_large' and meta.contextReceipt
 *   every turn's receipt is on the ledger: meta.contextReceipt on the member's reply, or on a system note when
 *     nothing is posted: { sections: Record<string, number> (bytes), includedSeqs: number[],
 *     omittedRanges: [from, to][], route, stopReason? }
 *   read(roomId, { from, to }) and read(roomId, { seq }) return exact slices, oldest first
 *   RoomMember.inboxSeq / RoomMember.steerSeq are the split cursors; mergeRoom keeps the max of each
 */
const ARGV_LIMIT = { promptRoute: 'argv', maxArgvChars: 24_000, systemOnArgv: false, launcherPath: undefined };
const FILE_LIMIT = { promptRoute: 'file', maxArgvChars: 24_000, systemOnArgv: false, launcherPath: undefined };
const STDIN_SYS_ON_ARGV = { promptRoute: 'stdin', maxArgvChars: 24_000, systemOnArgv: true, launcherPath: undefined };
const MAX_BYTES = 65_536;
function recorder(seen, text = 'ok') {
    return async (req) => {
        seen.push({ member: req.member.name, prompt: req.prompt, system: req.systemInstruction });
        return { text };
    };
}
function manager(ctx, label, agentTurn, limits) {
    return new room_manager_1.RoomManager({
        stateDir: ctx.mkdir(label),
        agentTurn,
        // seam: the packer's limit for a member (its driver's deliveryLimit())
        deliveryLimit: (member) => limits[member.name] ?? FILE_LIMIT,
    });
}
const kib = (n, ch = 'a') => ch.repeat(n * 1024);
const receiptsOf = (msgs, member) => msgs.filter((m) => m.meta?.contextReceipt && (!member || m.from === member || m.meta?.member === member)).map((m) => m.meta.contextReceipt);
/** Chars carried on argv for a route: the whole turn on argv, the briefing on systemOnArgv, nothing otherwise. */
function argvCarried(limit, s) {
    if (limit.promptRoute === 'argv')
        return s.prompt.length + s.system.length;
    return limit.systemOnArgv ? s.system.length : 0;
}
async function partA(problems) {
    const router = new router_1.CallmeshRouter();
    for (const id of router.listProviders()) {
        const d = router.getProvider(id);
        if (typeof d.deliveryLimit !== 'function') {
            problems.push(`(a) driver ${id} has no deliveryLimit()`);
            continue;
        }
        const lim = d.deliveryLimit();
        for (const k of ['promptRoute', 'maxArgvChars', 'systemOnArgv', 'launcherPath']) {
            if (!lim || !(k in lim))
                problems.push(`(a) driver ${id} deliveryLimit() lacks ${k}`);
        }
        if (lim && !['argv', 'file', 'stdin'].includes(lim.promptRoute))
            problems.push(`(a) driver ${id} promptRoute ${lim.promptRoute}`);
    }
    const claude = router.getProvider('claude');
    const bare = Object.create(Object.getPrototypeOf(claude));
    Object.assign(bare, claude);
    bare.deliveryLimit = undefined;
    if (!(0, conformance_1.staticContractProblems)(bare).some((p) => /deliveryLimit/.test(p)))
        problems.push('(a) a driver without deliveryLimit passes the contract check');
}
async function partB(ctx, problems) {
    // the wedge: a 20,000-char instruction (fits at add) plus a 7,253-char addressing post = a 27,253-char turn
    const fake = ctx.fakeAgentTurn(() => ({ reply: 'should not run' }));
    const mgr = manager(ctx, 'wedge', fake, { kim: ARGV_LIMIT });
    const room = mgr.create({ name: 'wedge', principals: ['eve'], supervisor: { enabled: false } });
    try {
        mgr.addMember(room.id, { name: 'kim', provider: 'kimi', systemInstruction: 'i'.repeat(20_000) });
    }
    catch (err) {
        problems.push(`(b) setup: a 20,000-char instruction was refused at add (${err.message.slice(0, 80)})`);
        return;
    }
    const before = mgr.get(room.id).members.find((m) => m.name === 'kim');
    const trigger = '@kim ' + 'w'.repeat(7_253 - 5);
    try {
        await mgr.post(room.id, { from: 'eve', text: trigger });
    }
    catch (err) {
        problems.push(`(b) the oversize turn threw instead of being refused: ${err.message.slice(0, 80)}`);
    }
    const after = mgr.get(room.id).members.find((m) => m.name === 'kim');
    if (fake.spawned.length)
        problems.push(`(b) the 27,253-char turn was dispatched (${fake.spawned.length} process)`);
    if ((after.usage?.tries ?? 0) !== (before.usage?.tries ?? 0))
        problems.push('(b) a try was spent on a framing refusal');
    for (const k of ['seenSeq', 'inboxSeq', 'steerSeq', 'directSeq']) {
        if ((after[k] ?? 0) !== (before[k] ?? 0))
            problems.push(`(b) cursor ${k} moved on a framing refusal`);
    }
    const note = mgr.read(room.id, { limit: 1000 }).find((m) => m.meta?.code === 'framing_too_large');
    if (!note)
        problems.push('(b) no ledger note with code framing_too_large');
    else if (!note.meta.contextReceipt)
        problems.push('(b) the framing_too_large note carries no contextReceipt');
    // the flood
    const seen = [];
    const mgr2 = manager(ctx, 'flood', recorder(seen), { kim: ARGV_LIMIT });
    const r2 = mgr2.create({ name: 'flood', principals: ['eve'], supervisor: { enabled: false }, maxCaps: { turns: 60, tries: 6, minutes: 60 } });
    mgr2.addMember(r2.id, { name: 'kim', provider: 'kimi', caps: { turns: 60 } });
    for (let i = 0; i < 25; i++)
        await mgr2.post(r2.id, { from: 'eve', text: `history ${i} ` + kib(32, 'h'), deliver: false });
    for (let i = 0; i < 6; i++)
        await mgr2.send(r2.id, { from: 'eve', to: 'kim', text: `inbox ${i} ` + kib(16, 'n') });
    for (let i = 0; i < 2; i++)
        await mgr2.steer(r2.id, { from: 'eve', to: 'kim', text: `steer ${i} ` + kib(16, 's'), waitMs: 0 });
    let turns = 0;
    let thrown = 0;
    for (; turns < 50 && mgr2.inbox(r2.id, 'kim').length > 0; turns++) {
        try {
            await mgr2.post(r2.id, { from: 'eve', text: `@kim next ${turns}` });
        }
        catch (err) {
            thrown++;
            if (thrown === 1)
                problems.push(`(b) flood turn threw: ${err.message.slice(0, 80)}`);
            break;
        }
    }
    if (mgr2.inbox(r2.id, 'kim').length > 0)
        problems.push(`(b) flood not drained after ${turns} turns (${mgr2.inbox(r2.id, 'kim').length} direct messages left)`);
    const overChars = seen.filter((s) => argvCarried(ARGV_LIMIT, s) > ARGV_LIMIT.maxArgvChars);
    const overBytes = seen.filter((s) => Buffer.byteLength(s.prompt + s.system, 'utf8') > MAX_BYTES);
    if (overChars.length)
        problems.push(`(b) ${overChars.length}/${seen.length} flood turns over 24,000 argv chars (max ${Math.max(...seen.map((s) => argvCarried(ARGV_LIMIT, s)))})`);
    if (overBytes.length)
        problems.push(`(b) ${overBytes.length}/${seen.length} flood turns over 65,536 bytes`);
}
async function partC(ctx, problems) {
    const seen = [];
    const mgr = manager(ctx, 'multibyte', recorder(seen), { kim: ARGV_LIMIT, fio: FILE_LIMIT, kim2: ARGV_LIMIT, cla2: STDIN_SYS_ON_ARGV });
    const room = mgr.create({ name: 'mb', principals: ['eve'], supervisor: { enabled: false } });
    mgr.addMember(room.id, { name: 'kim', provider: 'kimi' });
    mgr.addMember(room.id, { name: 'fio', provider: 'muse' });
    const cjk = '漢字かな😀'.repeat(2_400); // 14,400 UTF-16 units of 3- and 4-byte characters
    for (let i = 0; i < 10; i++)
        await mgr.post(room.id, { from: 'eve', text: `mb ${i} ${cjk}`, deliver: false });
    await mgr.post(room.id, { from: 'eve', text: '@kim @fio go' });
    const lim = { kim: ARGV_LIMIT, fio: FILE_LIMIT };
    for (const s of seen) {
        const bytes = Buffer.byteLength(s.prompt + s.system, 'utf8');
        if (bytes > MAX_BYTES)
            problems.push(`(c) ${s.member} multibyte turn is ${bytes} bytes`);
        if (argvCarried(lim[s.member], s) > 24_000)
            problems.push(`(c) ${s.member} multibyte turn carries ${argvCarried(lim[s.member], s)} argv chars`);
    }
    if (seen.length !== 2)
        problems.push(`(c) expected 2 multibyte turns, got ${seen.length}`);
    for (const [name, provider] of [['kim', 'kimi'], ['cla', 'claude']]) {
        try {
            mgr.addMember(room.id, { name: `${name}2`, provider, systemInstruction: 'z'.repeat(30_000) });
            problems.push(`(c) a 30,000-char systemInstruction was accepted for ${provider}`);
        }
        catch (err) {
            if ((0, seams_1.errorCode)(err) !== 'invalid_input')
                problems.push(`(c) 30,000-char systemInstruction for ${provider} refused without invalid_input (${err.message.slice(0, 60)})`);
        }
    }
    if (process.platform === 'win32') {
        const composer = new interaction_composer_1.InteractionComposer(new media_manager_1.MediaPathManager());
        const multi = ['line one', 'line two', 'line three'].join('\n');
        for (const id of ['grok', 'kimi']) {
            const router = new router_1.CallmeshRouter();
            const d = router.getProvider(id);
            const build = { id: `e7-${id}`, provider: id, mode: 'conversational', autoGrantPermissions: true };
            const turn = composer.prepareTurn(build, { userInput: multi }, 2, 'e7');
            const launcher = ['C:', 'tools', id, `${id}.cmd`].join('\\');
            let cmd;
            try {
                cmd = d.buildConversationalTurnCommand(launcher, build, turn, 'sess');
            }
            catch (err) {
                problems.push(`(c) ${id}.cmd multiline build threw: ${err.message.slice(0, 80)}`);
                continue;
            }
            if (cmd.args.some((a) => /[\r\n]/.test(a)))
                problems.push(`(c) ${id}.cmd: an argument carries a line break (cmd.exe cuts it)`);
            // an argument that is a file path, or (for a tool with no file option, kimi) a one-line pointer naming the file
            const holds = (p) => {
                try {
                    return fs.existsSync(p) && fs.statSync(p).isFile() && fs.readFileSync(p, 'utf8').includes('line three');
                }
                catch {
                    return false;
                }
            };
            const carried = (cmd.stdinText ?? '').includes('line three') || cmd.args.some((a) => holds(a) || [...a.matchAll(/"([^"\r\n]+)"/g)].some((m) => holds(m[1])));
            if (!carried)
                problems.push(`(c) ${id}.cmd: the last prompt line reaches the tool neither by stdin nor by a file`);
        }
    }
}
async function partD(ctx, problems) {
    // receipts and pointers
    const seen = [];
    const mgr = manager(ctx, 'receipt', recorder(seen), { tal: ARGV_LIMIT, too: ARGV_LIMIT });
    const room = mgr.create({ name: 'rc', principals: ['eve'], supervisor: { enabled: false } });
    mgr.addMember(room.id, { name: 'tal', provider: 'kimi' }); // talk-only (default)
    mgr.addMember(room.id, { name: 'too', provider: 'kimi', toolless: false });
    const firstSeq = mgr.get(room.id).lastSeq + 1;
    for (let i = 0; i < 12; i++)
        await mgr.post(room.id, { from: 'eve', text: `old ${i} ` + kib(8, 'o'), deliver: false });
    await mgr.post(room.id, { from: 'eve', text: '@tal @too go' });
    const msgs = mgr.read(room.id, { limit: 1000 });
    for (const name of ['tal', 'too']) {
        const s = seen.find((x) => x.member === name);
        const rc = receiptsOf(msgs, name)[0];
        if (!s) {
            problems.push(`(d) ${name} got no turn`);
            continue;
        }
        if (!rc) {
            problems.push(`(d) ${name}'s turn left no contextReceipt on the ledger`);
            continue;
        }
        const sum = Object.values(rc.sections || {}).reduce((a, b) => a + Number(b), 0);
        const pb = Buffer.byteLength(s.prompt, 'utf8');
        const tb = Buffer.byteLength(s.prompt + s.system, 'utf8');
        if (sum !== pb && sum !== tb)
            problems.push(`(d) ${name} receipt sections sum ${sum}, delivered turn is ${pb} (prompt) / ${tb} (with briefing) bytes`);
        const unseen = msgs.filter((m) => m.seq >= firstSeq && m.from !== name && m.kind !== 'inbox' && m.kind !== 'steer' && m.from === 'eve').map((m) => m.seq);
        const included = new Set(rc.includedSeqs || []);
        const omitted = new Set();
        for (const [a, b] of rc.omittedRanges || [])
            for (let q = a; q <= b; q++)
                omitted.add(q);
        const overlap = [...included].filter((q) => omitted.has(q));
        const missing = unseen.filter((q) => !included.has(q) && !omitted.has(q));
        if (overlap.length)
            problems.push(`(d) ${name} receipt has ${overlap.length} seqs both included and omitted`);
        if (missing.length)
            problems.push(`(d) ${name} receipt accounts for neither ${missing.length} unseen seqs (first #${missing[0]})`);
        if (!omitted.size)
            problems.push(`(d) ${name}: 96 KiB of history to a 24,000-char seat omitted nothing`);
        const hasPointer = /--from\s+\d+\s+--to\s+\d+/.test(s.prompt);
        if (name === 'tal' && hasPointer)
            problems.push('(d) a talk-only seat was given read --from/--to pointers');
        if (name === 'too' && omitted.size && !hasPointer)
            problems.push('(d) a tool-enabled seat got no read --from/--to pointer for its omitted range');
    }
    // exact-range reads
    try {
        const a = firstSeq + 3;
        const b = firstSeq + 7;
        const slice = mgr.read(room.id, { from: a, to: b });
        const one = mgr.read(room.id, { seq: a + 1 });
        if (slice.map((m) => m.seq).join() !== [a, a + 1, a + 2, a + 3, a + 4].join())
            problems.push(`(d) read from ${a} to ${b} gave [${slice.map((m) => m.seq).join()}]`);
        if (one.length !== 1 || one[0].seq !== a + 1)
            problems.push(`(d) read seq ${a + 1} gave [${one.map((m) => m.seq).join()}]`);
    }
    catch (err) {
        problems.push(`(d) exact-range read threw: ${err.message.slice(0, 60)}`);
    }
    // inbox #1 held while steer #2 is handled
    let release;
    const gate = new Promise((r) => (release = r));
    const prompts = [];
    let calls = 0;
    const turn = async (req) => {
        prompts.push(req.prompt);
        calls++;
        if (calls === 1)
            await Promise.race([gate, new Promise((r) => req.signal?.addEventListener('abort', () => r(), { once: true }))]);
        return { text: 'ok' };
    };
    const mgr3 = manager(ctx, 'lanes', turn, {});
    const r3 = mgr3.create({ name: 'lanes', principals: ['eve'], supervisor: { enabled: false } });
    mgr3.addMember(r3.id, { name: 'ann', provider: 'claude' });
    const running = mgr3.post(r3.id, { from: 'eve', text: '@ann start' });
    for (let i = 0; i < 200 && calls === 0; i++)
        await new Promise((r) => setTimeout(r, 5));
    await mgr3.send(r3.id, { from: 'eve', to: 'ann', text: 'INBOX-ONE' });
    await mgr3.steer(r3.id, { from: 'eve', to: 'ann', text: 'STEER-TWO', waitMs: 2_000 });
    release();
    await running;
    if (!prompts.slice(1).some((p) => p.includes('INBOX-ONE'))) {
        await mgr3.post(r3.id, { from: 'eve', text: '@ann again' });
        if (!prompts.slice(1).some((p) => p.includes('INBOX-ONE')))
            problems.push('(d) inbox #1 held during steer #2 was never delivered');
    }
    // mergeRoom: per-lane max; a legacy directSeq writer cannot move the split lanes
    const base = { id: 'r', name: 'r', members: [{ name: 'm', seenSeq: 0, inboxSeq: 0, steerSeq: 0 }], lastSeq: 9 };
    const ours = JSON.parse(JSON.stringify(base));
    const theirs = JSON.parse(JSON.stringify(base));
    ours.members[0].inboxSeq = 1;
    ours.members[0].steerSeq = 4;
    theirs.members[0].inboxSeq = 3;
    theirs.members[0].steerSeq = 2;
    (0, room_manager_1.mergeRoom)(ours, base, theirs);
    if (ours.members[0].inboxSeq !== 3 || ours.members[0].steerSeq !== 4) {
        problems.push(`(d) mergeRoom lanes gave inbox ${ours.members[0].inboxSeq}/steer ${ours.members[0].steerSeq}, expected 3/4`);
    }
    const ours2 = JSON.parse(JSON.stringify(base));
    ours2.members[0].inboxSeq = 5;
    ours2.members[0].steerSeq = 5;
    const legacy = { id: 'r', name: 'r', members: [{ name: 'm', seenSeq: 0, directSeq: 8 }], lastSeq: 9 };
    try {
        (0, room_manager_1.mergeRoom)(ours2, base, legacy);
        const m = ours2.members[0];
        if (m.inboxSeq !== 5 || m.steerSeq !== 5)
            problems.push(`(d) a legacy directSeq writer moved the lanes to ${m.inboxSeq}/${m.steerSeq}`);
        if (m.directSeq !== undefined)
            problems.push('(d) a legacy directSeq writer brought directSeq back');
    }
    catch {
        /* refusing the legacy writer outright is also correct */
    }
}
exports.e07 = {
    id: 'E7',
    step: 2,
    title: 'turn envelope: delivery limits, framing refusal, clamped flood, multibyte, receipts, split cursors',
    timeoutMs: 12_000,
    async run(ctx) {
        const problems = [];
        for (const part of [() => partA(problems), () => partB(ctx, problems), () => partC(ctx, problems), () => partD(ctx, problems)]) {
            const t0 = Date.now();
            try {
                await part();
                if (process.env.CALLMESH_EVAL_DEBUG)
                    console.error(`E7 part ${part.toString().slice(12, 18)} ${Date.now() - t0} ms`);
            }
            catch (err) {
                problems.push(`threw: ${err.message.slice(0, 100)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}${problems.length > 10 ? '; ...' : ''}`);
        return 'all four parts hold';
    },
};
//# sourceMappingURL=e07-envelope.js.map