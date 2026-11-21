"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.BeadsCliSource = void 0;
exports.checkManagedHoldFence = checkManagedHoldFence;
exports.loadHoldSnapshot = loadHoldSnapshot;
exports.verifyHoldSnapshot = verifyHoldSnapshot;
exports.loadAffectedSnapshot = loadAffectedSnapshot;
/** Read a bounded, per-assignment Beads prerequisite closure. No local ledger.
 * CLI observations are non-atomic across stores; kernel generation fencing
 * applies to cooperating managed updates, not arbitrary external Beads writes. */
const node_child_process_1 = require("node:child_process");
const node_util_1 = require("node:util");
const node_crypto_1 = require("node:crypto");
const exec = (0, node_util_1.promisify)(node_child_process_1.execFile);
const PREFIX = 'opstead-review-hold.v1 ';
function checkManagedHoldFence(snapshot, expected, currentGeneration) {
    return snapshot.available && snapshot.complete && snapshot.work_ref === expected.work_ref && snapshot.revision === expected.snapshot_revision && snapshot.consistency === expected.consistency && Number.isSafeInteger(expected.generation) && expected.generation >= 0 && currentGeneration === expected.generation;
}
/** Concrete bounded read adapter. Its individual CLI calls are NOT an atomic snapshot. */
class BeadsCliSource {
    executable;
    cwd;
    constructor(executable, cwd) {
        this.executable = executable;
        this.cwd = cwd;
    }
    async capture() {
        const call = async (args) => { const result = await exec(this.executable, [...args, '--json', '--readonly'], { cwd: this.cwd, timeout: 30000, maxBuffer: 8 * 1024 * 1024, windowsHide: true }); return JSON.parse(result.stdout); };
        return { revision: 'unverified', consistent: false, admissionFence: false,
            show: async (ref) => { const data = await call(['show', ref]); if (!Array.isArray(data) || data.length !== 1 || data[0]?.id !== ref)
                throw new Error('Beads issue missing or ambiguous'); return data[0]; },
            comments: async (ref) => { const data = await call(['comments', ref]); if (!Array.isArray(data))
                throw new Error('invalid Beads comments'); return data; },
            dependents: async (ref) => { const data = await call(['dep', 'list', ref, '--direction', 'up', '--type', 'blocks']); if (!Array.isArray(data))
                throw new Error('invalid Beads dependents'); return data; },
            currentRevision: async () => null };
    }
}
exports.BeadsCliSource = BeadsCliSource;
function canonical(value) {
    if (Array.isArray(value))
        return '[' + value.map(canonical).join(',') + ']';
    if (value && typeof value === 'object') {
        const o = value;
        return '{' + Object.keys(o).sort().map(k => JSON.stringify(k) + ':' + canonical(o[k])).join(',') + '}';
    }
    return JSON.stringify(value);
}
function readHolds(target, comments) {
    const groups = new Map();
    const observed = new Map();
    for (const comment of comments) {
        if (typeof comment?.text !== 'string' || !comment.text.startsWith(PREFIX))
            continue;
        const event = JSON.parse(comment.text.slice(PREFIX.length));
        if (!event || event.target !== target || event.hold?.target !== target || event.hold.kind !== 'review_hold' || !/^[a-f0-9]{64}$/.test(event.operation_key_hash) || !/^[a-f0-9]{64}$/.test(event.payload_digest) || typeof comment.author !== 'string' || comment.author !== event.actor)
            throw new Error('invalid hold event');
        if ((0, node_crypto_1.createHash)('sha256').update(canonical(event.hold), 'utf8').digest('hex') !== event.payload_digest)
            throw new Error('hold payload digest mismatch');
        const id = event.hold_id || event.operation_key_hash;
        if (!/^[a-f0-9]{64}$/.test(id))
            throw new Error('invalid hold identity');
        const events = groups.get(id) || new Map();
        const prior = events.get(event.operation_key_hash);
        if (prior && canonical(prior) !== canonical(event))
            throw new Error('conflicting hold operation');
        events.set(event.operation_key_hash, event);
        groups.set(id, events);
        const evidence = { target, hold_id: id, operation_key_hash: event.operation_key_hash, payload_digest: event.payload_digest, comment_id: typeof comment.id === 'string' && comment.id ? comment.id : null, actor: event.actor, ...(event.previous_operation_key_hash ? { previous_operation_key_hash: event.previous_operation_key_hash } : {}) };
        const seen = observed.get(event.operation_key_hash);
        if (seen && seen.comment_id !== evidence.comment_id)
            throw new Error('duplicate hold operation requires reconciliation');
        observed.set(event.operation_key_hash, evidence);
    }
    const results = [];
    for (const [id, events] of groups) {
        const list = [...events.values()];
        const initial = list.filter(e => e.hold.lifecycle === 'pending' && e.operation_key_hash === id && !e.previous_operation_key_hash);
        if (initial.length !== 1)
            throw new Error('hold origin is missing or ambiguous');
        const releases = list.filter(e => e.hold.lifecycle === 'archived' && e.previous_operation_key_hash === initial[0].operation_key_hash);
        if (list.length !== 1 + releases.length || releases.length > 1)
            throw new Error('hold history is ambiguous');
        if (releases.length) {
            const release = releases[0].hold;
            if (release.resolution?.eligible_for_release !== true || !Array.isArray(release.resolution_evidence) || !release.resolution_evidence.length)
                throw new Error('hold release lacks evidence');
            results.push(release);
        }
        else
            results.push(initial[0].hold);
    }
    return { holds: results, events: [...observed.values()] };
}
const REF = /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$/;
function unavailable(workRef, reason) { return { work_ref: workRef, available: false, complete: false, revision: 'unknown', current_revision: 'unknown', work_refs: [], dependencies: [], holds: [], journal_events: [], admission_fence: false, consistency: 'unknown', reason }; }
async function loadHoldSnapshot(source, workRef, maxIssues = 100) {
    if (!REF.test(workRef) || !Number.isSafeInteger(maxIssues) || maxIssues < 1 || maxIssues > 500)
        return unavailable(workRef, 'invalid scope or limit');
    try {
        const scan = async (capture) => {
            const todo = [workRef];
            const visited = new Set();
            const edges = [];
            const holds = [];
            const journalEvents = [];
            const evidence = {};
            while (todo.length) {
                const id = todo.pop();
                if (visited.has(id))
                    continue;
                if (visited.size >= maxIssues)
                    throw new Error('prerequisite closure exceeds limit');
                const issue = await capture.show(id);
                if (issue.id !== id)
                    throw new Error('issue identity mismatch');
                visited.add(id);
                const comments = await capture.comments(id);
                const journal = readHolds(id, comments);
                holds.push(...journal.holds);
                journalEvents.push(...journal.events);
                evidence[id] = { issue, comments };
                if (issue.dependencies !== undefined && !Array.isArray(issue.dependencies))
                    throw new Error('invalid dependency list');
                for (const dep of issue.dependencies || []) {
                    if (!dep || !REF.test(dep.id) || typeof dep.dependency_type !== 'string')
                        throw new Error('invalid dependency');
                    if (dep.dependency_type === 'parent-child' || dep.dependency_type === 'related')
                        continue;
                    if (dep.dependency_type !== 'blocks')
                        throw new Error('unknown dependency type');
                    edges.push({ type: 'blocks', prerequisite: dep.id, dependent: id });
                    if (!visited.has(dep.id))
                        todo.push(dep.id);
                }
            }
            const revision = (0, node_crypto_1.createHash)('sha256').update(canonical(evidence), 'utf8').digest('hex');
            return { revision, work_refs: [...visited].sort(), dependencies: edges.sort((a, b) => (a.prerequisite + '\0' + a.dependent).localeCompare(b.prerequisite + '\0' + b.dependent)), holds, journal_events: journalEvents.sort((a, b) => (a.target + '\0' + a.operation_key_hash).localeCompare(b.target + '\0' + b.operation_key_hash)) };
        };
        const firstCapture = await source.capture();
        const first = await scan(firstCapture);
        const secondCapture = await source.capture();
        const second = await scan(secondCapture);
        if (first.revision !== second.revision)
            return unavailable(workRef, 'relevant Beads evidence changed during inspection');
        const atomic = firstCapture.consistent === true && secondCapture.consistent === true && !!firstCapture.revision && firstCapture.revision === secondCapture.revision && await secondCapture.currentRevision() === secondCapture.revision;
        const revision = atomic ? (0, node_crypto_1.createHash)('sha256').update(second.revision + '\0' + firstCapture.revision).digest('hex') : second.revision;
        return { work_ref: workRef, available: true, complete: true, ...second, revision, current_revision: revision, admission_fence: atomic && secondCapture.admissionFence === true, consistency: atomic ? 'atomic_snapshot' : 'non_atomic_verified', reason: atomic ? undefined : 'Two matching bounded reads; external Beads writes are not atomically fenced with engine dispatch.' };
    }
    catch (error) {
        return unavailable(workRef, error instanceof Error ? error.message : 'Beads unavailable');
    }
}
async function verifyHoldSnapshot(source, snapshot) {
    if (!snapshot.available || !snapshot.complete)
        return false;
    const current = await loadHoldSnapshot(source, snapshot.work_ref);
    return current.available && current.complete && current.revision === snapshot.revision;
}
async function loadAffectedSnapshot(source, target, maxIssues = 100) {
    const fail = (reason) => ({ target, available: false, complete: false, revision: 'unknown', affected_dependants: [], consistency: 'unknown', reason });
    if (!REF.test(target) || !Number.isSafeInteger(maxIssues) || maxIssues < 1 || maxIssues > 500)
        return fail('invalid scope or limit');
    try {
        const scan = async (capture) => {
            if (!capture.dependents)
                throw new Error('forward Beads dependency reader unavailable');
            const todo = [target];
            const graph = {};
            while (todo.length) {
                const id = todo.pop();
                if (Object.hasOwn(graph, id))
                    continue;
                if (Object.keys(graph).length >= maxIssues)
                    throw new Error('dependent closure exceeds limit');
                if ((await capture.show(id)).id !== id)
                    throw new Error('issue identity mismatch');
                const rows = await capture.dependents(id);
                if (!Array.isArray(rows))
                    throw new Error('invalid dependent list');
                const children = [];
                for (const row of rows) {
                    if (!row || !REF.test(row.id) || row.dependency_type !== 'blocks')
                        throw new Error('ambiguous dependency');
                    children.push(row.id);
                }
                graph[id] = [...new Set(children)].sort();
                todo.push(...children);
            }
            return graph;
        };
        const first = await scan(await source.capture());
        const second = await scan(await source.capture());
        if (canonical(first) !== canonical(second))
            return fail('blocking dependants changed during inspection');
        return { target, available: true, complete: true, revision: (0, node_crypto_1.createHash)('sha256').update(canonical(second), 'utf8').digest('hex'), affected_dependants: Object.keys(second).filter(x => x !== target).sort(), consistency: 'non_atomic_verified', reason: 'Two matching bounded reads; external Beads writes are not atomically fenced with engine dispatch.' };
    }
    catch (error) {
        return fail(error instanceof Error ? error.message : 'Beads unavailable');
    }
}
//# sourceMappingURL=opstead-beads.js.map