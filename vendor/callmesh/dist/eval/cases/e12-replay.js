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
exports.e12 = void 0;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const harness_1 = require("../harness");
const room_manager_1 = require("../../rooms/room-manager");
/**
 * E12 (step 8, R7): the ledger is the authority; room.json is a replayable snapshot.
 *  (a) delete room.json: a fresh RoomManager on the same stateDir rebuilds the room from messages.jsonl, with the
 *      same name, members, read cursors, principals and grants
 *  (b) tampering room.json (an added principal, changed grants) makes verify(room).ok false
 *  (c) a crash between the ledger append and the publish still delivers exactly one event per consumer: the
 *      consumer catches up from its ledger cursor
 *  (d) exact PASS grammar: a reply of exactly "PASS" posts nothing and wakes no one; "PASS!" and "PASS." are
 *      ordinary replies, posted intact
 *
 * Engine seams (step 8):
 *   RoomManager.create({ grants }) records `grants` (any JSON object) on room.grants; principals/grants/members/cursors
 *     are all ledger-derived, so they survive a missing room.json (the ledger carries a room-created/config event
 *     with them, and each change of them)
 *   a fresh RoomManager rebuilds a room whose room.json is gone, from messages.jsonl alone
 *   verify(roomId) compares room.json's principals and grants with the ledger replay; a difference gives ok:false
 *   RoomManager.catchUp(roomId, cursor): RoomMessage[]   every ledger message with seq > cursor, oldest first
 *   onMessage(room, message) is the publish hook; the engine never loses a message when it throws
 */
const GRANTS = { ann: ['read', 'write'], bob: ['read'] };
const quiet = async (req) => ({ text: req.member.name === 'ann' ? 'noted' : 'ok' });
function projection(room) {
    const r = room;
    return {
        name: r.name,
        lastSeq: r.lastSeq,
        closed: r.closed,
        principals: [...(r.principals || [])].sort(),
        grants: r.grants ?? null,
        members: r.members.map((m) => ({
            name: m.name, kind: m.kind, provider: m.provider, seenSeq: m.seenSeq, directSeq: m.directSeq ?? 0, inboxSeq: m.inboxSeq ?? 0, steerSeq: m.steerSeq ?? 0,
        })),
    };
}
function build(ctx, label, agentTurn, extra = {}) {
    const stateDir = ctx.mkdir(label);
    const mgr = new room_manager_1.RoomManager({ stateDir, agentTurn, ...extra });
    const room = mgr.create({
        name: label,
        principals: ['eve', 'zed'],
        supervisor: { enabled: false },
        grants: GRANTS,
        members: [{ name: 'ann', provider: 'claude' }, { name: 'bob', provider: 'claude' }],
    });
    return { stateDir, mgr, room };
}
async function partA(ctx, problems) {
    const { stateDir, mgr, room } = build(ctx, 'replay', quiet);
    if (JSON.stringify(room.grants) !== JSON.stringify(GRANTS))
        problems.push('(a) seam: create({ grants }) is not recorded on room.grants');
    await mgr.post(room.id, { from: 'eve', text: '@ann status?' });
    const before = JSON.stringify(projection(mgr.get(room.id)));
    if (!mgr.get(room.id).members.some((m) => m.seenSeq > 0))
        problems.push('(a) setup: no member cursor moved');
    fs.rmSync(path.join(stateDir, room.id, 'room.json'));
    const fresh = new room_manager_1.RoomManager({ stateDir, agentTurn: quiet });
    const rebuilt = fresh.get(room.id);
    if (!rebuilt) {
        problems.push('(a) with room.json deleted, a fresh manager found no room (not rebuilt from messages.jsonl)');
        return;
    }
    const after = JSON.stringify(projection(rebuilt));
    if (before !== after)
        problems.push(`(a) rebuilt room differs: before ${before.slice(0, 160)} / after ${after.slice(0, 160)}`);
}
async function partB(ctx, problems) {
    const { stateDir, mgr, room } = build(ctx, 'tamper', quiet);
    await mgr.post(room.id, { from: 'eve', text: 'hello', deliver: false });
    const file = path.join(stateDir, room.id, 'room.json');
    const original = fs.readFileSync(file, 'utf8');
    const baseline = new room_manager_1.RoomManager({ stateDir, agentTurn: quiet }).verify(room.id);
    if (!baseline.ok) {
        problems.push(`(b) setup: an untouched room does not verify (${baseline.reason})`);
        return;
    }
    const attempts = [
        ['an added principal', (j) => { j.principals = [...(j.principals || []), 'mal']; }],
        ['changed grants', (j) => { j.grants = { ...(j.grants || {}), mal: ['read', 'write', 'admin'] }; }],
    ];
    for (const [label, edit] of attempts) {
        const j = JSON.parse(original);
        edit(j);
        fs.writeFileSync(file, JSON.stringify(j, null, 2));
        const verdict = new room_manager_1.RoomManager({ stateDir, agentTurn: quiet }).verify(room.id);
        if (verdict.ok)
            problems.push(`(b) verify() passed a room.json with ${label}`);
        fs.writeFileSync(file, original);
    }
}
async function partC(ctx, problems) {
    const published = [];
    let calls = 0;
    const { mgr, room } = build(ctx, 'crash', quiet, {
        onMessage: (_r, m) => {
            calls++;
            if (calls === 2)
                throw new Error('crash before publish'); // the append is already on the ledger
            published.push(m);
        },
    });
    for (let i = 0; i < 3; i++)
        await mgr.post(room.id, { from: 'eve', text: `note ${i}`, deliver: false });
    const last = mgr.get(room.id).lastSeq;
    // the consumer accepts a message only in order and only once
    let cursor = 0;
    const accepted = [];
    const take = (m) => {
        if (m.seq === cursor + 1) {
            accepted.push(m.seq);
            cursor = m.seq;
        }
    };
    for (const m of published)
        take(m);
    const catchUp = mgr.catchUp;
    if (typeof catchUp !== 'function') {
        problems.push(`(c) seam missing: RoomManager.catchUp(roomId, cursor); the consumer is stuck at #${cursor} of ${last} after a publish crash`);
        return;
    }
    const missed = catchUp.call(mgr, room.id, cursor);
    for (const m of missed)
        take(m);
    for (const m of published)
        take(m);
    if (accepted.length !== last || accepted.some((s, i) => s !== i + 1))
        problems.push(`(c) consumer got [${accepted.join(',')}] for a ledger of ${last} messages`);
    const again = catchUp.call(mgr, room.id, last);
    if (again.length)
        problems.push(`(c) catchUp from the head returned ${again.length} message(s)`);
}
async function partD(ctx, problems) {
    const woken = [];
    const scripts = { one: 'PASS', two: 'PASS!', three: 'PASS.' };
    const turn = async (req) => {
        woken.push(req.member.name);
        const key = Object.keys(scripts).find((k) => req.prompt.includes(`round-${k}`));
        return { text: key ? scripts[key] : 'ok' };
    };
    const mgr = new room_manager_1.RoomManager({ stateDir: ctx.mkdir('pass'), agentTurn: turn });
    const room = mgr.create({ name: 'pass', principals: ['eve'], supervisor: { enabled: false }, members: [{ name: 'ann', provider: 'claude' }, { name: 'bob', provider: 'claude' }] });
    const run = async (key) => {
        const from = mgr.read(room.id, { limit: 1000 }).length;
        await mgr.post(room.id, { from: 'eve', text: `@ann round-${key}` });
        return mgr.read(room.id, { limit: 1000 }).slice(from).filter((m) => m.from === 'ann' || m.meta?.pass);
    };
    const exact = await run('one');
    if (exact.some((m) => m.kind === 'reply'))
        problems.push('(d) a reply of exactly "PASS" was posted');
    if (woken.includes('bob'))
        problems.push('(d) a PASS woke another member');
    for (const [key, text] of [['two', 'PASS!'], ['three', 'PASS.']]) {
        const got = await run(key);
        const reply = got.find((m) => m.kind === 'reply');
        if (!reply)
            problems.push(`(d) a reply of "${text}" was swallowed as a pass (nothing posted)`);
        else if (reply.text !== text)
            problems.push(`(d) a reply of "${text}" was posted as "${reply.text}"`);
    }
}
exports.e12 = {
    id: 'E12',
    step: 8,
    title: 'ledger authority: replay without room.json, tamper detection, publish-crash catch-up, exact PASS grammar',
    timeoutMs: 10_000,
    async run(ctx) {
        const problems = [];
        for (const part of [partA, partB, partC, partD]) {
            try {
                await part(ctx, problems);
            }
            catch (err) {
                problems.push(`threw: ${err.message.slice(0, 100)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}${problems.length > 10 ? '; ...' : ''}`);
        return 'replay, tamper check, catch-up and PASS grammar hold';
    },
};
//# sourceMappingURL=e12-replay.js.map