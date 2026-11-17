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
const node_test_1 = require("node:test");
const assert = __importStar(require("node:assert/strict"));
const node_crypto_1 = require("node:crypto");
const opstead_beads_1 = require("./opstead-beads");
const opstead_coordination_1 = require("./opstead-coordination");
const key = 'a'.repeat(64), releaseKey = 'b'.repeat(64), prefix = 'opstead-review-hold.v1 ';
function canonical(value) { if (Array.isArray(value))
    return '[' + value.map(canonical).join(',') + ']'; if (value && typeof value === 'object') {
    const o = value;
    return '{' + Object.keys(o).sort().map(k => JSON.stringify(k) + ':' + canonical(o[k])).join(',') + '}';
} return JSON.stringify(value); }
function event(hold, op, previous) { return { author: 'Roxy', text: prefix + JSON.stringify({ target: 'a', hold_id: key, operation_key_hash: op, ...(previous ? { previous_operation_key_hash: previous } : {}), payload_digest: (0, node_crypto_1.createHash)('sha256').update(canonical(hold)).digest('hex'), actor: 'Roxy', hold }) }; }
const held = { kind: 'review_hold', lifecycle: 'pending', target: 'a', coverage: 'complete', dependency_snapshot: 'old', affected_dependants: ['b', 'c'] };
class FakeSource {
    revision = 'r1';
    atomic = true;
    fence = true;
    visited = [];
    issues = { c: { id: 'c', dependencies: [{ id: 'b', dependency_type: 'blocks' }, { id: 'd', dependency_type: 'related' }] }, b: { id: 'b', dependencies: [{ id: 'a', dependency_type: 'blocks' }] }, a: { id: 'a' }, d: { id: 'd' } };
    records = { a: [event(held, key)], b: [], c: [], d: [{ text: 'broken unrelated' }] };
    async capture() { const rev = this.revision; return { revision: rev, consistent: this.atomic, admissionFence: this.fence, show: async (id) => { this.visited.push(id); if (!this.issues[id])
            throw new Error('missing'); return this.issues[id]; }, comments: async (id) => this.records[id] || [], dependents: async (id) => Object.values(this.issues).filter(i => i.dependencies?.some(d => d.id === id && d.dependency_type === 'blocks')).map(i => ({ id: i.id, dependency_type: 'blocks' })), currentRevision: async () => this.revision }; }
}
(0, node_test_1.test)('prerequisite-only closure blocks dependant and never reads unrelated holds', async () => {
    const source = new FakeSource();
    const s = await (0, opstead_beads_1.loadHoldSnapshot)(source, 'c');
    assert.deepEqual(s.work_refs, ['a', 'b', 'c']);
    assert.equal(source.visited.includes('d'), false);
    assert.equal((0, opstead_coordination_1.holdAdmission)('c', s).decision, 'blocked');
    assert.equal(await (0, opstead_beads_1.verifyHoldSnapshot)(source, s), true);
    source.revision = 'r2';
    assert.equal(await (0, opstead_beads_1.verifyHoldSnapshot)(source, s), false);
});
(0, node_test_1.test)('forward blocking closure is bounded and ignores related edges', async () => {
    const source = new FakeSource();
    const s = await (0, opstead_beads_1.loadAffectedSnapshot)(source, 'a');
    assert.equal(s.available, true);
    assert.deepEqual(s.affected_dependants, ['b', 'c']);
    assert.equal(s.consistency, 'non_atomic_verified');
    assert.equal((await (0, opstead_beads_1.loadAffectedSnapshot)(source, 'a', 2)).available, false);
});
(0, node_test_1.test)('linked release supersedes only its original hold, not independent holds', async () => {
    const source = new FakeSource();
    const released = { ...held, lifecycle: 'archived', resolution: { eligible_for_release: true }, resolution_evidence: ['receipt'] };
    source.records.a.push(event(released, releaseKey, key));
    const s = await (0, opstead_beads_1.loadHoldSnapshot)(source, 'c');
    assert.equal((0, opstead_coordination_1.holdAdmission)('c', s).decision, 'allowed');
    source.records.a.push(event({ ...released, resolution_evidence: ['other'] }, 'c'.repeat(64), key));
    assert.equal((await (0, opstead_beads_1.loadHoldSnapshot)(source, 'c')).available, false);
});
(0, node_test_1.test)('missing and truncated snapshots fail closed; unfenced reads remain explicitly non-atomic', async () => {
    const source = new FakeSource();
    assert.equal((await (0, opstead_beads_1.loadHoldSnapshot)(source, 'c', 2)).available, false);
    source.atomic = false;
    source.fence = false;
    const noFence = await (0, opstead_beads_1.loadHoldSnapshot)(source, 'c');
    assert.equal(noFence.available, true);
    assert.equal(noFence.admission_fence, false);
    assert.equal(noFence.consistency, 'non_atomic_verified');
    assert.equal(await (0, opstead_beads_1.verifyHoldSnapshot)(source, noFence), true);
    source.fence = true;
    delete source.issues.b;
    assert.equal((await (0, opstead_beads_1.loadHoldSnapshot)(source, 'c')).available, false);
});
//# sourceMappingURL=opstead-beads.test.js.map