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
exports.AdmissionStore = void 0;
const opstead_coordination_1 = require("../rooms/opstead-coordination");
const lock_ticket_1 = require("../rooms/lock-ticket");
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const node_sqlite_1 = require("node:sqlite");
const effects_1 = require("./effects");
function validContainedObservations(value, launched) {
    if (!Number.isSafeInteger(launched) || launched < 1 || !Array.isArray(value) || value.length !== launched)
        return false;
    const ids = new Set();
    for (const o of value) {
        if (!o || o.status !== 'empty' || o.coverage !== 'windows-job' || typeof o.executionId !== 'string' || !/^[0-9a-f-]{36}$/i.test(o.executionId) || typeof o.cancelled !== 'boolean' || !Number.isSafeInteger(o.exitCode) || ids.has(o.executionId))
            return false;
        ids.add(o.executionId);
    }
    return true;
}
function coded(code, message) {
    return Object.assign(new Error(message), { code });
}
/** Tests only: the operation named here throws between its effect and its receipt (a crash at the worst moment). */
const CRASH_ENV = 'CALLMESH_EVAL_CRASH_AFTER_EFFECT';
class AdmissionStore {
    dir;
    database;
    activeCalls = 0;
    payloadDir;
    get db() {
        if (!this.database) {
            this.database = new node_sqlite_1.DatabaseSync(path.join(this.dir, 'kernel.sqlite'));
            this.database.exec('PRAGMA busy_timeout = 5000; PRAGMA foreign_keys = ON;');
        }
        return this.database;
    }
    constructor(dir) {
        this.dir = dir;
        fs.mkdirSync(dir, { recursive: true });
        this.payloadDir = path.join(dir, 'payloads');
        fs.mkdirSync(this.payloadDir, { recursive: true });
        this.database = new node_sqlite_1.DatabaseSync(path.join(dir, 'kernel.sqlite'));
        this.db.exec(`
      PRAGMA busy_timeout = 5000;
      PRAGMA journal_mode = WAL;
      PRAGMA synchronous = FULL;
      PRAGMA foreign_keys = ON;
      CREATE TABLE IF NOT EXISTS kernel_operations (
        operation_id TEXT PRIMARY KEY,
        principal TEXT NOT NULL,
        op TEXT NOT NULL,
        digest TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('intent','done','unknown','refused')),
        at TEXT NOT NULL,
        room TEXT,
        key_hash TEXT NOT NULL,
        receipt_path TEXT,
        error_json TEXT,
        failed_at TEXT,
        references_json TEXT NOT NULL DEFAULT '{"messageIds":[],"jobIds":[]}',
        attempt INTEGER NOT NULL DEFAULT 1
      );
      CREATE UNIQUE INDEX IF NOT EXISTS kernel_operations_key
        ON kernel_operations(principal, op, key_hash);
      CREATE TABLE IF NOT EXISTS kernel_outbox (
        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id TEXT NOT NULL UNIQUE,
        operation_id TEXT NOT NULL REFERENCES kernel_operations(operation_id),
        room TEXT,
        at TEXT NOT NULL,
        type TEXT NOT NULL,
        causation_id TEXT,
        payload_json TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS kernel_outbox_room_sequence ON kernel_outbox(room, sequence);
      CREATE TABLE IF NOT EXISTS kernel_room_control (
        room_id TEXT PRIMARY KEY,
        state TEXT NOT NULL CHECK (state IN ('running','pausing','paused')),
        generation INTEGER NOT NULL,
        operation_id TEXT NOT NULL,
        requested_at TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS kernel_membership_fences (room_id TEXT PRIMARY KEY, operation_id TEXT NOT NULL UNIQUE, expected_generation INTEGER NOT NULL, seat_digest TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS kernel_room_reservations (
        execution_id TEXT PRIMARY KEY, room_id TEXT NOT NULL, generation INTEGER NOT NULL,
        admitted_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS kernel_room_reservations_room ON kernel_room_reservations(room_id,generation);
      CREATE TABLE IF NOT EXISTS kernel_application_control (application_id TEXT PRIMARY KEY, state TEXT NOT NULL CHECK(state IN ('running','stopped')), generation INTEGER NOT NULL, operation_id TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS kernel_work_fences (work_ref TEXT PRIMARY KEY,generation INTEGER NOT NULL,state TEXT NOT NULL CHECK(state IN ('settled','pending')),transition_id TEXT);
      CREATE TABLE IF NOT EXISTS kernel_room_work (room_id TEXT PRIMARY KEY,work_ref TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS kernel_operation_application (operation_id TEXT PRIMARY KEY,application_id TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS kernel_hold_transitions (operation_id TEXT PRIMARY KEY REFERENCES kernel_operations(operation_id),target_ref TEXT NOT NULL,work_refs_json TEXT NOT NULL,event_digest TEXT NOT NULL,action TEXT NOT NULL,state TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS kernel_room_conclusion (room_id TEXT PRIMARY KEY, state_json TEXT NOT NULL, report_json TEXT, operation_id TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS kernel_job_reconciliations (job_id TEXT NOT NULL, operation_id TEXT PRIMARY KEY, observation_json TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS kernel_job_containment (job_id TEXT PRIMARY KEY, evidence_json TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS kernel_application_jobs (application_id TEXT NOT NULL, operation_id TEXT PRIMARY KEY REFERENCES kernel_operations(operation_id), job_id TEXT);
      CREATE TABLE IF NOT EXISTS kernel_application_rooms (application_id TEXT NOT NULL, room_id TEXT NOT NULL, PRIMARY KEY(application_id,room_id));
    `);
        this.transaction(() => {
            const columns = this.db.prepare('PRAGMA table_info(kernel_room_reservations)').all();
            if (!columns.some((c) => c.name === 'pid'))
                this.db.exec('ALTER TABLE kernel_room_reservations ADD COLUMN pid INTEGER');
            if (!columns.some((c) => c.name === 'start_ms'))
                this.db.exec('ALTER TABLE kernel_room_reservations ADD COLUMN start_ms INTEGER');
            if (!columns.some((c) => c.name === 'identity'))
                this.db.exec('ALTER TABLE kernel_room_reservations ADD COLUMN identity TEXT');
            if (!columns.some((c) => c.name === 'hold_evidence_json'))
                this.db.exec('ALTER TABLE kernel_room_reservations ADD COLUMN hold_evidence_json TEXT');
            if (!columns.some((c) => c.name === 'job_id'))
                this.db.exec('ALTER TABLE kernel_room_reservations ADD COLUMN job_id TEXT');
        });
        this.transaction(() => {
            const schema = this.db.prepare("SELECT sql FROM sqlite_master WHERE type='table' AND name='kernel_room_control'").get();
            if (!String(schema.sql).includes("'idle'") || !String(schema.sql).includes("'concluding'") || !String(schema.sql).includes("'stopped'")) {
                this.db.exec("CREATE TABLE kernel_room_control_new (room_id TEXT PRIMARY KEY, state TEXT NOT NULL CHECK (state IN ('idle','running','pausing','paused','interrupting','interrupted','stopping','stopped','concluding')), generation INTEGER NOT NULL, operation_id TEXT NOT NULL, requested_at TEXT NOT NULL)");
                this.db.exec('INSERT INTO kernel_room_control_new SELECT * FROM kernel_room_control');
                this.db.exec('DROP TABLE kernel_room_control');
                this.db.exec('ALTER TABLE kernel_room_control_new RENAME TO kernel_room_control');
            }
        });
        this.transaction(() => {
            const columns = this.db.prepare('PRAGMA table_info(kernel_application_jobs)').all();
            if (!columns.some(c => c.name === 'tree_exit'))
                this.db.exec('ALTER TABLE kernel_application_jobs ADD COLUMN tree_exit TEXT');
            if (!columns.some(c => c.name === 'observed_at'))
                this.db.exec('ALTER TABLE kernel_application_jobs ADD COLUMN observed_at TEXT');
            if (!columns.some(c => c.name === 'worker_pid'))
                this.db.exec('ALTER TABLE kernel_application_jobs ADD COLUMN worker_pid INTEGER');
            if (!columns.some(c => c.name === 'settled_by_reconciliation'))
                this.db.exec('ALTER TABLE kernel_application_jobs ADD COLUMN settled_by_reconciliation TEXT');
        });
        this.transaction(() => { const columns = this.db.prepare('PRAGMA table_info(kernel_application_control)').all(); if (!columns.some(c => c.name === 'changed_at'))
            this.db.exec('ALTER TABLE kernel_application_control ADD COLUMN changed_at TEXT'); });
        this.transaction(() => { const c = this.db.prepare('PRAGMA table_info(kernel_hold_transitions)').all(); if (!c.some(x => x.name === 'dependency_revision'))
            this.db.exec('ALTER TABLE kernel_hold_transitions ADD COLUMN dependency_revision TEXT'); if (!c.some(x => x.name === 'event_key_hash'))
            this.db.exec('ALTER TABLE kernel_hold_transitions ADD COLUMN event_key_hash TEXT'); if (!c.some(x => x.name === 'affected_revision'))
            this.db.exec('ALTER TABLE kernel_hold_transitions ADD COLUMN affected_revision TEXT'); });
        this.transaction(() => { const c = this.db.prepare('PRAGMA table_info(kernel_room_conclusion)').all(); if (!c.some(x => x.name === 'lead_start_at'))
            this.db.exec('ALTER TABLE kernel_room_conclusion ADD COLUMN lead_start_at INTEGER'); if (!c.some(x => x.name === 'lead_synthesis_ref'))
            this.db.exec('ALTER TABLE kernel_room_conclusion ADD COLUMN lead_synthesis_ref TEXT'); });
        this.migrateLegacyJson();
        this.close();
    }
    close() { this.database?.close(); this.database = undefined; }
    enterCall() { this.activeCalls++; }
    leaveCall() {
        this.activeCalls = Math.max(0, this.activeCalls - 1);
        if (this.activeCalls === 0)
            this.close();
    }
    transactionDepth = 0;
    transaction(run) {
        if (this.transactionDepth > 0)
            return run();
        this.db.exec('BEGIN IMMEDIATE');
        this.transactionDepth++;
        try {
            const result = run();
            this.db.exec('COMMIT');
            return result;
        }
        catch (error) {
            this.db.exec('ROLLBACK');
            throw error;
        }
        finally {
            this.transactionDepth--;
        }
    }
    immutablePayload(value) {
        const bytes = JSON.stringify({ schema: 1, defined: value !== undefined, value: value === undefined ? null : value });
        const digest = crypto.createHash('sha256').update(bytes).digest('hex');
        const file = path.join(this.payloadDir, `${digest}.json`);
        if (!fs.existsSync(file)) {
            const temp = `${file}.${process.pid}.${crypto.randomBytes(4).toString('hex')}.tmp`;
            const fd = fs.openSync(temp, 'wx', 0o600);
            try {
                fs.writeFileSync(fd, bytes, 'utf8');
                fs.fsyncSync(fd);
            }
            finally {
                fs.closeSync(fd);
            }
            try {
                fs.renameSync(temp, file);
            }
            catch (error) {
                try {
                    fs.unlinkSync(temp);
                }
                catch { /* already moved */ }
                if (!fs.existsSync(file))
                    throw error;
            }
        }
        return file;
    }
    appendEvent(operationId, room, type, payload, causationId) {
        this.db.prepare(`INSERT INTO kernel_outbox(event_id, operation_id, room, at, type, causation_id, payload_json)
      VALUES (?, ?, ?, ?, ?, ?, ?)`).run(crypto.randomUUID(), operationId, room ?? null, new Date().toISOString(), type, causationId ?? null, JSON.stringify(payload));
    }
    migrateLegacyJson() {
        this.db.exec('CREATE TABLE IF NOT EXISTS kernel_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)');
        const files = fs.readdirSync(this.dir).filter((name) => /^[a-f0-9]{64}\.json$/.test(name));
        this.transaction(() => {
            if (this.db.prepare("SELECT value FROM kernel_meta WHERE key = 'legacy_json_migrated'").get())
                return;
            this.db.exec(`CREATE TABLE IF NOT EXISTS kernel_quarantine (
        source_name TEXT PRIMARY KEY, content_hash TEXT NOT NULL, reason TEXT NOT NULL,
        principal TEXT, op TEXT, key_hash TEXT, at TEXT NOT NULL
      )`);
            const insert = this.db.prepare(`INSERT OR IGNORE INTO kernel_operations
        (operation_id, principal, op, digest, state, at, room, key_hash, receipt_path, error_json, failed_at, references_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`);
            for (const name of files) {
                let rec;
                const raw = fs.readFileSync(path.join(this.dir, name), 'utf8');
                const quarantine = (reason, value) => this.db.prepare(`INSERT OR REPLACE INTO kernel_quarantine
          (source_name,content_hash,reason,principal,op,key_hash,at) VALUES(?,?,?,?,?,?,?)`).run(name, crypto.createHash('sha256').update(raw).digest('hex'), reason, typeof value?.principal === 'string' ? value.principal : null, typeof value?.op === 'string' ? value.op : null, typeof value?.keyHash === 'string' && /^[a-f0-9]{64}$/.test(value.keyHash) ? value.keyHash : null, new Date().toISOString());
                try {
                    rec = JSON.parse(raw);
                }
                catch {
                    quarantine('legacy admission JSON is malformed; retry-key identity cannot be proven');
                    continue;
                }
                if (!rec || typeof rec.principal !== 'string' || typeof rec.op !== 'string' || typeof rec.digest !== 'string' ||
                    !['intent', 'done', 'unknown'].includes(rec.state) || typeof rec.at !== 'string' || !/^[a-f0-9]{64}$/.test(rec.keyHash || '')) {
                    quarantine('legacy admission fields or key hash are invalid; retry is held for repair', rec);
                    continue;
                }
                const operationId = rec.operationId || `op-${crypto.createHash('sha256').update(`${rec.principal}\n${rec.op}\n${rec.keyHash}`).digest('hex').slice(0, 32)}`;
                const receiptPath = rec.state === 'done' ? this.immutablePayload(rec.receipt) : null;
                const imported = insert.run(operationId, rec.principal, rec.op, rec.digest, rec.state, rec.at, rec.room ?? null, rec.keyHash, receiptPath, rec.error ? JSON.stringify(rec.error) : null, rec.failedAt ?? null, JSON.stringify(rec.references ?? { messageIds: [], jobIds: [] }));
                if (Number(imported.changes) === 1)
                    this.appendEvent(operationId, rec.room, 'operation.migrated', { operation: rec.op, priorState: rec.state, source: 'legacy-json' });
            }
            this.db.prepare("INSERT OR IGNORE INTO kernel_meta(key,value) VALUES ('legacy_json_migrated', ?)").run(new Date().toISOString());
        });
    }
    /** What a retry of this key is answered with, or undefined when the key was never seen. */
    answer(rec, digest) {
        if (rec.digest !== digest) {
            throw coded('idempotency_conflict', `Operation key already used for a different ${rec.op} (the input differs)`);
        }
        if (rec.state === 'done') {
            const r = rec.receipt;
            return (r && typeof r === 'object' && !Array.isArray(r) ? { ...r, deduplicated: true } : r);
        }
        if (rec.state === 'unknown') {
            const receipt = {
                deduplicated: true,
                outcome: 'unknown',
                operation: rec.op,
                error: rec.error ?? { code: 'unknown', message: 'the operation failed after it began to write' },
                failedAt: rec.failedAt ?? rec.at,
                references: rec.references ?? { messageIds: [], jobIds: [] },
            };
            return receipt;
        }
        if (rec.state === 'refused')
            throw coded(rec.error?.code || 'operation_refused', rec.error?.message || `The ${rec.op} was refused before any effect`);
        throw coded('outcome_unknown', `The ${rec.op} under this operation key was admitted but its outcome was never recorded; it is not run again`);
    }
    /** Runs `effect` once per (principal, op, key). `effect` marks its first write through the context it is given. */
    async run(p, effect) {
        this.enterCall();
        try {
            const keyHash = AdmissionStore.keyHash(p.key);
            const operationId = `op-${crypto.createHash('sha256').update(`${p.principal}\n${p.op}\n${keyHash}`).digest('hex').slice(0, 32)}`;
            const legacyName = crypto.createHash('sha256').update(`${p.principal}\n${p.op}\n${p.key}`).digest('hex') + '.json';
            const unkeyedQuarantine = this.db.prepare('SELECT source_name,reason FROM kernel_quarantine WHERE key_hash IS NULL AND source_name=? LIMIT 1').get(legacyName);
            if (unkeyedQuarantine)
                throw coded('legacy_admission_quarantine', `This legacy admission is quarantined for repair (${unkeyedQuarantine.reason})`);
            const heldQuarantine = this.db.prepare('SELECT source_name,reason FROM kernel_quarantine WHERE principal=? AND op=? AND key_hash=?').get(p.principal, p.op, keyHash);
            if (heldQuarantine)
                throw coded('legacy_admission_quarantine', `This retry key is held by quarantined legacy admission ${heldQuarantine.source_name}: ${heldQuarantine.reason}`);
            const seen = this.readOperation(p.principal, p.op, keyHash);
            if (seen && seen.state !== 'refused')
                return this.answer(seen, p.digest);
            const intent = {
                operationId,
                principal: p.principal, op: p.op, digest: p.digest, state: 'intent', at: new Date().toISOString(),
                ...(p.room ? { room: p.room } : {}), keyHash,
            };
            const inserted = this.transaction(() => {
                if (p.applicationId) {
                    const app = this.db.prepare('SELECT state FROM kernel_application_control WHERE application_id=?').get(p.applicationId);
                    if (app?.state === 'stopped')
                        throw coded('application_stopped', 'Application dispatch is stopped');
                }
                const prior = this.db.prepare('SELECT state,attempt FROM kernel_operations WHERE principal=? AND op=? AND key_hash=?').get(p.principal, p.op, keyHash);
                if (prior?.state === 'refused') {
                    const attempt = Number(prior.attempt || 1) + 1;
                    this.db.prepare(`UPDATE kernel_operations SET digest=?,state='intent',at=?,room=?,receipt_path=NULL,error_json=NULL,failed_at=NULL,references_json=?,attempt=?
          WHERE principal=? AND op=? AND key_hash=?`).run(p.digest, intent.at, p.room ?? null, JSON.stringify({ messageIds: [], jobIds: [] }), attempt, p.principal, p.op, keyHash);
                    this.appendEvent(operationId, p.room, 'operation.accepted', { operation: p.op, digest: p.digest, attempt });
                    return true;
                }
                const result = this.db.prepare(`INSERT OR IGNORE INTO kernel_operations
        (operation_id, principal, op, digest, state, at, room, key_hash, references_json)
        VALUES (?, ?, ?, ?, 'intent', ?, ?, ?, ?)`)
                    .run(operationId, p.principal, p.op, p.digest, intent.at, p.room ?? null, keyHash, JSON.stringify({ messageIds: [], jobIds: [] }));
                if (Number(result.changes) === 1) {
                    this.appendEvent(operationId, p.room, 'operation.accepted', { operation: p.op, digest: p.digest, attempt: 1 });
                    if (p.applicationId)
                        this.db.prepare('INSERT INTO kernel_application_jobs(application_id,operation_id) VALUES(?,?)').run(p.applicationId, operationId);
                    if (p.scopeApplication)
                        this.db.prepare('INSERT INTO kernel_operation_application(operation_id,application_id) VALUES(?,?)').run(operationId, p.scopeApplication);
                }
                return Number(result.changes) === 1;
            });
            if (!inserted) {
                // the same key arrived at the same moment through another door: that one runs, this one waits for its receipt
                for (let i = 0; i < 100; i++) {
                    const rec = this.readOperation(p.principal, p.op, keyHash);
                    if (rec && (rec.state !== 'intent' || rec.digest !== p.digest))
                        return this.answer(rec, p.digest);
                    await new Promise((r) => setTimeout(r, 50));
                }
                return this.answer(this.readOperation(p.principal, p.op, keyHash), p.digest);
            }
            const ctx = new effects_1.EffectContext(operationId);
            let value;
            try {
                value = await (0, effects_1.runWithEffects)(ctx, () => effect(ctx));
            }
            catch (err) {
                ctx.close();
                if (!ctx.started) {
                    // Preserve the refusal event and operation identity; a later attempt may reuse this key as before.
                    const e = err;
                    const error = { code: typeof e?.code === 'string' ? e.code : 'operation_refused', message: typeof e?.message === 'string' ? e.message : String(err) };
                    const failedAt = new Date().toISOString();
                    this.transaction(() => {
                        const row = this.db.prepare('SELECT attempt FROM kernel_operations WHERE operation_id=?').get(operationId);
                        this.db.prepare(`UPDATE kernel_operations SET state='refused',error_json=?,failed_at=? WHERE operation_id=?`)
                            .run(JSON.stringify(error), failedAt, operationId);
                        this.appendEvent(operationId, p.room, 'operation.refused', { error, attempt: Number(row?.attempt || 1) });
                    });
                    throw err;
                }
                // something was written: whether the rest happened is not known, so the key stays held with what is known
                const e = err;
                const error = { code: typeof e?.code === 'string' ? e.code : 'error', message: typeof e?.message === 'string' ? e.message : String(err) };
                const failedAt = new Date().toISOString();
                this.transaction(() => {
                    this.db.prepare(`UPDATE kernel_operations SET state='unknown', error_json=?, failed_at=?, references_json=? WHERE operation_id=? AND state<>'done'`)
                        .run(JSON.stringify(error), failedAt, JSON.stringify(ctx.references), operationId);
                    this.appendEvent(operationId, p.room, 'operation.unknown', { error, references: ctx.references });
                });
                throw err;
            }
            ctx.close();
            if (process.env[CRASH_ENV] === p.op)
                throw coded('injected_crash', `stopped between the effect and the receipt of ${p.op} (test hook)`);
            // the receipt is what the caller got, as it stood at that moment: the same value every retry is answered with
            value = value === undefined ? value : JSON.parse(JSON.stringify(value));
            const receiptPath = this.immutablePayload(value);
            this.transaction(() => {
                const existing = this.db.prepare('SELECT state FROM kernel_operations WHERE operation_id=?').get(operationId);
                if (existing?.state === 'done')
                    return;
                if (p.op === 'room.member.add' && p.room)
                    this.finalizeMembership(p.room, operationId);
                this.db.prepare(`UPDATE kernel_operations SET state='done', receipt_path=?, references_json=? WHERE operation_id=?`)
                    .run(receiptPath, JSON.stringify(ctx.references), operationId);
                this.appendEvent(operationId, p.room, 'operation.completed', { receiptAvailable: true, references: ctx.references });
            });
            return value;
        }
        finally {
            this.leaveCall();
        }
    }
    readOperation(principal, op, keyHash) {
        const row = this.db.prepare(`SELECT operation_id, principal, op, digest, state, at, room, key_hash, receipt_path, error_json, failed_at, references_json, attempt
      FROM kernel_operations WHERE principal=? AND op=? AND key_hash=?`).get(principal, op, keyHash);
        if (!row)
            return undefined;
        let receipt;
        if (row.receipt_path) {
            try {
                const stored = JSON.parse(fs.readFileSync(row.receipt_path, 'utf8'));
                receipt = stored.defined ? stored.value : undefined;
            }
            catch {
                throw coded('receipt_corrupt', `The durable receipt for ${row.operation_id} is missing or damaged`);
            }
        }
        return {
            operationId: row.operation_id, principal: row.principal, op: row.op, digest: row.digest, state: row.state, at: row.at,
            ...(row.room ? { room: row.room } : {}), keyHash: row.key_hash, ...(row.receipt_path ? { receipt } : {}),
            ...(row.error_json ? { error: JSON.parse(row.error_json) } : {}), ...(row.failed_at ? { failedAt: row.failed_at } : {}),
            references: JSON.parse(row.references_json), attempt: Number(row.attempt || 1),
        };
    }
    events(input = {}) {
        this.enterCall();
        try {
            const after = input.after ? Number.parseInt(input.after, 10) : 0;
            if (!Number.isSafeInteger(after) || after < 0)
                throw coded('invalid_input', 'after must be a non-negative event cursor');
            const limit = Math.max(1, Math.min(500, Math.floor(input.limit ?? 100)));
            const rows = this.db.prepare(`SELECT sequence,event_id,operation_id,at,type,causation_id,payload_json
      FROM kernel_outbox WHERE sequence > ? AND (? IS NULL OR room = ?) ORDER BY sequence LIMIT ?`)
                .all(after, input.room ?? null, input.room ?? null, limit + 1);
            const more = rows.length > limit;
            const events = rows.slice(0, limit).map((row) => ({
                eventId: row.event_id, operationId: row.operation_id, sequence: row.sequence, at: row.at, type: row.type,
                ...(row.causation_id ? { causationId: row.causation_id } : {}), payload: JSON.parse(row.payload_json), cursor: String(row.sequence),
            }));
            return { events, ...(more && events.length ? { nextCursor: events[events.length - 1].cursor } : {}) };
        }
        finally {
            this.leaveCall();
        }
    }
    roomControl(roomId) {
        this.enterCall();
        try {
            const row = this.db.prepare('SELECT state,generation,operation_id,requested_at FROM kernel_room_control WHERE room_id=?').get(roomId);
            return row ? { roomId, state: row.state, generation: Number(row.generation), operationId: row.operation_id, requestedAt: row.requested_at }
                : { roomId, state: 'running', generation: 0 };
        }
        finally {
            this.leaveCall();
        }
    }
    /** Only expose the requested target from the current, completed owner's control receipt. */
    roomControlRequest(roomId, operationId, principal) {
        if (!operationId)
            return undefined;
        this.enterCall();
        try {
            const row = this.db.prepare("SELECT principal,op,key_hash FROM kernel_operations WHERE operation_id=? AND room=? AND op='room.control' AND state='done' AND principal='Nik'").get(operationId, roomId);
            if (!row || (principal !== undefined && principal !== row.principal))
                return undefined;
            let receipt;
            try {
                receipt = this.readOperation(row.principal, row.op, row.key_hash)?.receipt;
            }
            catch {
                return undefined;
            }
            const targets = { pause: 'paused', resume: 'running', interrupt: 'interrupted', stop: 'stopped', kill: 'stopped' };
            if (!receipt || receipt.operationId !== operationId || receipt.roomId !== roomId || targets[receipt.action] !== receipt.requestedState || !Object.hasOwn(targets, receipt.action))
                return undefined;
            return { requestedState: receipt.requestedState, requestedAction: receipt.action };
        }
        finally {
            this.leaveCall();
        }
    }
    transitionRoomControl(input) {
        this.enterCall();
        try {
            const requestedAt = new Date().toISOString();
            this.transaction(() => {
                const current = this.db.prepare('SELECT generation,state FROM kernel_room_control WHERE room_id=?').get(input.roomId);
                const actual = current ? Number(current.generation) : 0;
                if (input.expectedGeneration !== undefined && actual !== input.expectedGeneration)
                    throw coded('stale_generation', `Room control generation changed from ${input.expectedGeneration} to ${actual}`);
                if (input.state === 'running' && this.membershipFence(input.roomId))
                    throw coded('reconciliation_required', 'Membership change awaits reconciliation');
                if (input.state === 'running' && current && current.state !== 'running') {
                    const remaining = this.db.prepare('SELECT COUNT(*) AS n FROM kernel_room_reservations WHERE room_id=?').get(input.roomId);
                    if (Number(remaining.n) > 0)
                        throw coded('reconciliation_required', 'Room has outstanding executions whose exit or effects are not reconciled');
                }
                if (input.state === 'stopped') {
                    const remaining = this.db.prepare('SELECT COUNT(*) AS n FROM kernel_room_reservations WHERE room_id=?').get(input.roomId);
                    if (Number(remaining.n) !== 0)
                        throw coded('reconciliation_required', 'Room has unresolved executions');
                }
                const generation = input.state === 'paused' ? actual : actual + 1;
                this.db.prepare(`INSERT INTO kernel_room_control(room_id,state,generation,operation_id,requested_at) VALUES(?,?,?,?,?)
          ON CONFLICT(room_id) DO UPDATE SET state=excluded.state,generation=excluded.generation,operation_id=excluded.operation_id,requested_at=excluded.requested_at`)
                    .run(input.roomId, input.state, generation, input.operationId, requestedAt);
                this.appendEvent(input.operationId, input.roomId, 'room.control.changed', { state: input.state, generation });
                input = { ...input, expectedGeneration: generation };
            });
            return { roomId: input.roomId, state: input.state, generation: input.expectedGeneration, operationId: input.operationId, requestedAt };
        }
        finally {
            this.leaveCall();
        }
    }
    beginMembership(roomId, expectedGeneration, operationId, seatDigest) {
        this.enterCall();
        try {
            this.transaction(() => {
                if (this.db.prepare('SELECT 1 FROM kernel_membership_fences WHERE room_id=?').get(roomId))
                    throw coded('reconciliation_required', 'Membership change awaits reconciliation');
                const row = this.db.prepare('SELECT state,generation FROM kernel_room_control WHERE room_id=?').get(roomId);
                if (Number(row?.generation ?? 0) !== expectedGeneration)
                    throw coded('stale_generation', 'Room generation changed');
                if (!['paused', 'stopped'].includes(row?.state))
                    throw coded('room_busy', 'Pause or stop the room before adding a member');
                const count = this.db.prepare('SELECT COUNT(*) AS n FROM kernel_room_reservations WHERE room_id=?').get(roomId);
                if (Number(count.n) !== 0)
                    throw coded('reconciliation_required', 'Room has unresolved executions');
                this.db.prepare('INSERT INTO kernel_membership_fences(room_id,operation_id,expected_generation,seat_digest) VALUES(?,?,?,?)').run(roomId, operationId, expectedGeneration, seatDigest);
                this.db.prepare('UPDATE kernel_room_control SET generation=generation+1 WHERE room_id=?').run(roomId);
                this.appendEvent(operationId, roomId, 'room.membership.pending', { expectedGeneration, seatDigest });
            });
        }
        finally {
            this.leaveCall();
        }
    }
    membershipFence(roomId) {
        this.enterCall();
        try {
            const r = this.db.prepare('SELECT operation_id,expected_generation,seat_digest FROM kernel_membership_fences WHERE room_id=?').get(roomId);
            return r ? { operationId: r.operation_id, expectedGeneration: Number(r.expected_generation), seatDigest: r.seat_digest } : undefined;
        }
        finally {
            this.leaveCall();
        }
    }
    finalizeMembership(roomId, operationId) {
        const f = this.db.prepare('SELECT operation_id FROM kernel_membership_fences WHERE room_id=?').get(roomId);
        if (!f || f.operation_id !== operationId)
            throw coded('reconciliation_required', 'Membership fence does not match operation');
        const current = this.db.prepare('SELECT state,generation FROM kernel_room_control WHERE room_id=?').get(roomId);
        if (!current || !['paused', 'stopped', 'interrupted', 'stopping', 'interrupting'].includes(current.state))
            throw coded('reconciliation_required', 'Room control changed during membership');
        this.db.prepare('DELETE FROM kernel_membership_fences WHERE room_id=? AND operation_id=?').run(roomId, operationId);
        this.appendEvent(operationId, roomId, 'room.membership.changed', { generation: Number(current.generation) });
    }
    reconcileMembership(roomId, operationId, seatDigest, receipt) {
        this.enterCall();
        try {
            const path = this.immutablePayload(receipt);
            return this.transaction(() => {
                const f = this.membershipFence(roomId);
                if (!f || f.operationId !== operationId || f.seatDigest !== seatDigest)
                    return false;
                const op = this.db.prepare('SELECT state,op,principal,room FROM kernel_operations WHERE operation_id=?').get(operationId);
                if (!op || op.op !== 'room.member.add' || op.principal !== 'Nik' || op.room !== roomId || op.state === 'refused')
                    return false;
                this.finalizeMembership(roomId, operationId);
                this.db.prepare("UPDATE kernel_operations SET state='done',receipt_path=?,error_json=NULL,failed_at=NULL WHERE operation_id=?").run(path, operationId);
                this.appendEvent(operationId, roomId, 'operation.completed', { receiptAvailable: true, recovered: true });
                return true;
            });
        }
        finally {
            this.leaveCall();
        }
    }
    settleRoomPause(roomId) {
        this.enterCall();
        try {
            this.transaction(() => {
                const row = this.db.prepare("SELECT generation,operation_id FROM kernel_room_control WHERE room_id=? AND state='pausing'").get(roomId);
                if (!row)
                    return;
                const count = this.db.prepare('SELECT COUNT(*) AS n FROM kernel_room_reservations WHERE room_id=? AND generation<?').get(roomId, row.generation);
                if (Number(count.n) !== 0)
                    return;
                this.db.prepare("UPDATE kernel_room_control SET state='paused' WHERE room_id=? AND state='pausing' AND generation=?").run(roomId, row.generation);
                this.appendEvent(row.operation_id, roomId, 'room.control.changed', { state: 'paused', generation: Number(row.generation) });
            });
        }
        finally {
            this.leaveCall();
        }
    }
    /** A completed stop remains interrupted until every held execution is reconciled. */
    settleRoomStop(roomId) {
        this.enterCall();
        try {
            this.transaction(() => {
                const row = this.db.prepare("SELECT generation,operation_id FROM kernel_room_control WHERE room_id=? AND state='interrupted'").get(roomId);
                if (!row || this.roomControlRequest(roomId, row.operation_id)?.requestedState !== 'stopped')
                    return;
                const count = this.db.prepare('SELECT COUNT(*) AS n FROM kernel_room_reservations WHERE room_id=?').get(roomId);
                if (Number(count.n) !== 0)
                    return;
                this.db.prepare("UPDATE kernel_room_control SET state='stopped' WHERE room_id=? AND state='interrupted' AND generation=? AND operation_id=?").run(roomId, row.generation, row.operation_id);
                this.appendEvent(row.operation_id, roomId, 'room.control.changed', { state: 'stopped', generation: Number(row.generation) });
            });
        }
        finally {
            this.leaveCall();
        }
    }
    workFence(workRef) {
        this.enterCall();
        try {
            const r = this.db.prepare('SELECT generation,state,transition_id FROM kernel_work_fences WHERE work_ref=?').get(workRef);
            return { workRef, generation: Number(r?.generation ?? 0), state: r?.state ?? 'settled', ...(r?.transition_id ? { transitionId: r.transition_id } : {}) };
        }
        finally {
            this.leaveCall();
        }
    }
    bindRoomWork(roomId, workRef) { this.enterCall(); try {
        this.transaction(() => { const prior = this.db.prepare('SELECT work_ref FROM kernel_room_work WHERE room_id=?').get(roomId); if (prior && prior.work_ref !== workRef)
            throw coded('invalid_input', 'Room work scope cannot change'); this.db.prepare('INSERT OR IGNORE INTO kernel_room_work(room_id,work_ref) VALUES(?,?)').run(roomId, workRef); });
    }
    finally {
        this.leaveCall();
    } }
    withWorkDispatch(workRef, generation, run) { this.enterCall(); try {
        return this.transaction(() => { const fence = this.workFence(workRef); if (fence.state !== 'settled' || fence.generation !== generation)
            throw coded('stale_generation', 'Work hold fence changed'); return run(); });
    }
    finally {
        this.leaveCall();
    } }
    assertRoomLaunch(roomId, executionId, generation, apps, work, final = false) { this.enterCall(); try {
        this.transaction(() => { const reservation = this.db.prepare('SELECT 1 FROM kernel_room_reservations WHERE room_id=? AND execution_id=? AND generation=?').get(roomId, executionId, generation); const control = this.roomControl(roomId); if (!reservation || control.generation !== generation || control.state !== (final ? 'concluding' : 'running') || (final && Date.now() >= (this.roomConclusion(roomId)?.state.deadline_ms ?? 0)))
            throw coded('stale_generation', 'Room launch is fenced'); const ids = this.applicationsForRoom(roomId); if (JSON.stringify(ids) !== JSON.stringify(Object.keys(apps).sort()))
            throw coded('stale_generation', 'Application scope changed'); for (const id of ids) {
            const app = this.applicationControl(id);
            if (app.state !== 'running' || app.generation !== apps[id])
                throw coded('application_stopped', 'Application launch is fenced');
        } if (work) {
            const fence = this.workFence(work.workRef);
            if (fence.state !== 'settled' || fence.generation !== work.generation)
                throw coded('stale_generation', 'Work launch is fenced');
        } });
    }
    finally {
        this.leaveCall();
    } }
    assertJobLaunch(jobId, applicationId, generation, work, parent) { this.enterCall(); try {
        this.transaction(() => { const row = this.db.prepare('SELECT 1 FROM kernel_application_jobs WHERE application_id=? AND job_id=?').get(applicationId, jobId); const app = this.applicationControl(applicationId), fence = this.workFence(work.workRef); if (!row || app.state !== 'running' || app.generation !== generation)
            throw coded('application_stopped', 'Application launch is fenced'); if (fence.state !== 'settled' || fence.generation !== work.generation)
            throw coded('stale_generation', 'Work launch is fenced'); if (parent)
            this.withParentRoomDispatch(parent.roomId, parent.generation, parent.apps, () => this.withParentWorkDispatch(parent.roomId, parent.work, () => undefined)); });
    }
    finally {
        this.leaveCall();
    } }
    withParentWorkDispatch(roomId, work, run) { this.enterCall(); try {
        return this.transaction(() => { const row = this.db.prepare('SELECT work_ref FROM kernel_room_work WHERE room_id=?').get(roomId); if (row) {
            if (!work || work.workRef !== row.work_ref || !Number.isSafeInteger(work.generation))
                throw coded('stale_generation', 'Parent work scope is missing');
            const fence = this.workFence(row.work_ref);
            if (fence.state !== 'settled' || fence.generation !== work.generation)
                throw coded('stale_generation', 'Parent work hold fence changed');
        } return run(); });
    }
    finally {
        this.leaveCall();
    } }
    beginWorkHold(target, affected, expectedGeneration, eventDigest, eventKeyHash, dependencyRevision, action, operationId, affectedRevision) {
        if (!/^[a-f0-9]{64}$/.test(eventDigest) || !/^[a-f0-9]{64}$/.test(eventKeyHash) || !/^[a-f0-9]{64}$/.test(dependencyRevision) || !/^[a-f0-9]{64}$/.test(affectedRevision) || !target || !Array.isArray(affected) || affected.length > 500 || affected.some(x => typeof x !== 'string' || !x))
            throw coded('invalid_input', 'Invalid hold fence input');
        const refs = [...new Set([target, ...affected])].sort();
        this.enterCall();
        try {
            return this.transaction(() => {
                if (this.workFence(target).generation !== expectedGeneration)
                    throw coded('stale_generation', 'Work fence generation changed');
                for (const ref of refs)
                    if (this.workFence(ref).state === 'pending')
                        throw coded('reconciliation_required', 'A work hold transition is already pending');
                for (const ref of refs)
                    this.db.prepare("INSERT INTO kernel_work_fences(work_ref,generation,state,transition_id) VALUES(?,1,'pending',?) ON CONFLICT(work_ref) DO UPDATE SET generation=generation+1,state='pending',transition_id=excluded.transition_id").run(ref, operationId);
                this.db.prepare("INSERT INTO kernel_hold_transitions(operation_id,target_ref,work_refs_json,event_digest,action,state,dependency_revision,event_key_hash,affected_revision) VALUES(?,?,?,?,?,'pending',?,?,?)").run(operationId, target, JSON.stringify(refs), eventDigest, action, dependencyRevision, eventKeyHash, affectedRevision);
                this.appendEvent(operationId, undefined, 'work.hold.pending', { target, refs, action });
                return { operationId, workRef: target, generation: this.workFence(target).generation, state: 'pending', affectedWorkRefs: refs };
            });
        }
        finally {
            this.leaveCall();
        }
    }
    holdTransition(operationId) {
        this.enterCall();
        try {
            const r = this.db.prepare('SELECT * FROM kernel_hold_transitions WHERE operation_id=?').get(operationId);
            return r ? { target: r.target_ref, refs: JSON.parse(r.work_refs_json), eventDigest: r.event_digest, eventKeyHash: r.event_key_hash, dependencyRevision: r.dependency_revision, action: r.action, state: r.state } : undefined;
        }
        finally {
            this.leaveCall();
        }
    }
    settleWorkHold(beginId, expectedGeneration, eventDigest, operationId) {
        this.enterCall();
        try {
            return this.transaction(() => {
                const hold = this.holdTransition(beginId);
                if (!hold || hold.state !== 'pending' || hold.eventDigest !== eventDigest)
                    throw coded('invalid_input', 'Pending hold transition does not match');
                if (this.workFence(hold.target).generation !== expectedGeneration)
                    throw coded('stale_generation', 'Work fence generation changed');
                for (const ref of hold.refs) {
                    const f = this.workFence(ref);
                    if (f.state !== 'pending' || f.transitionId !== beginId)
                        throw coded('reconciliation_required', 'Affected work fence changed');
                }
                for (const ref of hold.refs)
                    this.db.prepare("UPDATE kernel_work_fences SET state='settled',transition_id=NULL WHERE work_ref=? AND transition_id=?").run(ref, beginId);
                this.db.prepare("UPDATE kernel_hold_transitions SET state='settled' WHERE operation_id=?").run(beginId);
                this.appendEvent(operationId, undefined, 'work.hold.settled', { beginId, target: hold.target, eventDigest });
                return { operationId, workRef: hold.target, generation: expectedGeneration, state: 'settled' };
            });
        }
        finally {
            this.leaveCall();
        }
    }
    beginRoomConclusion(roomId, request, expectedGeneration, operationId) {
        this.enterCall();
        try {
            return this.transaction(() => {
                if (this.membershipFence(roomId))
                    throw coded('reconciliation_required', 'Membership change awaits reconciliation');
                const current = this.db.prepare('SELECT state,generation FROM kernel_room_control WHERE room_id=?').get(roomId);
                const generation = Number(current?.generation ?? 0);
                if (generation !== expectedGeneration)
                    throw coded('stale_generation', 'Room control generation changed');
                if (current && current.state !== 'running')
                    throw coded('invalid_input', 'Room is not running');
                if (this.db.prepare('SELECT 1 FROM kernel_room_conclusion WHERE room_id=?').get(roomId))
                    throw coded('invalid_input', 'Room conclusion already exists');
                const state = (0, opstead_coordination_1.beginConclusion)(request, Date.now());
                this.db.prepare("INSERT INTO kernel_room_control(room_id,state,generation,operation_id,requested_at) VALUES(?,'concluding',?,?,?) ON CONFLICT(room_id) DO UPDATE SET state=excluded.state,generation=excluded.generation,operation_id=excluded.operation_id,requested_at=excluded.requested_at").run(roomId, generation + 1, operationId, new Date().toISOString());
                const now = Date.now(), leadStartAt = now + Math.floor((state.deadline_ms - now) * 2 / 3);
                this.db.prepare('INSERT INTO kernel_room_conclusion(room_id,state_json,operation_id,lead_start_at) VALUES(?,?,?,?)').run(roomId, JSON.stringify(state), operationId, leadStartAt);
                this.appendEvent(operationId, roomId, 'room.conclusion.started', { generation: generation + 1, deadline: state.deadline_ms });
                return state;
            });
        }
        finally {
            this.leaveCall();
        }
    }
    pendingRoomConclusions() {
        this.enterCall();
        try {
            return this.db.prepare('SELECT room_id,state_json,lead_start_at FROM kernel_room_conclusion WHERE report_json IS NULL').all().map(r => ({ roomId: r.room_id, deadlineMs: JSON.parse(r.state_json).deadline_ms, leadStartAt: Number(r.lead_start_at ?? 0) }));
        }
        finally {
            this.leaveCall();
        }
    }
    tryReserveRoomFinal(roomId, participant, key) {
        this.enterCall();
        try {
            return this.transaction(() => { const row = this.db.prepare('SELECT state_json FROM kernel_room_conclusion WHERE room_id=?').get(roomId); if (!row)
                return false; const prior = JSON.parse(row.state_json); if (prior.finals[participant])
                return false; const state = (0, opstead_coordination_1.reserveFinal)(prior, participant, key, Date.now()); this.db.prepare('UPDATE kernel_room_conclusion SET state_json=? WHERE room_id=?').run(JSON.stringify(state), roomId); return true; });
        }
        finally {
            this.leaveCall();
        }
    }
    roomConclusion(roomId) {
        this.enterCall();
        try {
            const row = this.db.prepare('SELECT state_json,report_json,lead_start_at FROM kernel_room_conclusion WHERE room_id=?').get(roomId);
            if (!row)
                return undefined;
            return { state: JSON.parse(row.state_json), leadStartAt: Number(row.lead_start_at ?? 0), ...(row.report_json ? { report: JSON.parse(row.report_json) } : {}) };
        }
        finally {
            this.leaveCall();
        }
    }
    reserveRoomFinal(roomId, participant, key) {
        this.enterCall();
        try {
            return this.transaction(() => { const row = this.db.prepare('SELECT state_json,operation_id FROM kernel_room_conclusion WHERE room_id=?').get(roomId); if (!row)
                throw coded('invalid_input', 'Room is not concluding'); const state = (0, opstead_coordination_1.reserveFinal)(JSON.parse(row.state_json), participant, key, Date.now()); this.db.prepare('UPDATE kernel_room_conclusion SET state_json=? WHERE room_id=?').run(JSON.stringify(state), roomId); return state; });
        }
        finally {
            this.leaveCall();
        }
    }
    completeRoomFinal(roomId, participant, key, receipt, synthesis = false) {
        this.enterCall();
        try {
            this.transaction(() => { const row = this.db.prepare('SELECT state_json FROM kernel_room_conclusion WHERE room_id=?').get(roomId); if (!row)
                throw coded('invalid_input', 'Room is not concluding'); const state = (0, opstead_coordination_1.completeFinal)(JSON.parse(row.state_json), participant, key, receipt, Date.now()); if (synthesis && state.lead !== participant)
                throw coded('invalid_input', 'Only the lead can provide synthesis'); this.db.prepare('UPDATE kernel_room_conclusion SET state_json=?,lead_synthesis_ref=COALESCE(?,lead_synthesis_ref) WHERE room_id=?').run(JSON.stringify(state), synthesis ? receipt : null, roomId); });
        }
        finally {
            this.leaveCall();
        }
    }
    finishRoomConclusion(roomId) {
        this.enterCall();
        try {
            this.transaction(() => { const row = this.db.prepare('SELECT state_json,report_json,operation_id,lead_synthesis_ref FROM kernel_room_conclusion WHERE room_id=?').get(roomId); if (!row || row.report_json)
                return; const state = JSON.parse(row.state_json); let report; try {
                report = (0, opstead_coordination_1.finishConclusion)(state, Date.now(), [], row.lead_synthesis_ref ? { participant: state.lead, receipt_ref: row.lead_synthesis_ref } : undefined);
            }
            catch {
                return;
            } this.db.prepare('UPDATE kernel_room_conclusion SET state_json=?,report_json=? WHERE room_id=?').run(JSON.stringify(report.state), JSON.stringify(report), roomId); this.db.prepare("UPDATE kernel_room_control SET state='idle',generation=generation+1,requested_at=? WHERE room_id=? AND state='concluding'").run(new Date().toISOString(), roomId); this.appendEvent(row.operation_id, roomId, 'room.conclusion.finished', { completed: report.completed.length, missing: report.missing, unknown: report.unknown }); });
        }
        finally {
            this.leaveCall();
        }
    }
    roomApplicationStopped(roomId) {
        this.enterCall();
        try {
            return Boolean(this.db.prepare("SELECT 1 FROM kernel_application_rooms r JOIN kernel_application_control a ON a.application_id=r.application_id WHERE r.room_id=? AND a.state='stopped' LIMIT 1").get(roomId));
        }
        finally {
            this.leaveCall();
        }
    }
    reserveRoomExecution(roomId, executionId, holdEvidence, final, jobId) {
        this.enterCall();
        try {
            return this.transaction(() => {
                if (this.membershipFence(roomId))
                    throw coded('reconciliation_required', 'Membership change awaits reconciliation');
                const row = this.db.prepare('SELECT state,generation FROM kernel_room_control WHERE room_id=?').get(roomId);
                if (holdEvidence) {
                    const fence = this.workFence(holdEvidence.workRef);
                    if (fence.state !== 'settled' || fence.generation !== holdEvidence.generation)
                        throw coded('stale_generation', 'Work hold fence changed');
                }
                const blocked = this.db.prepare("SELECT a.application_id FROM kernel_application_rooms r JOIN kernel_application_control a ON a.application_id=r.application_id WHERE r.room_id=? AND a.state='stopped' LIMIT 1").get(roomId);
                if (blocked)
                    throw coded('application_stopped', 'Application dispatch is stopped');
                const state = row?.state ?? 'running';
                const generation = Number(row?.generation ?? 0);
                if (final) {
                    const conclusion = this.roomConclusion(roomId)?.state;
                    const turn = conclusion?.finals[final.participant];
                    if (state !== 'concluding' || !conclusion || conclusion.status !== 'concluding' || Date.now() >= conclusion.deadline_ms || !turn || turn.status !== 'reserved' || turn.operation_key !== final.key)
                        throw coded('room_paused', 'Final turn is not reserved or its deadline passed');
                }
                else if (state !== 'running')
                    throw coded('room_paused', `Room ${roomId} is ${state}; no new turn can start`);
                const admittedAt = new Date().toISOString();
                this.db.prepare('INSERT INTO kernel_room_reservations(execution_id,room_id,generation,admitted_at,hold_evidence_json,job_id) VALUES(?,?,?,?,?,?)')
                    .run(executionId, roomId, generation, admittedAt, holdEvidence ? JSON.stringify(holdEvidence) : null, jobId ?? null);
                const applicationGenerations = Object.fromEntries(this.applicationsForRoom(roomId).map(id => [id, this.applicationControl(id).generation]));
                return { generation, admittedAt, applicationGenerations };
            });
        }
        finally {
            this.leaveCall();
        }
    }
    recordRoomExecutionProcess(executionId, pid, startMs, identity) {
        this.enterCall();
        try {
            this.transaction(() => { this.db.prepare('UPDATE kernel_room_reservations SET pid=?, start_ms=?, identity=? WHERE execution_id=?').run(pid, startMs, identity ?? null, executionId); });
        }
        finally {
            this.leaveCall();
        }
    }
    releaseRoomExecution(executionId) {
        this.enterCall();
        try {
            this.transaction(() => { this.db.prepare('DELETE FROM kernel_room_reservations WHERE execution_id=?').run(executionId); });
        }
        finally {
            this.leaveCall();
        }
    }
    settleRoomJobReservations(jobId, reconciliationOperationId) {
        this.enterCall();
        try {
            return this.transaction(() => { const inspection = this.db.prepare('SELECT 1 FROM kernel_job_reconciliations WHERE job_id=? AND operation_id=?').get(jobId, reconciliationOperationId); if (!inspection || this.jobExecutionProof(jobId).status !== 'exited')
                throw coded('reconciliation_required', 'Matching contained exit and workspace inspection are required'); return Number(this.db.prepare('DELETE FROM kernel_room_reservations WHERE job_id=?').run(jobId).changes); });
        }
        finally {
            this.leaveCall();
        }
    }
    roomExecutionCount(roomId, throughGeneration) {
        this.enterCall();
        try {
            const row = this.db.prepare(`SELECT COUNT(*) AS n FROM kernel_room_reservations WHERE room_id=? AND (? IS NULL OR generation<=?)`)
                .get(roomId, throughGeneration ?? null, throughGeneration ?? null);
            return Number(row?.n ?? 0);
        }
        finally {
            this.leaveCall();
        }
    }
    roomExecutions(roomId, throughGeneration) {
        this.enterCall();
        try {
            return this.db.prepare('SELECT execution_id,generation,admitted_at,job_id,pid,start_ms,identity FROM kernel_room_reservations WHERE room_id=? AND (? IS NULL OR generation<=?) ORDER BY admitted_at')
                .all(roomId, throughGeneration ?? null, throughGeneration ?? null)
                .map((row) => ({ executionId: row.execution_id, generation: Number(row.generation), admittedAt: row.admitted_at, ...(row.job_id ? { jobId: row.job_id } : {}), ...(row.pid == null ? {} : { pid: Number(row.pid), startMs: Number(row.start_ms), ...(row.identity == null ? {} : { identity: row.identity }) }) }));
        }
        finally {
            this.leaveCall();
        }
    }
    /**
     * Looks one operation key up inside one room. Never runs or re-runs anything. `principal` narrows the answer to that
     * caller's keys; without one (an engine with no tokens) every principal's key of that name in the room is a match.
     * When the same key was used for several operations, the latest is returned. An intent with no receipt is in_progress:
     * the engine cannot tell a run still going from one that stopped before its receipt.
     */
    lookup(room, key, principal) {
        this.enterCall();
        try {
            const hash = AdmissionStore.keyHash(key);
            const row = this.db.prepare(`SELECT operation_id, principal, op, digest, state, at, room, key_hash, error_json, failed_at, references_json
      FROM kernel_operations WHERE room=? AND key_hash=? ${principal !== undefined ? 'AND principal=?' : ''} ORDER BY at DESC LIMIT 1`)
                .get(...(principal !== undefined ? [room, hash, principal] : [room, hash]));
            const best = row ? {
                operationId: row.operation_id, principal: row.principal, op: row.op, digest: row.digest, state: row.state,
                at: row.at, room: row.room, keyHash: row.key_hash,
                ...(row.error_json ? { error: JSON.parse(row.error_json) } : {}), ...(row.failed_at ? { failedAt: row.failed_at } : {}),
                references: JSON.parse(row.references_json),
            } : undefined;
            if (!best)
                return undefined;
            return {
                found: true,
                operationId: best.operationId,
                room,
                operationKey: key,
                operation: best.op,
                admission: { principal: best.principal, operation: best.op, digest: best.digest, at: best.at },
                outcome: best.state === 'done' ? 'completed' : best.state === 'unknown' ? 'unknown' : best.state === 'refused' ? 'refused' : 'in_progress',
                ...(['unknown', 'refused'].includes(best.state) ? { error: best.error ?? { code: 'unknown', message: 'the operation failed before producing a receipt' }, failedAt: best.failedAt ?? best.at } : {}),
                references: best.references ?? { messageIds: [], jobIds: [] },
                ...(best.op === 'room.member.add' && best.principal === 'Nik' && best.state === 'done' ? { receipt: this.readOperation(best.principal, best.op, hash)?.receipt } : {}),
            };
        }
        finally {
            this.leaveCall();
        }
    }
    lookupById(room, operationId, principal) {
        this.enterCall();
        try {
            const row = this.db.prepare(`SELECT operation_id,principal,op,digest,state,at,room,key_hash,error_json,failed_at,references_json
      FROM kernel_operations WHERE room=? AND operation_id=? ${principal !== undefined ? 'AND principal=?' : ''} LIMIT 1`)
                .get(...(principal !== undefined ? [room, operationId, principal] : [room, operationId]));
            if (!row)
                return undefined;
            return {
                found: true, operationId: row.operation_id, room, operation: row.op,
                admission: { principal: row.principal, operation: row.op, digest: row.digest, at: row.at },
                outcome: row.state === 'done' ? 'completed' : row.state === 'unknown' ? 'unknown' : row.state === 'refused' ? 'refused' : 'in_progress',
                ...(['unknown', 'refused'].includes(row.state) ? { error: row.error_json ? JSON.parse(row.error_json) : { code: 'unknown', message: 'the operation has no final receipt' }, failedAt: row.failed_at || row.at } : {}),
                references: JSON.parse(row.references_json),
                ...(row.op === 'room.member.add' && row.principal === 'Nik' && row.state === 'done' ? { receipt: this.readOperation(row.principal, row.op, row.key_hash)?.receipt } : {}),
            };
        }
        finally {
            this.leaveCall();
        }
    }
    attachApplicationRoom(applicationId, roomId) {
        if (!applicationId || !roomId)
            throw coded('invalid_input', 'applicationId and roomId are required');
        this.enterCall();
        try {
            this.transaction(() => { this.db.prepare('INSERT OR IGNORE INTO kernel_application_rooms(application_id,room_id) VALUES(?,?)').run(applicationId, roomId); });
        }
        finally {
            this.leaveCall();
        }
    }
    transitionApplicationControl(applicationId, state, operationId) {
        this.enterCall();
        try {
            return this.transaction(() => {
                const row = this.db.prepare('SELECT generation FROM kernel_application_control WHERE application_id=?').get(applicationId);
                if (state === 'running') {
                    const remaining = this.db.prepare('SELECT COUNT(*) AS n FROM kernel_room_reservations e JOIN kernel_application_rooms r ON r.room_id=e.room_id WHERE r.application_id=?').get(applicationId);
                    const jobs = this.db.prepare("SELECT COUNT(*) AS n FROM kernel_application_jobs j JOIN kernel_operations o ON o.operation_id=j.operation_id WHERE j.application_id=? AND j.settled_by_reconciliation IS NULL AND o.state<>'refused' AND NOT (o.state='done' AND j.job_id IS NULL)").get(applicationId);
                    if (Number(remaining.n) > 0 || Number(jobs.n) > 0)
                        throw coded('reconciliation_required', 'Application has outstanding executions requiring reconciliation');
                }
                const generation = Number(row?.generation ?? 0) + 1;
                const changedAt = new Date().toISOString();
                this.db.prepare('INSERT INTO kernel_application_control(application_id,state,generation,operation_id,changed_at) VALUES(?,?,?,?,?) ON CONFLICT(application_id) DO UPDATE SET state=excluded.state,generation=excluded.generation,operation_id=excluded.operation_id,changed_at=excluded.changed_at').run(applicationId, state, generation, operationId, changedAt);
                this.appendEvent(operationId, undefined, 'application.control.changed', { applicationId, state, generation });
                return { applicationId, state, generation };
            });
        }
        finally {
            this.leaveCall();
        }
    }
    withApplicationDispatch(applicationId, run) {
        this.enterCall();
        try {
            return this.transaction(() => {
                const app = this.db.prepare('SELECT state FROM kernel_application_control WHERE application_id=?').get(applicationId);
                if (app?.state === 'stopped')
                    throw coded('application_stopped', 'Application dispatch is stopped');
                return run();
            });
        }
        finally {
            this.leaveCall();
        }
    }
    recordApplicationJobExit(jobId, observation) {
        if (observation.treeExit !== 'observed_descendants_exit' || !observation.pid)
            return;
        const pid = observation.pid;
        this.enterCall();
        try {
            this.transaction(() => { this.db.prepare("UPDATE kernel_application_jobs SET tree_exit='observed_descendants_exit',observed_at=?,worker_pid=? WHERE job_id=?").run(new Date().toISOString(), pid, jobId); });
        }
        finally {
            this.leaveCall();
        }
    }
    recordJobReconciliation(jobId, operationId, observation) {
        this.enterCall();
        try {
            this.transaction(() => {
                const proof = this.jobExecutionProof(jobId);
                if (proof.status !== 'exited' || proof.executionId !== jobId || observation.status !== 'observed' || observation.executionId !== jobId || typeof observation.revision !== 'string' || !observation.revision || typeof observation.declaredWorkspace !== 'string' || !observation.declaredWorkspace)
                    throw coded('reconciliation_required', 'Verified exit and the exact job workspace inspection are required');
                this.db.prepare('INSERT INTO kernel_job_reconciliations(job_id,operation_id,observation_json) VALUES(?,?,?)').run(jobId, operationId, JSON.stringify(observation));
                this.db.prepare('UPDATE kernel_application_jobs SET settled_by_reconciliation=? WHERE job_id=? AND settled_by_reconciliation IS NULL').run(operationId, jobId);
                this.settleRoomJobReservations(jobId, operationId);
                this.appendEvent(operationId, undefined, 'job.workspace.inspected', { jobId, revision: observation.revision });
            });
        }
        finally {
            this.leaveCall();
        }
    }
    /** Read a persisted reconciliation without inspecting or changing the workspace. */
    lookupJobReconciliation(query) {
        this.enterCall();
        try {
            if (Boolean(query.operationId) === Boolean(query.operationKey))
                throw coded('invalid_input', 'Supply exactly one reconciliation operation identity');
            const predicate = query.operationId ? 'o.operation_id=?' : 'o.key_hash=?';
            const row = this.db.prepare(`SELECT o.key_hash,r.job_id,r.observation_json FROM kernel_operations o
        LEFT JOIN kernel_job_reconciliations r ON r.operation_id=o.operation_id
        WHERE o.principal='operator' AND o.op='job.reconcile' AND ${predicate}`)
                .get(query.operationId || AdmissionStore.keyHash(query.operationKey));
            if (!row)
                return { found: false, ...query };
            const record = this.readOperation('operator', 'job.reconcile', row.key_hash);
            return { found: true, ...query, operationId: record.operationId, operation: 'job.reconcile',
                executionId: row.job_id ?? null, outcome: record.state === 'done' ? 'completed' : record.state === 'intent' ? 'in_progress' : record.state,
                at: record.at, observation: row.observation_json ? JSON.parse(row.observation_json) : null,
                ...(record.state === 'done' ? { receipt: record.receipt } : {}),
                ...(record.error ? { error: record.error } : {}),
                residuals: record.state === 'done' ? [] : [{ code: 'reconciliation_unsettled', scope: 'operation', message: 'The inspection operation has no completed receipt.' }] };
        }
        finally {
            this.leaveCall();
        }
    }
    recordContainedJobProof(jobId, observations, workerPid, workerIdentity, launched) {
        if (!validContainedObservations(observations, launched) || !Number.isSafeInteger(workerPid) || workerPid <= 0 || !workerIdentity)
            throw coded('invalid_input', 'Invalid contained execution evidence');
        this.enterCall();
        try {
            this.transaction(() => { this.db.prepare('INSERT OR REPLACE INTO kernel_job_containment(job_id,evidence_json) VALUES(?,?)').run(jobId, JSON.stringify({ observations, launched, workerPid, workerIdentity, observedAt: new Date().toISOString() })); });
        }
        finally {
            this.leaveCall();
        }
    }
    completedWorkspaceInspection(jobId) {
        const row = this.db.prepare(`SELECT o.operation_id,o.key_hash,r.observation_json FROM kernel_job_reconciliations r
      JOIN kernel_operations o ON o.operation_id=r.operation_id
      WHERE r.job_id=? AND o.principal='operator' AND o.op='job.reconcile' AND o.state='done'
      ORDER BY o.at DESC,o.operation_id DESC LIMIT 1`).get(jobId);
        if (!row)
            return undefined;
        try {
            const observation = JSON.parse(row.observation_json), receipt = this.readOperation('operator', 'job.reconcile', row.key_hash)?.receipt;
            if (!receipt || receipt.operationId !== row.operation_id || receipt.executionId !== jobId || receipt.workspaceReconciliation !== 'inspected' || receipt.leaseReleased !== false || observation.status !== 'observed' || observation.executionId !== jobId || typeof observation.revision !== 'string' || !observation.revision || typeof observation.declaredWorkspace !== 'string' || !observation.declaredWorkspace || typeof observation.observedAt !== 'string' || !observation.observedAt || receipt.observation?.status !== 'observed' || receipt.observation?.executionId !== jobId || receipt.observation?.revision !== observation.revision || receipt.observation?.declaredWorkspace !== observation.declaredWorkspace || receipt.observation?.observedAt !== observation.observedAt)
                return undefined;
            return { operationId: row.operation_id, revision: observation.revision, declaredWorkspace: observation.declaredWorkspace, observedAt: observation.observedAt, scope: 'historical' };
        }
        catch {
            return undefined;
        }
    }
    jobExecutionProof(jobId) {
        this.enterCall();
        try {
            const contained = this.db.prepare('SELECT evidence_json FROM kernel_job_containment WHERE job_id=?').get(jobId);
            if (contained) {
                let e;
                try {
                    e = JSON.parse(contained.evidence_json);
                }
                catch { }
                if (e && validContainedObservations(e.observations, e.launched) && typeof e.workerIdentity === 'string' && e.workerIdentity && Number.isSafeInteger(e.workerPid) && e.workerPid > 0 && typeof e.observedAt === 'string' && !(0, lock_ticket_1.pidAlive)(e.workerPid)) {
                    const inspection = this.completedWorkspaceInspection(jobId);
                    return { executionId: jobId, status: 'exited', proof: { kind: 'windows_job_empty', source: 'engine_guardian', observedAt: e.observedAt, coverage: 'contained-provider-and-ordinary-descendants', executions: e.observations.map((o) => o.executionId) }, workspaceReconciliation: inspection ? 'inspected' : 'unknown', ...(inspection ? { workspaceInspection: inspection } : {}) };
                }
            }
            const r = this.db.prepare('SELECT tree_exit,observed_at,worker_pid FROM kernel_application_jobs WHERE job_id=?').get(jobId);
            return r?.tree_exit === 'observed_descendants_exit' ? { executionId: jobId, status: 'unknown', proof: { kind: 'observed_descendants_exit', source: 'engine_process_handles', observedAt: r.observed_at, pid: r.worker_pid }, workspaceReconciliation: 'unknown' } : { executionId: jobId, status: 'unknown', workspaceReconciliation: 'unknown' };
        }
        finally {
            this.leaveCall();
        }
    }
    applicationJobs(applicationId) {
        this.enterCall();
        try {
            return this.db.prepare("SELECT j.operation_id,j.job_id FROM kernel_application_jobs j JOIN kernel_operations o ON o.operation_id=j.operation_id WHERE j.application_id=? AND j.settled_by_reconciliation IS NULL AND o.state<>'refused' AND NOT (o.state='done' AND j.job_id IS NULL)").all(applicationId).map(r => ({ operationId: r.operation_id, ...(r.job_id ? { jobId: r.job_id } : {}) }));
        }
        finally {
            this.leaveCall();
        }
    }
    applicationsForRoom(roomId) {
        this.enterCall();
        try {
            return this.db.prepare('SELECT application_id FROM kernel_application_rooms WHERE room_id=? ORDER BY application_id').all(roomId).map(r => r.application_id);
        }
        finally {
            this.leaveCall();
        }
    }
    withParentRoomDispatch(roomId, generation, appGenerations, run) {
        this.enterCall();
        try {
            return this.transaction(() => {
                if (this.membershipFence(roomId))
                    throw coded('reconciliation_required', 'Membership change awaits reconciliation');
                const room = this.db.prepare('SELECT state,generation FROM kernel_room_control WHERE room_id=?').get(roomId);
                if ((room?.state ?? 'running') !== 'running' || Number(room?.generation ?? 0) !== generation)
                    throw coded('stale_generation', 'Parent room generation changed or is fenced');
                const apps = this.applicationsForRoom(roomId);
                if (JSON.stringify(apps) !== JSON.stringify(Object.keys(appGenerations).sort()))
                    throw coded('stale_generation', 'Parent application scope changed');
                for (const id of apps) {
                    const app = this.db.prepare('SELECT state,generation FROM kernel_application_control WHERE application_id=?').get(id);
                    if ((app?.state ?? 'running') !== 'running' || Number(app?.generation ?? 0) !== appGenerations[id])
                        throw coded('application_stopped', 'Parent application is fenced or changed');
                }
                return run();
            });
        }
        finally {
            this.leaveCall();
        }
    }
    roomEventHead(roomId) {
        this.enterCall();
        try {
            const r = this.db.prepare('SELECT e.sequence,e.at,e.type,o.principal,o.op FROM kernel_outbox e JOIN kernel_operations o ON o.operation_id=e.operation_id WHERE e.room=? ORDER BY e.sequence DESC LIMIT 1').get(roomId);
            return { sequence: Number(r?.sequence ?? 0), ...(r?.at ? { at: r.at, actor: r.principal, type: r.type, operation: r.op } : {}) };
        }
        finally {
            this.leaveCall();
        }
    }
    applicationRooms(applicationId) {
        this.enterCall();
        try {
            return this.db.prepare('SELECT room_id FROM kernel_application_rooms WHERE application_id=? ORDER BY room_id').all(applicationId).map((r) => r.room_id);
        }
        finally {
            this.leaveCall();
        }
    }
    applicationControl(applicationId) {
        this.enterCall();
        try {
            const row = this.db.prepare('SELECT a.state,a.generation,a.changed_at,o.principal FROM kernel_application_control a LEFT JOIN kernel_operations o ON o.operation_id=a.operation_id WHERE a.application_id=?').get(applicationId);
            return { applicationId, state: row?.state ?? 'running', generation: Number(row?.generation ?? 0), ...(row?.changed_at ? { changedAt: row.changed_at, actor: row.principal } : {}) };
        }
        finally {
            this.leaveCall();
        }
    }
    recordJobReference(operationId, jobId) {
        this.enterCall();
        try {
            this.transaction(() => {
                const row = this.db.prepare('SELECT references_json FROM kernel_operations WHERE operation_id=?').get(operationId);
                if (!row)
                    throw new Error('Kernel operation is missing');
                const refs = JSON.parse(row.references_json);
                if (!refs.jobIds.includes(jobId))
                    refs.jobIds.push(jobId);
                this.db.prepare('UPDATE kernel_operations SET references_json=? WHERE operation_id=?').run(JSON.stringify(refs), operationId);
                this.db.prepare('UPDATE kernel_application_jobs SET job_id=? WHERE operation_id=?').run(jobId, operationId);
            });
        }
        finally {
            this.leaveCall();
        }
    }
    lookupJobOperation(key) {
        this.enterCall();
        try {
            const row = this.db.prepare("SELECT operation_id,state,at,error_json,references_json FROM kernel_operations WHERE principal='operator' AND op='job.start' AND key_hash=?").get(AdmissionStore.keyHash(key));
            if (!row)
                return { found: false, operationKey: key };
            return { found: true, operationKey: key, operationId: row.operation_id, outcome: row.state === 'done' ? 'completed' : row.state === 'intent' ? 'in_progress' : row.state, at: row.at, references: JSON.parse(row.references_json), ...(row.error_json ? { error: JSON.parse(row.error_json) } : {}) };
        }
        finally {
            this.leaveCall();
        }
    }
    lookupApplicationOperation(applicationId, operation, selector, principal) {
        this.enterCall();
        try {
            const byId = !!selector.id;
            const row = this.db.prepare(`SELECT o.* FROM kernel_operations o JOIN kernel_operation_application a ON a.operation_id=o.operation_id WHERE a.application_id=? AND o.principal=? AND o.op=? AND ${byId ? 'o.operation_id=?' : 'o.key_hash=?'} LIMIT 1`).get(applicationId, principal, operation, byId ? selector.id : AdmissionStore.keyHash(selector.key));
            if (!row)
                return { found: false, outcome: 'unknown', coverage: 'scoped-admissions-only', applicationId, operation };
            const stored = row.state === 'done' ? this.readOperation(row.principal, row.op, row.key_hash) : undefined;
            return { found: true, applicationId, operation, operationId: row.operation_id, outcome: row.state === 'done' ? 'completed' : row.state === 'intent' ? 'in_progress' : row.state, at: row.at, references: JSON.parse(row.references_json), ...(stored?.receipt !== undefined ? { receipt: stored.receipt } : {}), ...(row.error_json ? { error: JSON.parse(row.error_json) } : {}) };
        }
        finally {
            this.leaveCall();
        }
    }
    static keyHash(key) {
        return crypto.createHash('sha256').update(key).digest('hex');
    }
}
exports.AdmissionStore = AdmissionStore;
//# sourceMappingURL=admission.js.map