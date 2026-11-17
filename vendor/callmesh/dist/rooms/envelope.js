"use strict";
/**
 * The turn envelope (R9). Every turn a member is sent fits its driver's delivery limit, and what was left out is
 * accounted for in a context receipt on the ledger.
 *
 *  - bytes(final composed turn: prompt + briefing) <= ENVELOPE_MAX_BYTES, always;
 *  - chars carried on the command line <= maxArgvChars: the whole turn on an argv route, the briefing when the
 *    driver puts it on argv (systemOnArgv), nothing on a file or stdin route.
 *
 * The overhead is reserved first: the briefing, the framing lines and the message that addressed the member are
 * never cut. When they alone do not fit, the turn is refused (framing_too_large) before anything is spawned. What is
 * left is filled in order: steers first, then direct messages oldest first (a direct message that does not fit waits
 * for the member's next turn), then room history newest first. History left out is named by range; a member with
 * tools gets the exact read command for it, a talk-only member only the range.
 */
Object.defineProperty(exports, "__esModule", { value: true });
exports.ENVELOPE_MAX_BYTES = void 0;
exports.packTurn = packTurn;
exports.briefingProblem = briefingProblem;
exports.ENVELOPE_MAX_BYTES = 65_536;
/** Room for the "not shown" lines (up to three), reserved before history is filled */
const omissionReserve = (roomName) => 3 * (170 + roomName.length);
const bytes = (s) => Buffer.byteLength(s, 'utf8');
function cutBytes(text, max, seq) {
    if (bytes(text) <= max)
        return text;
    let head = Buffer.from(text).subarray(0, Math.max(0, max)).toString('utf8');
    // a cut in the middle of a character leaves a replacement character: drop it
    head = head.replace(/�+$/, '');
    return `${head}\n[... ${bytes(text) - bytes(head)} more bytes of #${seq} not shown]`;
}
/** Cuts a line so it takes at most `chars` UTF-16 units and `maxBytes` bytes. */
function fitLine(line, chars, maxBytes, seq) {
    const marker = `\n[... cut; #${seq} has more]`;
    if (line.length <= chars && bytes(line) <= maxBytes)
        return line;
    let keep = Math.min(line.length, chars - marker.length);
    if (keep <= 40)
        return undefined;
    let out = line.slice(0, keep);
    while (bytes(out) + bytes(marker) > maxBytes && keep > 40) {
        keep = Math.floor(keep * 0.9);
        out = line.slice(0, keep);
    }
    if (keep <= 40)
        return undefined;
    // never end on half of a surrogate pair
    if (/[\uD800-\uDBFF]$/.test(out))
        out = out.slice(0, -1);
    return out + marker;
}
function ranges(seqs) {
    const sorted = [...new Set(seqs)].sort((a, b) => a - b);
    const out = [];
    for (const s of sorted) {
        const last = out[out.length - 1];
        if (last && s === last[1] + 1)
            last[1] = s;
        else
            out.push([s, s]);
    }
    return out;
}
function packTurn(input) {
    const { limit, system } = input;
    const sysBytes = bytes(system);
    const charCap = limit.promptRoute === 'argv' ? limit.maxArgvChars - system.length : Number.POSITIVE_INFINITY;
    const byteCap = exports.ENVELOPE_MAX_BYTES - sysBytes;
    const line = (m, label = '') => `[#${m.seq}] ${m.from}${label}: ${cutBytes(m.text, input.messageMaxBytes, m.seq)}`;
    // ---- overhead first: the framing, the trigger and the tail are never cut ----
    const trigger = input.history.find((m) => m.seq === input.triggerSeq);
    const triggerLine = trigger ? line(trigger) : undefined;
    const header = `New in room "${input.roomName}":`;
    const fixed = [header, ...(triggerLine ? [triggerLine] : []), ...input.tail];
    let usedChars = fixed.reduce((n, s) => n + s.length + 1, 0);
    let usedBytes = fixed.reduce((n, s) => n + bytes(s) + 1, 0);
    const sysOnArgvOver = limit.systemOnArgv && system.length > limit.maxArgvChars;
    const reserve = omissionReserve(input.roomName);
    if (usedChars + reserve > charCap || usedBytes + reserve * 3 > byteCap || sysOnArgvOver) {
        const sections = { briefing: sysBytes, framing: 0, trigger: triggerLine ? bytes(triggerLine) + 1 : 0 };
        sections.framing = usedBytes - sections.trigger;
        const turnChars = usedChars + system.length;
        const receipt = {
            sections,
            includedSeqs: [],
            omittedRanges: ranges(input.history.map((m) => m.seq)),
            route: limit.promptRoute,
            totalBytes: usedBytes + sysBytes,
            argvChars: limit.promptRoute === 'argv' ? turnChars : limit.systemOnArgv ? system.length : 0,
            stopReason: 'framing_too_large',
        };
        const why = sysOnArgvOver
            ? `the briefing alone is ${system.length} characters on the command line (limit ${limit.maxArgvChars})`
            : limit.promptRoute === 'argv' && usedChars + reserve > charCap
                ? `the briefing and the message that addressed it come to ${turnChars} characters on the command line (limit ${limit.maxArgvChars})`
                : `the briefing and the message that addressed it come to ${usedBytes + sysBytes} bytes (limit ${exports.ENVELOPE_MAX_BYTES})`;
        return { ok: false, receipt, reason: why };
    }
    usedChars += reserve;
    usedBytes += reserve * 3;
    const fits = (s) => usedChars + s.length + 1 <= charCap && usedBytes + bytes(s) + 1 <= byteCap;
    const take = (s) => {
        usedChars += s.length + 1;
        usedBytes += bytes(s) + 1;
    };
    const room = () => ({ chars: charCap - usedChars - 1, bytes: byteCap - usedBytes - 1 });
    // ---- steers that interrupted the previous attempt ----
    const steerLines = [];
    const steers = input.steersFirst || [];
    if (steers.length) {
        const head = `Steer (${steers.length}) - your previous turn was interrupted; follow this first:`;
        take(head + '\n');
        for (const s of steers) {
            const l = line(s, ' (steer)');
            const r = room();
            const got = fits(l) ? l : fitLine(l, r.chars, r.bytes, s.seq);
            if (!got)
                break;
            take(got);
            steerLines.push(got);
        }
        if (steerLines.length)
            steerLines.unshift(head);
    }
    // ---- direct messages, oldest first; one that does not fit waits for the next turn ----
    const directLines = [];
    const included = [];
    let inboxUpTo = 0;
    let steerUpTo = 0;
    let deferred = 0;
    const directHead = (n) => `Inbox (${n}):`;
    if (input.direct.length) {
        take(directHead(input.direct.length) + '\n'); // header plus the blank line after the block
        for (let i = 0; i < input.direct.length; i++) {
            const m = input.direct[i];
            const l = line(m, m.kind === 'steer' ? ' (steer)' : '');
            let got;
            if (fits(l))
                got = l;
            else if (!directLines.length) {
                const r = room();
                got = fitLine(l, r.chars, r.bytes, m.seq);
            }
            if (!got) {
                deferred = input.direct.length - i;
                break;
            }
            take(got);
            directLines.push(got);
            included.push(m.seq);
            if (m.kind === 'steer')
                steerUpTo = Math.max(steerUpTo, m.seq);
            else
                inboxUpTo = Math.max(inboxUpTo, m.seq);
        }
    }
    // ---- history, newest first ----
    const others = input.history.filter((m) => m.seq !== input.triggerSeq);
    const shown = new Map();
    if (triggerLine && trigger)
        shown.set(trigger.seq, triggerLine);
    for (let i = others.length - 1; i >= 0; i--) {
        const l = line(others[i]);
        if (!fits(l))
            break;
        take(l);
        shown.set(others[i].seq, l);
    }
    const omitted = others.filter((m) => !shown.has(m.seq)).map((m) => m.seq);
    const omittedRanges = ranges(omitted);
    const omissionLines = omittedRanges.slice(0, 2).map(([a, b]) => {
        const n = omitted.filter((s) => s >= a && s <= b).length;
        return input.toolEnabled
            ? `[${n} earlier message(s) not shown, #${a} to #${b}: read them with callmesh room read --room "${input.roomName}" --from ${a} --to ${b}]`
            : `[${n} earlier message(s) not shown, #${a} to #${b}]`;
    });
    if (omittedRanges.length > 2)
        omissionLines.push(`[${omittedRanges.length - 2} more gap(s) not shown]`);
    // ---- assemble in reading order ----
    const parts = [];
    const sect = {};
    const add = (s, section) => {
        parts.push(s);
        sect[section] = (sect[section] || 0) + bytes(s);
    };
    for (const s of steerLines)
        add(s, 'steers');
    if (steerLines.length)
        add('', 'steers');
    if (directLines.length) {
        add(directHead(directLines.length), 'inbox');
        for (const d of directLines)
            add(d, 'inbox');
        add('', 'inbox');
    }
    add(header, 'framing');
    for (const o of omissionLines)
        add(o, 'omitted');
    for (const m of input.history) {
        const l = shown.get(m.seq);
        if (!l)
            continue;
        add(l, m.seq === input.triggerSeq ? 'trigger' : 'history');
        included.push(m.seq);
    }
    for (const t of input.tail)
        add(t, 'framing');
    const prompt = parts.join('\n');
    // the newlines between parts belong to the framing, so the sections add up to the delivered turn exactly
    sect.framing = (sect.framing || 0) + Math.max(0, parts.length - 1);
    for (const k of Object.keys(sect))
        if (!sect[k])
            delete sect[k];
    if (sysBytes)
        sect.briefing = sysBytes;
    const receipt = {
        sections: sect,
        includedSeqs: included.sort((a, b) => a - b),
        omittedRanges,
        route: limit.promptRoute,
        totalBytes: bytes(prompt) + sysBytes,
        argvChars: limit.promptRoute === 'argv' ? prompt.length + system.length : limit.systemOnArgv ? system.length : 0,
    };
    if (deferred)
        receipt.deferredDirect = deferred;
    return { ok: true, prompt, receipt, inboxUpTo, steerUpTo };
}
/**
 * Checks a briefing at member-add: it must leave room for a turn on its route. Returns the reason it does not, or
 * undefined when it fits.
 */
function briefingProblem(system, limit) {
    const reserve = 1024;
    if ((limit.promptRoute === 'argv' || limit.systemOnArgv) && system.length > limit.maxArgvChars - reserve) {
        return `the briefing (system instruction and reply schema) is ${system.length} characters, and this member's tool takes it on the command line, which holds at most ${limit.maxArgvChars - reserve} here`;
    }
    if (bytes(system) > exports.ENVELOPE_MAX_BYTES - 4096) {
        return `the briefing (system instruction and reply schema) is ${bytes(system)} bytes; a turn holds at most ${exports.ENVELOPE_MAX_BYTES - 4096} bytes of briefing`;
    }
    return undefined;
}
//# sourceMappingURL=envelope.js.map