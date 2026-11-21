"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.RoomSupervisor = exports.VERDICT_SCHEMA = exports.SUPERVISOR_SYSTEM = exports.QUIET_REASON = exports.DEFAULT_MAX_CAPS = exports.DEFAULT_CAPS = void 0;
exports.parseCaps = parseCaps;
exports.clampCaps = clampCaps;
exports.parseVerdict = parseVerdict;
exports.detectSpiral = detectSpiral;
exports.hasWorkLines = hasWorkLines;
exports.supervisorPrompt = supervisorPrompt;
exports.joinFoundRuns = joinFoundRuns;
exports.DEFAULT_CAPS = { turns: 6, tries: 3, minutes: 30 };
/** The most any cap can be raised to, by mentions or by the supervisor */
exports.DEFAULT_MAX_CAPS = { turns: 20, tries: 6, minutes: 60 };
const VERDICTS = ['continue', 'tighten', 'extend', 'kill'];
/** Parses caps written as "turns=8,tries=2,minutes=30". Unknown keys are refused. */
function parseCaps(spec) {
    if (!spec || !spec.trim())
        return undefined;
    const out = {};
    for (const part of spec.split(',').map((p) => p.trim()).filter(Boolean)) {
        const m = /^(turns|tries|minutes)\s*=\s*(\d+(?:\.\d+)?)$/i.exec(part);
        if (!m)
            throw new Error(`Bad caps "${part}". Use turns=<n>,tries=<n>,minutes=<n>`);
        const n = Number(m[2]);
        if (!Number.isFinite(n) || n < 1 || (m[1].toLowerCase() !== 'minutes' && !Number.isInteger(n)))
            throw new Error(`Invalid cap ${m[1]}: use a value of at least 1; turns and tries must be whole numbers`);
        out[m[1].toLowerCase()] = n;
    }
    return out;
}
function clampCaps(caps, max = exports.DEFAULT_MAX_CAPS) {
    const pick = (k) => {
        const v = caps[k];
        const n = typeof v === 'number' && Number.isFinite(v) ? (k === 'minutes' ? v : Math.floor(v)) : exports.DEFAULT_CAPS[k];
        return Math.max(1, Math.min(max[k], n));
    };
    return { turns: pick('turns'), tries: pick('tries'), minutes: pick('minutes') };
}
/** Validates the model's answer into the fixed shape. Anything unreadable becomes "continue". */
function parseVerdict(raw, member) {
    let obj = raw;
    if (typeof raw === 'string') {
        const text = raw.trim();
        const start = text.indexOf('{');
        const end = text.lastIndexOf('}');
        try {
            obj = JSON.parse(start >= 0 && end > start ? text.slice(start, end + 1) : text);
        }
        catch {
            obj = undefined;
        }
    }
    if (!obj || typeof obj !== 'object' || !VERDICTS.includes(obj.verdict)) {
        return { member, verdict: 'continue', reason: 'supervisor answer unreadable; no change' };
    }
    const out = {
        member,
        verdict: obj.verdict,
        reason: String(obj.reason || obj.verdict).replace(/\s+/g, ' ').trim().slice(0, 120),
    };
    if ((obj.verdict === 'tighten' || obj.verdict === 'extend') && obj.new_caps && typeof obj.new_caps === 'object') {
        const caps = {};
        for (const k of ['turns', 'tries']) {
            const n = Number(obj.new_caps[k]);
            if (Number.isFinite(n) && n >= 1)
                caps[k] = Math.floor(n);
        }
        if (caps.turns !== undefined || caps.tries !== undefined)
            out.new_caps = caps;
    }
    return out;
}
/**
 * The plain check that runs before the model is asked: the same action repeated five times in the recent window
 * is a spiral, whatever the model would say.
 */
/** Progress lines for actions that only look: reading a file, searching, listing. */
const READ_ONLY_ACTION = /^(read|grep|glob|search|list|ls|view)\b\s*:/i;
function detectSpiral(events, repeats = 5, window = 20) {
    const counts = new Map();
    for (const ev of events.slice(-window)) {
        if (ev.kind !== 'doing')
            continue;
        // Looking is never a spiral: a long file is read in parts and every part reports the same line.
        // Only an action that changes or runs something is counted.
        if (READ_ONLY_ACTION.test(ev.text))
            continue;
        const key = ev.text.toLowerCase();
        const n = (counts.get(key) || 0) + 1;
        counts.set(key, n);
        if (n >= repeats)
            return ev.text;
    }
    return undefined;
}
/** The verdict reason for a member whose recent window holds no work line. */
exports.QUIET_REASON = 'quiet but alive: no work lines to judge; the time limit bounds it';
/**
 * True when the recent window holds at least one line a verdict can rest on: something the member did, said or
 * is waiting for. A window of heartbeats alone (or an empty one) is silence, and silence is never judged.
 */
function hasWorkLines(events, window = 20) {
    return events.slice(-window).some((ev) => ev.kind === 'doing' || ev.kind === 'found' || ev.kind === 'waiting');
}
exports.SUPERVISOR_SYSTEM = 'You supervise one AI agent working in a shared chat room. You see its recent progress lines (doing = a command or ' +
    'tool it ran, found = what it said, waiting = blocked on input, heartbeat = quiet but alive) and its budget. ' +
    'Decide one verdict: "continue" when it is making progress; "tighten" when it is drifting or slow and should get ' +
    'fewer turns or tries; "extend" when it is clearly progressing but its budget is nearly spent; "kill" only when it ' +
    'is stuck in a loop, repeating the same thing without progress, or badly over budget. Heartbeats between work ' +
    'lines are normal and never a reason to kill. Give new_caps (turns, tries) ' +
    'only with tighten or extend. Keep reason under 120 characters, plain words.';
exports.VERDICT_SCHEMA = {
    type: 'object',
    properties: {
        member: { type: 'string' },
        verdict: { type: 'string', enum: VERDICTS },
        reason: { type: 'string' },
        new_caps: {
            type: 'object',
            properties: { turns: { type: 'integer' }, tries: { type: 'integer' } },
            additionalProperties: false,
        },
    },
    required: ['member', 'verdict', 'reason'],
    additionalProperties: false,
};
function supervisorPrompt(req) {
    const b = req.budget;
    return [
        `Member: ${req.member}`,
        `Budget: turns ${b.turnsUsed}/${b.turnsCap}, tries ${b.triesUsed}/${b.triesCap}, minutes ${b.minutesUsed}/${b.minutesCap}`,
        'Recent progress (oldest first):',
        ...req.lines.map((l) => '- ' + l),
        'Answer with the JSON verdict.',
    ].join('\n');
}
/** Longest a joined run of fragments may be when shown to the model; the END is kept. */
const JOINED_FOUND_MAX = 600;
/**
 * Some tools stream one reply as many small text fragments, each recorded as its own `found` event. Read one by
 * one they look like repetition. A run of consecutive `found` events (nothing of another kind between them) is
 * joined into a single `found` event: texts trimmed, joined with one space, whitespace collapsed, and cut to the
 * last 600 characters (prefixed with an ellipsis) when longer.
 */
function joinFoundRuns(events) {
    const out = [];
    let run = [];
    let first;
    const flush = () => {
        if (!first)
            return;
        let text = run.join(' ').replace(/\s+/g, ' ').trim();
        if (text.length > JOINED_FOUND_MAX)
            text = '\u2026' + text.slice(-JOINED_FOUND_MAX);
        out.push({ ...first, text });
        run = [];
        first = undefined;
    };
    for (const ev of events) {
        if (ev.kind === 'found') {
            if (!first)
                first = ev;
            run.push(ev.text.trim());
        }
        else {
            flush();
            out.push(ev);
        }
    }
    flush();
    return out;
}
/**
 * Watches running members. For each, it asks after every `everyEvents` progress events or every `everyMs`, one
 * question at a time, and hands the verdict to `apply`.
 */
class RoomSupervisor {
    opts;
    everyEvents;
    everyMs;
    watched = new Map();
    constructor(opts) {
        this.opts = opts;
        this.everyEvents = Math.max(1, opts.everyEvents ?? 10);
        this.everyMs = Math.max(1000, opts.everyMs ?? 120_000);
    }
    watch(m) {
        const entry = { m, since: 0, busy: false, timer: undefined, stopped: false };
        this.watched.set(m.member, entry);
        entry.timer = setInterval(() => { void this.check(m.member); }, this.everyMs);
        entry.timer.unref?.();
        return {
            onEvent: (ev) => {
                if (ev.kind === 'supervisor' || entry.stopped)
                    return;
                entry.since++;
                if (entry.since >= this.everyEvents)
                    void this.check(m.member);
            },
            stop: () => {
                entry.stopped = true;
                if (entry.timer)
                    clearInterval(entry.timer);
                if (this.watched.get(m.member) === entry)
                    this.watched.delete(m.member);
            },
            check: () => this.check(m.member),
        };
    }
    /** Runs one check now. Returns the verdict applied, or undefined when a check was already running. */
    async check(member) {
        const entry = this.watched.get(member);
        if (!entry || entry.busy || entry.stopped)
            return undefined;
        entry.busy = true;
        entry.since = 0;
        try {
            const events = entry.m.events().filter((e) => e.kind !== 'supervisor');
            const spiral = detectSpiral(events);
            let verdict;
            if (spiral) {
                verdict = { member, verdict: 'kill', reason: `repeated the same action 5 times: ${spiral}`.slice(0, 120) };
            }
            else if (!this.opts.ask) {
                return undefined;
            }
            else if (!hasWorkLines(events, this.opts.window ?? 20)) {
                // Some tools report nothing until their turn ends. Quiet is not stuck: the turn's time limit and the
                // liveness check bound a member that has really hung, so the model is not asked to judge silence.
                verdict = { member, verdict: 'continue', reason: exports.QUIET_REASON };
            }
            else {
                const lines = joinFoundRuns(events).slice(-(this.opts.window ?? 20)).map((e) => `${e.kind}: ${e.text}`);
                let raw;
                let failed;
                try {
                    raw = await this.opts.ask({ member, lines, budget: entry.m.budget() });
                }
                catch (err) {
                    failed = err instanceof Error ? err.message : String(err);
                }
                verdict = failed !== undefined
                    ? { member, verdict: 'continue', reason: `supervisor unavailable: ${failed}`.slice(0, 120) }
                    : raw === undefined
                        ? { member, verdict: 'continue', reason: 'supervisor gave no answer; no change' }
                        : parseVerdict(raw, member);
            }
            if (entry.stopped)
                return undefined;
            await this.opts.apply(verdict);
            return verdict;
        }
        finally {
            entry.busy = false;
        }
    }
}
exports.RoomSupervisor = RoomSupervisor;
//# sourceMappingURL=room-supervisor.js.map