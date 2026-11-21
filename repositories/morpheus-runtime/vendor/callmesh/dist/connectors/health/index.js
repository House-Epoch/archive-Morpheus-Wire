"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.assessConnector = assessConnector;
const unknown = () => ({ state: 'unknown', detail: 'No current scoped evidence' });
/** Filesystem-only discovery; never invokes a provider CLI, login, install, update, or a model request. Explicit observations must be scoped by the caller. */
async function assessConnector(driver, options = {}) {
    const now = options.now ?? new Date();
    if (!Number.isFinite(now.getTime()))
        throw new Error('Invalid assessment time');
    const discovery = driver.discoverReadOnly ? await driver.discoverReadOnly(options.binaryPath) : { provider: driver.provider, installed: false, Platform: process.platform, searchedPaths: [], binaryPath: undefined, version: undefined };
    const installation = { state: !driver.discoverReadOnly ? 'unknown' : discovery.installed && !!discovery.binaryPath ? 'pass' : 'fail', detail: !driver.discoverReadOnly ? 'Read-only discovery unavailable' : discovery.installed && discovery.binaryPath ? 'Binary located without execution' : 'Binary not located', observedAt: now.toISOString() };
    const dimensions = ['configuration', 'authentication', 'entitlement', 'protocol', 'execution', 'requiredTools', 'policy'];
    const fields = {};
    for (const key of dimensions) {
        const o = options.observations?.[key];
        const observed = o?.observedAt ? Date.parse(o.observedAt) : NaN;
        const expires = o?.expiresAt ? Date.parse(o.expiresAt) : NaN;
        fields[key] = o && !(o.state === 'not_applicable' && ['configuration', 'authentication', 'protocol', 'execution', 'policy'].includes(key)) && ['pass', 'fail', 'unknown', 'not_applicable'].includes(o.state) && Number.isFinite(observed) && observed <= now.getTime() && Number.isFinite(expires) && expires > now.getTime() && expires > observed ? { ...o } : unknown();
    }
    const states = [installation, ...dimensions.map(k => fields[k])];
    const state = states.some(o => o.state === 'fail') ? 'fail' : states.some(o => o.state === 'unknown') ? 'unknown' : 'pass';
    return { provider: driver.provider, installation, ...fields, readiness: { state, detail: state === 'pass' ? 'All required evidence passes' : `Readiness ${state}: ${[...(!discovery.installed || !discovery.binaryPath ? ['installation'] : []), ...dimensions.filter(k => fields[k].state === (state === 'fail' ? 'fail' : 'unknown'))].join(', ')}` }, binaryPath: discovery.binaryPath, version: discovery.version };
}
//# sourceMappingURL=index.js.map