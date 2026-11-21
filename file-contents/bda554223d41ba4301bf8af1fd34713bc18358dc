import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { sanitizeTelemetryPayload } from '../observability/trace-and-report.mjs';

export const DEFAULT_USD_CAP = 20.0;
export const SUPPORTED_SPEND_PROVIDERS = Object.freeze([
  'anthropic',
  'openai',
  'higgsfield',
]);

const PROVIDER_ENV_KEYS = Object.freeze({
  anthropic: ['ANTHROPIC_API_KEY'],
  openai: ['OPENAI_API_KEY', 'OPENAI_API'],
  higgsfield: ['HIGGSFIELD_API_KEY', 'HIGGSFIELD_KEY'],
});

const BYO_TO_SPEND_PROVIDER = Object.freeze({
  anthropic: 'anthropic',
  anthropic_api_key: 'anthropic',
  openai: 'openai',
  openai_api_key: 'openai',
  higgsfield: 'higgsfield',
  higgsfield_api_key: 'higgsfield',
  higgsfield_connector: 'higgsfield',
});

function round4(n) {
  return Math.round(Number(n) * 10000) / 10000;
}

export function normalizeSpendProvider(provider) {
  const key = String(provider ?? '').trim().toLowerCase();
  const mapped = BYO_TO_SPEND_PROVIDER[key];
  if (!mapped) {
    throw new Error(`Unsupported spend provider "${provider}"; expected anthropic|openai|higgsfield`);
  }
  return mapped;
}

/**
 * Detects configured BYO environment credentials without ever returning plaintext secrets.
 * Supports `OPENAI_API` alongside `OPENAI_API_KEY`.
 */
export function detectEnvByoStatus(env = process.env) {
  const results = [];
  for (const [provider, varNames] of Object.entries(PROVIDER_ENV_KEYS)) {
    let matchedVar = null;
    let hintLast4 = null;
    for (const varName of varNames) {
      const val = env?.[varName];
      if (typeof val === 'string' && val.trim().length > 0) {
        matchedVar = varName;
        hintLast4 = val.trim().slice(-4);
        break;
      }
    }
    results.push({
      provider: `${provider}_api_key`,
      spendProvider: provider,
      envVarMatched: matchedVar,
      connected: Boolean(matchedVar),
      keyHintLast4: hintLast4,
      status: matchedVar ? 'connected' : 'disconnected',
    });
  }
  return results;
}

/**
 * Resolves a BYO secret from environment strictly inside server-side adapter boundaries.
 * Supports `OPENAI_API` alongside `OPENAI_API_KEY`. Never expose return value to HTTP/UI/logs.
 */
export function resolveEnvByoSecret(provider, env = process.env) {
  const norm = normalizeSpendProvider(provider);
  const varNames = PROVIDER_ENV_KEYS[norm] ?? [];
  for (const varName of varNames) {
    const val = env?.[varName];
    if (typeof val === 'string' && val.trim().length > 0) {
      return {
        provider: norm,
        envVar: varName,
        keyHintLast4: val.trim().slice(-4),
        secret: val.trim(),
      };
    }
  }
  return null;
}

/**
 * Persistent + in-memory API Spend Tracker enforcing a hard `$20.00` (`usd_cap: 20.00`)
 * fail-closed budget ceiling across `anthropic`, `openai`, and `higgsfield`.
 */
export class ApiSpendTracker {
  constructor({
    usdCap = DEFAULT_USD_CAP,
    persistPath = null,
    initialEntries = [],
  } = {}) {
    const cap = Number(usdCap);
    if (!Number.isFinite(cap) || cap <= 0) {
      throw new Error('usdCap must be a positive number');
    }
    this.usdCap = round4(cap);
    this.persistPath = persistPath ? path.resolve(persistPath) : null;
    this.entries = [];

    if (this.persistPath && fs.existsSync(this.persistPath)) {
      try {
        const raw = JSON.parse(fs.readFileSync(this.persistPath, 'utf8'));
        if (Array.isArray(raw?.entries)) {
          this.entries = raw.entries;
        }
        if (Number.isFinite(raw?.usd_cap) && raw.usd_cap > 0 && raw.usd_cap <= this.usdCap) {
          this.usdCap = round4(raw.usd_cap);
        }
      } catch {
        // Corrupt file should not silently raise budget; start clean at 0 under cap.
        this.entries = [];
      }
    }

    if (Array.isArray(initialEntries) && initialEntries.length > 0 && this.entries.length === 0) {
      for (const entry of initialEntries) {
        this.record(entry);
      }
    }
  }

  #persist() {
    if (!this.persistPath) return;
    fs.mkdirSync(path.dirname(this.persistPath), { recursive: true });
    const tmpPath = `${this.persistPath}.tmp-${process.pid}-${Date.now()}`;
    const payload = {
      contract: 'runtime.spend_ledger/1',
      usd_cap: this.usdCap,
      updated_at: new Date().toISOString(),
      entries: this.entries,
    };
    fs.writeFileSync(tmpPath, JSON.stringify(payload, null, 2), 'utf8');
    fs.renameSync(tmpPath, this.persistPath);
  }

  getTotalSpentUsd({ projectId = null } = {}) {
    const filtered = projectId
      ? this.entries.filter((e) => e.projectId === projectId)
      : this.entries;
    const sum = filtered.reduce((acc, e) => acc + Number(e.usd ?? 0), 0);
    return round4(sum);
  }

  checkBudget({ estimatedUsd = 0, projectId = null } = {}) {
    const requested = round4(Number(estimatedUsd));
    if (!Number.isFinite(requested) || requested < 0) {
      return {
        allowed: false,
        code: 'invalid_spend_amount',
        message: 'Spend amount must be a non-negative finite number',
      };
    }
    // Global hard cap across all projects + per-project view
    const globalSpent = this.getTotalSpentUsd();
    const remaining = round4(Math.max(0, this.usdCap - globalSpent));
    if (globalSpent + requested > this.usdCap + 1e-9) {
      return {
        allowed: false,
        code: 'budget_cap_exceeded',
        usd_cap: this.usdCap,
        spent_usd: globalSpent,
        remaining_usd: remaining,
        requested_usd: requested,
        projectId,
        message: `Estimated $${requested.toFixed(4)} exceeds remaining $${remaining.toFixed(4)} of hard $${this.usdCap.toFixed(2)} cap.`,
      };
    }
    return {
      allowed: true,
      code: null,
      usd_cap: this.usdCap,
      spent_usd: globalSpent,
      remaining_usd: remaining,
      requested_usd: requested,
      remaining_after_usd: round4(this.usdCap - globalSpent - requested),
    };
  }

  /**
   * Atomically verifies budget ceiling and records a spend entry.
   * Throws/returns fail-closed `budget_cap_exceeded` if `usd_cap` would be exceeded.
   */
  record({
    provider,
    model = 'unknown',
    operation = 'api_call',
    usd = 0,
    projectId = 'proj_default',
    requestId = null,
    keyHintLast4 = null,
    metadata = {},
  }) {
    const normProvider = normalizeSpendProvider(provider);
    const amount = round4(Number(usd));
    if (!Number.isFinite(amount) || amount < 0) {
      const err = new Error('Spend amount must be >= 0');
      err.code = 'invalid_spend_amount';
      throw err;
    }

    const budgetCheck = this.checkBudget({ estimatedUsd: amount, projectId });
    if (!budgetCheck.allowed) {
      const err = new Error(budgetCheck.message);
      err.code = 'budget_cap_exceeded';
      err.detail = budgetCheck;
      throw err;
    }

    const entry = sanitizeTelemetryPayload({
      entry_id: `sp_${crypto.randomUUID().slice(0, 12)}`,
      recorded_at: new Date().toISOString(),
      projectId,
      provider: normProvider,
      model: String(model),
      operation: String(operation),
      usd: amount,
      requestId: requestId ?? `req_sp_${crypto.randomUUID().slice(0, 8)}`,
      ...(keyHintLast4 ? { keyHintLast4: String(keyHintLast4).slice(-4) } : {}),
      metadata: metadata && typeof metadata === 'object' ? metadata : {},
    });

    this.entries.push(entry);
    this.#persist();
    return {
      ok: true,
      entry,
      summary: this.getLedgerSummary({ projectId }),
    };
  }

  getLedgerSummary({ projectId = null } = {}) {
    const globalSpent = this.getTotalSpentUsd();
    const projectSpent = projectId ? this.getTotalSpentUsd({ projectId }) : globalSpent;
    const relevantEntries = projectId
      ? this.entries.filter((e) => e.projectId === projectId)
      : this.entries;

    const byProvider = {
      anthropic: 0,
      openai: 0,
      higgsfield: 0,
    };
    for (const e of relevantEntries) {
      if (e.provider in byProvider) {
        byProvider[e.provider] = round4(byProvider[e.provider] + Number(e.usd ?? 0));
      }
    }

    return {
      contract: 'runtime.spend_ledger/1',
      usd_cap: this.usdCap,
      spent_usd: globalSpent,
      project_spent_usd: projectSpent,
      remaining_usd: round4(Math.max(0, this.usdCap - globalSpent)),
      budget_exceeded: globalSpent >= this.usdCap - 1e-9,
      by_provider: byProvider,
      entry_count: relevantEntries.length,
      entries: relevantEntries.slice(-100),
    };
  }
}

export function createApiSpendTracker(options = {}) {
  return new ApiSpendTracker(options);
}
