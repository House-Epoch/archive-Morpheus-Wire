"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.BUILTIN_DESCRIPTORS = void 0;
exports.admitDescriptor = admitDescriptor;
exports.effectiveConfigRoot = effectiveConfigRoot;
exports.projectEffectiveSettings = projectEffectiveSettings;
exports.compileKnowledgeProjection = compileKnowledgeProjection;
exports.loadKnowledgePack = loadKnowledgePack;
const node_fs_1 = require("node:fs");
const node_path_1 = require("node:path");
const node_crypto_1 = require("node:crypto");
const node_path_2 = require("node:path");
/** Conservative seeds are identities, not proof that an installed route can execute. */
exports.BUILTIN_DESCRIPTORS = Object.fromEntries([['claude', 'Claude Code'], ['codex', 'Codex'], ['agy', 'Antigravity'], ['grok', 'Grok'], ['kimi', 'Kimi Code'], ['muse', 'Muse Code']]
    .map(([provider, product]) => [provider, { schemaVersion: 1, provider, product, adapterRevision: 'unverified', capabilities: [{ name: 'execution', state: 'unknown', scope: 'current adapter', evidence: [] }] }]));
/** Validate untrusted data without interpreting any source text as commands. */
function admitDescriptor(value, currentFingerprints = {}, now = new Date()) {
    const issues = [];
    if (!Number.isFinite(now.getTime()))
        return { admitted: false, issues: [{ field: 'now', reason: 'invalid date' }] };
    const fail = (field, reason) => issues.push({ field, reason });
    if (!value || typeof value !== 'object' || Array.isArray(value))
        return { admitted: false, issues: [{ field: 'descriptor', reason: 'expected object' }] };
    const d = value;
    for (const key of Object.keys(d))
        if (!['schemaVersion', 'provider', 'product', 'adapterRevision', 'capabilities'].includes(key))
            fail(key, 'unknown field');
    if (d.schemaVersion !== 1)
        fail('schemaVersion', 'unsupported or missing schema');
    if (!['claude', 'codex', 'agy', 'grok', 'kimi', 'muse'].includes(d.provider))
        fail('provider', 'unknown or missing provider');
    for (const k of ['product', 'adapterRevision'])
        if (typeof d[k] !== 'string' || !d[k].trim())
            fail(k, 'required');
    if (!Array.isArray(d.capabilities) || !d.capabilities.length)
        fail('capabilities', 'required nonempty array');
    else {
        const seen = new Map();
        d.capabilities.forEach((c, i) => {
            const p = `capabilities[${i}]`;
            if (!c || typeof c !== 'object' || Array.isArray(c)) {
                fail(p, 'expected object');
                return;
            }
            for (const key of Object.keys(c))
                if (!['name', 'state', 'scope', 'condition', 'evidence'].includes(key))
                    fail(`${p}.${key}`, 'unknown field');
            for (const k of ['name', 'scope'])
                if (typeof c[k] !== 'string' || !c[k].trim())
                    fail(`${p}.${k}`, 'required');
            if (!['supported', 'unsupported', 'unknown', 'conditional'].includes(c.state))
                fail(`${p}.state`, 'invalid state');
            if (c.state === 'conditional' && (typeof c.condition !== 'string' || !c.condition.trim()))
                fail(`${p}.condition`, 'required for conditional claim');
            const key = `${c.name}\0${c.scope}`;
            if (seen.has(key))
                fail(p, seen.get(key) === c.state ? 'duplicate claim' : 'conflicting claim');
            else
                seen.set(key, c.state);
            if (!Array.isArray(c.evidence)) {
                fail(`${p}.evidence`, 'required array');
                return;
            }
            if ((c.state === 'supported' || c.state === 'unsupported') && !c.evidence.length)
                fail(`${p}.evidence`, 'definite claim requires evidence');
            c.evidence.forEach((e, j) => {
                const ep = `${p}.evidence[${j}]`;
                if (!e || typeof e !== 'object' || Array.isArray(e)) {
                    fail(ep, 'expected object');
                    return;
                }
                for (const k of Object.keys(e))
                    if (!['id', 'kind', 'source', 'observedAt', 'expiresAt', 'fingerprint'].includes(k))
                        fail(`${ep}.${k}`, 'unknown field');
                for (const k of ['id', 'source', 'fingerprint'])
                    if (typeof e[k] !== 'string' || !e[k].trim())
                        fail(`${ep}.${k}`, 'required');
                if (!['documented', 'advertised', 'configured', 'implemented', 'verified'].includes(e.kind))
                    fail(`${ep}.kind`, 'invalid evidence class');
                const observed = Date.parse(e.observedAt), expiry = Date.parse(e.expiresAt);
                if (!Number.isFinite(observed) || observed > now.getTime())
                    fail(`${ep}.observedAt`, 'invalid or future observation');
                if (!Number.isFinite(expiry) || expiry <= now.getTime() || expiry <= observed)
                    fail(`${ep}.expiresAt`, 'invalid or stale evidence');
                if (typeof e.id === 'string' && (!currentFingerprints[e.id] || currentFingerprints[e.id] !== e.fingerprint))
                    fail(`${ep}.fingerprint`, 'evidence drift');
            });
            if (c.state === 'supported' && !['implemented', 'verified'].every(kind => c.evidence.some((e) => e?.kind === kind)))
                fail(`${p}.evidence`, 'support requires implementation and scoped verification');
        });
    }
    return { admitted: issues.length === 0, issues };
}
/** Resolve against the environment actually passed to the worker; never consult legacy Kimi roots. */
function effectiveConfigRoot(provider, env, home) {
    const defaults = { claude: '.claude', codex: '.codex', agy: '.gemini/antigravity-cli', grok: '.grok', kimi: '.kimi-code', muse: '.config/muse' };
    const overrides = { claude: 'CLAUDE_CONFIG_DIR', codex: 'CODEX_HOME', kimi: 'KIMI_CODE_HOME' };
    const name = overrides[provider];
    if (provider === 'muse' && env.XDG_CONFIG_HOME)
        return { path: (0, node_path_2.join)(env.XDG_CONFIG_HOME, 'muse'), provenance: 'environment:XDG_CONFIG_HOME', product: exports.BUILTIN_DESCRIPTORS.muse.product };
    return { path: name && env[name] ? env[name] : (0, node_path_2.join)(home, defaults[provider]), provenance: name && env[name] ? `environment:${name}` : 'worker-home', product: exports.BUILTIN_DESCRIPTORS[provider].product };
}
/** Only explicit scalar keys are retained; callers cannot accidentally persist hooks or credentials. */
function projectEffectiveSettings(layers, allowedKeys) {
    const values = {}, provenance = {};
    const safe = /^(model|effort|sandbox|mode|permissionProfile)$/;
    for (const layer of layers)
        for (const key of allowedKeys) {
            const v = layer.values[key];
            if (safe.test(key) && ((typeof v === 'string' && /^[a-zA-Z0-9_.:/-]{1,80}$/.test(v) && !/(token|secret|password|api.?key|bearer)/i.test(v)) || (typeof v === 'number' && Number.isFinite(v)) || typeof v === 'boolean')) {
                values[key] = typeof v === 'string' ? 'sha256:' + (0, node_crypto_1.createHash)('sha256').update(v).digest('hex') : v;
                provenance[key] = layer.source;
            }
        }
    const stable = Object.keys(values).sort().map(k => [k, values[k], provenance[k]]);
    return { values, provenance, fingerprint: (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(stable)).digest('hex') };
}
/** Compile reviewed workbook projection rows as conditional claims; they are not execution receipts.
 * Caller supplies the parsed, hash-verified projection and a revision fingerprint. */
function compileKnowledgeProjection(projection, revision) {
    if (!revision || !/^[a-f0-9]{64}$/i.test(revision))
        throw new Error('A verified projection fingerprint is required');
    const input = projection;
    if (!input || input.schema_version !== 1 || !Array.isArray(input.tables?.connectors))
        throw new Error('Invalid connector projection');
    const columns = [['Headless', 'per-turn'], ['Exact resume', 'resume'], ['Persistent transport', 'persistent'], ['Mid-turn input', 'mid-turn'], ['Per-call MCP', 'mcp'], ['Toolless mode', 'toolless'], ['Effort binding', 'effort']];
    const ids = Object.keys(exports.BUILTIN_DESCRIPTORS);
    if (input.tables.connectors.length !== ids.length)
        throw new Error('Incomplete connector projection');
    const seen = new Set();
    return input.tables.connectors.map((row) => {
        if (!row || !ids.includes(row.Connector) || seen.has(row.Connector))
            throw new Error('Unknown or duplicate connector');
        seen.add(row.Connector);
        const base = exports.BUILTIN_DESCRIPTORS[row.Connector];
        const observed = Date.parse(row['Verified date']), expires = Date.parse(row['Review due']);
        if (!Number.isFinite(observed) || !Number.isFinite(expires) || expires <= observed)
            throw new Error(`Invalid dates for ${row.Connector}`);
        const evidence = { id: 'workbook-projection', kind: 'configured', source: 'docs/connector-knowledge/connector-capabilities.json', observedAt: new Date(observed).toISOString(), expiresAt: new Date(expires).toISOString(), fingerprint: revision };
        const capabilities = columns.map(([column, name]) => {
            if (typeof row[column] !== 'string' || !row[column].trim())
                throw new Error(`Missing ${row.Connector}.${column}`);
            const cell = row[column];
            const state = /^(Unsupported|Not settable)/i.test(cell) ? 'unsupported' : /^(Candidate|Unknown|Unverified)/i.test(cell) ? 'unknown' : 'conditional';
            return { name, state, scope: 'reviewed adapter record; installed behavior and policy require verification', condition: cell.slice(0, 300), evidence: [{ ...evidence, kind: state === 'unsupported' ? 'implemented' : 'configured' }] };
        });
        capabilities.push({ name: 'native-protocol-candidate', state: 'unknown', scope: 'not admitted by current adapter', evidence: [] });
        capabilities.push({ name: 'execution', state: 'unknown', scope: 'current adapter', evidence: [] });
        return { ...base, adapterRevision: revision, capabilities };
    });
}
/** Verify every referenced source rather than silently treating an installed package as source-complete. */
function loadKnowledgePack(root) {
    const issues = [];
    const digest = (b) => (0, node_crypto_1.createHash)('sha256').update(b).digest('hex');
    const base = (0, node_path_1.resolve)(root);
    const read = (relative) => {
        const absolute = (0, node_path_1.resolve)(base, relative);
        if (!absolute.startsWith(base + node_path_1.sep)) {
            issues.push({ field: relative, reason: 'invalid path' });
            return;
        }
        try {
            return (0, node_fs_1.readFileSync)(absolute);
        }
        catch {
            issues.push({ field: relative, reason: 'unavailable for verification' });
            return;
        }
    };
    const pack = 'docs/connector-knowledge/';
    const bytes = read(pack + 'connector-capabilities.json'), manifest = read(pack + 'source-manifest.json'), workbook = read(pack + 'connector-capabilities.xlsx');
    if (!bytes || !manifest || !workbook)
        return { descriptors: [], issues };
    let data, entries;
    try {
        data = JSON.parse(bytes.toString('utf8'));
        entries = JSON.parse(manifest.toString('utf8'));
    }
    catch {
        return { descriptors: [], issues: [...issues, { field: 'knowledge pack', reason: 'malformed JSON' }] };
    }
    if (digest(workbook) !== data.workbook_sha256)
        issues.push({ field: 'workbook', reason: 'fingerprint mismatch' });
    if (digest(manifest) !== data.source_manifest_sha256)
        issues.push({ field: 'source manifest', reason: 'fingerprint mismatch' });
    if (!Array.isArray(entries))
        issues.push({ field: 'source manifest', reason: 'invalid entries' });
    else
        for (const entry of entries) {
            if (!entry || typeof entry.path !== 'string' || !/^[a-f0-9]{64}$/.test(entry.sha256)) {
                issues.push({ field: 'source manifest', reason: 'invalid entry' });
                continue;
            }
            if (entry.normalization !== undefined && entry.normalization !== 'lf') {
                issues.push({ field: entry.path, reason: 'unknown source normalization' });
                continue;
            }
            const file = read(entry.path);
            const sourceBytes = file && entry.normalization === 'lf' ? Buffer.from(file.toString('binary').replace(/\r\n/g, '\n'), 'binary') : file;
            if (sourceBytes && digest(sourceBytes) !== entry.sha256)
                issues.push({ field: entry.path, reason: 'source drift' });
        }
    const fingerprint = digest(bytes);
    try {
        return { descriptors: compileKnowledgeProjection(data, fingerprint), fingerprint, issues };
    }
    catch (error) {
        return { descriptors: [], fingerprint, issues: [...issues, { field: 'projection', reason: error instanceof Error ? error.message : 'invalid projection' }] };
    }
}
//# sourceMappingURL=index.js.map