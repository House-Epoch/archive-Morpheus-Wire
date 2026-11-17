"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.PROMOTE_LEASE_MS = void 0;
exports.promoteUnderLease = promoteUnderLease;
const repo_leases_1 = require("./repo-leases");
const lock_ticket_1 = require("./lock-ticket");
/** How long a promote may hold its repository lease before another holder may take it over. */
exports.PROMOTE_LEASE_MS = 10 * 60_000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const self = () => ({ pid: process.pid, startMs: lock_ticket_1.PROCESS_START_MS });
/**
 * Runs a promote under its repository lease: lease first, then the work, then the record (`record` takes the room's
 * ledger lock only for its one append), then release. `pauseMs` holds the lease idle first (tests read it from the
 * environment before the first await).
 */
async function promoteUnderLease(cd, opts, pauseMs, record, leaseDir) {
    const repoKey = (0, repo_leases_1.canonicalRepoKey)(cd);
    const lease = await (0, repo_leases_1.acquireRepoLease)(repoKey, self(), exports.PROMOTE_LEASE_MS, { dir: leaseDir });
    try {
        if (pauseMs > 0)
            await sleep(pauseMs);
        const result = opts.run ? await opts.run({ repoKey, fence: lease.fence }) : undefined;
        const out = { repoKey, fence: lease.fence, member: opts.member, result };
        await record(out);
        return out;
    }
    finally {
        lease.release();
    }
}
//# sourceMappingURL=promote.js.map