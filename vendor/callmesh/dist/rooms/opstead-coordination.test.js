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
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const node_test_1 = require("node:test");
const assert = __importStar(require("node:assert/strict"));
const fs = __importStar(require("node:fs"));
const path = __importStar(require("node:path"));
const node_crypto_1 = require("node:crypto");
const opstead_contract_catalog_json_1 = __importDefault(require("./opstead-contract-catalog.json"));
const opstead_profiles_json_1 = __importDefault(require("./opstead-profiles.json"));
const opstead_profile_source_json_1 = __importDefault(require("./opstead-profile-source.json"));
const opstead_coordination_1 = require("./opstead-coordination");
const pin = (value) => ({ ref: value, revision: 'v1' });
const profileRevision = opstead_profile_source_json_1.default.sha256;
const meta = () => ({ schema: 'opstead-room.v1', name: 'room', scope: { domain: 'luna', subject: 'portal' }, work_ref: 'luna-1', purpose: 'review', goal: 'deliver', topic: 'contract', actor: 'Roxy', actor_instance: 'codex:1', plan: pin('plan'), policy: pin('policy'), shared_soul: pin('soul'), profile: { ref: 'red-room', revision: profileRevision, effort: 'high', weight: 'heavy_suitable' }, lead: 'Maomao', participants: [{ actor: 'Maomao', actor_instance: 'claude:1', actor_soul: pin('soul'), concerns: pin('concerns'), role: pin('lead'), model: pin('model'), connector: pin('claude'), policy: pin('policy'), requested_policy: { policyRef: 'policy', revision: 'v1', sandboxPolicy: 'read-only', confinement: 'os-sandbox' }, engine_member: { name: 'maomao', provider: 'claude', model: 'model', effort: 'high', sandbox: 'read-only', confinement: 'os-sandbox', toolless: true } }] });
(0, node_test_1.test)('room metadata pins all profiles and direction uses revision checks', () => {
    const original = (0, opstead_coordination_1.validateRoomMetadata)(meta());
    assert.equal(original.direction_revision, 0);
    const next = (0, opstead_coordination_1.updateRoomDirection)(original, 0, { topic: 'repair' });
    assert.equal(next.direction_revision, 1);
    assert.equal(next.goal, 'deliver');
    assert.throws(() => (0, opstead_coordination_1.updateRoomDirection)(next, 0, { goal: 'stale' }));
    assert.throws(() => (0, opstead_coordination_1.validateRoomMetadata)({ ...meta(), plan: { ref: 'no-revision' } }));
    assert.throws(() => (0, opstead_coordination_1.validateRoomMetadata)({ ...meta(), lead: 'Luna' }));
    const old = meta();
    delete old.participants[0].engine_member.toolless;
    assert.equal((0, opstead_coordination_1.validateRoomMetadata)(old).participants[0].engine_member.toolless, true);
});
(0, node_test_1.test)('closing is bounded once per participant, deadline and silent lead are explicit', () => {
    let s = (0, opstead_coordination_1.beginConclusion)({ deadline_ms: 1000, max_closing_turns: 2, participants: ['Maomao', 'Roxy'], lead: 'Maomao' }, 100);
    s = (0, opstead_coordination_1.reserveFinal)(s, 'Roxy', 'op-1', 200);
    assert.equal((0, opstead_coordination_1.reserveFinal)(s, 'Roxy', 'op-1', 201), s);
    assert.throws(() => (0, opstead_coordination_1.reserveFinal)(s, 'Roxy', 'op-2', 202));
    assert.throws(() => (0, opstead_coordination_1.reserveFinal)(s, 'Maomao', 'op-1', 202));
    assert.throws(() => (0, opstead_coordination_1.finishConclusion)(s, 999, ['event:1']));
    s = (0, opstead_coordination_1.completeFinal)(s, 'Roxy', 'op-1', 'receipt:1', 500);
    assert.throws(() => (0, opstead_coordination_1.completeFinal)(s, 'Roxy', 'op-1', 'receipt:2', 501));
    const report = (0, opstead_coordination_1.finishConclusion)(s, 1000, ['event:1']);
    assert.deepEqual(report.missing, ['Maomao']);
    assert.deepEqual(report.completed, [{ participant: 'Roxy', receipt_ref: 'receipt:1' }]);
    assert.equal(report.semantic_conclusion, null);
    assert.throws(() => (0, opstead_coordination_1.reserveFinal)(s, 'Maomao', 'op-3', 1000));
    assert.throws(() => (0, opstead_coordination_1.completeFinal)(s, 'Roxy', 'op-1', 'receipt:1', 1000));
});
(0, node_test_1.test)('unobserved reserved turn stays unknown; no fake conclusion on lead loss', () => {
    let s = (0, opstead_coordination_1.beginConclusion)({ deadline_ms: 100, max_closing_turns: 1, participants: ['Maomao', 'Roxy'], lead: 'Maomao' }, 1);
    s = (0, opstead_coordination_1.reserveFinal)(s, 'Maomao', 'op', 2);
    const report = (0, opstead_coordination_1.finishConclusion)(s, 100, ['state:unknown']);
    assert.deepEqual(report.unknown, ['Maomao']);
    assert.deepEqual(report.missing, ['Roxy']);
    assert.equal(report.semantic_status, 'not_produced');
});
(0, node_test_1.test)('semantic synthesis links only an observed lead final receipt', () => {
    let s = (0, opstead_coordination_1.beginConclusion)({ deadline_ms: 100, max_closing_turns: 1, participants: ['Maomao'], lead: 'Maomao' }, 1);
    s = (0, opstead_coordination_1.reserveFinal)(s, 'Maomao', 'lead-op', 2);
    s = (0, opstead_coordination_1.completeFinal)(s, 'Maomao', 'lead-op', 'lead-receipt', 3);
    assert.throws(() => (0, opstead_coordination_1.finishConclusion)(s, 4, [], { participant: 'Maomao', receipt_ref: 'other' }));
    const report = (0, opstead_coordination_1.finishConclusion)(s, 4, ['lead-receipt'], { participant: 'Maomao', receipt_ref: 'lead-receipt' });
    assert.equal(report.semantic_status, 'produced');
    assert.equal(report.semantic_conclusion?.receipt_ref, 'lead-receipt');
});
(0, node_test_1.test)('hold admission denies only explicit dependants when snapshot is complete and current', () => {
    const snapshot = { available: true, complete: true, revision: 'r1', current_revision: 'r1', work_refs: ['a', 'b', 'c', 'd'], dependencies: [{ type: 'blocks', prerequisite: 'a', dependent: 'b' }, { type: 'blocks', prerequisite: 'b', dependent: 'c' }, { type: 'related', prerequisite: 'a', dependent: 'd' }], holds: [{ kind: 'review_hold', lifecycle: 'pending', target: 'a', affected_dependants: ['b', 'c'], coverage: 'complete', dependency_snapshot: 'r1' }] };
    assert.equal((0, opstead_coordination_1.holdAdmission)('b', snapshot).decision, 'blocked');
    assert.equal((0, opstead_coordination_1.holdAdmission)('d', snapshot).decision, 'allowed');
    assert.equal((0, opstead_coordination_1.holdAdmission)('d', { ...snapshot, current_revision: 'r2' }).decision, 'unknown');
    assert.equal((0, opstead_coordination_1.holdAdmission)('d', { ...snapshot, available: false }).dispatch_allowed, false);
    assert.equal((0, opstead_coordination_1.holdAdmission)('d', { ...snapshot, holds: [{ ...snapshot.holds[0], coverage: 'incomplete' }] }).decision, 'allowed');
    assert.equal((0, opstead_coordination_1.holdAdmission)('c', { ...snapshot, holds: [{ ...snapshot.holds[0], coverage: 'incomplete' }] }).decision, 'blocked');
});
(0, node_test_1.test)('generated room artifacts match supplied canonical Portal catalogs', { skip: !process.env.OPSTEAD_CONTRACT_ROOT }, () => {
    const root = process.env.OPSTEAD_CONTRACT_ROOT;
    assert.deepEqual(opstead_contract_catalog_json_1.default, JSON.parse(fs.readFileSync(path.join(root, 'contract_catalog.json'), 'utf8')));
    assert.deepEqual(opstead_profiles_json_1.default, JSON.parse(fs.readFileSync(path.join(root, 'profiles.json'), 'utf8')));
    assert.equal(profileRevision, (0, node_crypto_1.createHash)('sha256').update(fs.readFileSync(path.join(root, 'profiles.json'))).digest('hex'));
});
//# sourceMappingURL=opstead-coordination.test.js.map