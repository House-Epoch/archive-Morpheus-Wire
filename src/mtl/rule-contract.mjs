/**
 * Strict rule-parameter contracts (ND-004).
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { INTERIOR_STOREY_HEIGHT_M } from '../pcg/interiors.mjs';

const CONTRACTS_PATH = resolve(dirname(fileURLToPath(import.meta.url)), '../../spec/rule-contracts.json');

let cached;

export function loadRuleContracts() {
  cached ??= JSON.parse(readFileSync(CONTRACTS_PATH, 'utf8'));
  return cached;
}

/**
 * Validate a parsed rule statement against the closed parameter set.
 * @throws {{ code: string, message: string, site: string }}
 */
export function validateRuleStatement(statement, contracts = loadRuleContracts()) {
  const rule = contracts.rules[statement.code];
  if (!rule) {
    throw Object.assign(new Error('Unknown rule code ' + statement.code), {
      code: 'MCG204',
      site: 'R:' + (statement.line ?? statement.code),
    });
  }

  const args = statement.args ?? {};
  const allowed = new Set(Object.keys(rule.callParameters ?? {}));
  for (const key of Object.keys(args)) {
    if (!allowed.has(key)) {
      throw Object.assign(new Error('Unknown rule parameter ' + key + ' for ' + statement.code), {
        code: 'MCG310',
        site: 'R:' + (statement.line ?? statement.code),
      });
    }
  }

  for (const [key, contract] of Object.entries(rule.callParameters ?? {})) {
    const value = args[key];
    if (value === undefined || value === null) {
      if (contract.required === true) {
        throw Object.assign(new Error('Missing required rule parameter ' + key + ' for ' + statement.code), {
          code: 'MCG310',
          site: 'R:' + (statement.line ?? statement.code),
        });
      }
      continue;
    }
    const invalidInteger = contract.type === 'integer' && !Number.isSafeInteger(value);
    const invalidNumber = contract.type === 'number' && (typeof value !== 'number' || !Number.isFinite(value));
    const belowMinimum = typeof value === 'number' && contract.min != null && value < contract.min;
    const aboveMaximum = typeof value === 'number' && contract.max != null && value > contract.max;
    const invalidEnum = contract.type === 'enum' && !contract.values?.includes(String(value));
    if (invalidInteger || invalidNumber || belowMinimum || aboveMaximum || invalidEnum) {
      throw Object.assign(new Error('Rule parameter ' + key + ' is out of range for ' + statement.code), {
        code: 'MCG310',
        site: 'R:' + (statement.line ?? statement.code),
      });
    }
  }

  for (const [field, contract] of Object.entries(rule.suffixOperators ?? {})) {
    const value = statement[field] ?? 0;
    if (!value) continue;
    if (!Number.isSafeInteger(value) || value < contract.min || value > contract.max) {
      throw Object.assign(new Error('Rule suffix ' + field + ' is out of range for ' + statement.code), {
        code: 'MCG310',
        site: 'R:' + (statement.line ?? statement.code),
      });
    }
  }

  const density = statement.density;
  const densityContract = contracts.globalModifiers?.dn;
  if (density != null && (
    !Number.isSafeInteger(density) ||
    density < (densityContract?.min ?? 0) ||
    density > (densityContract?.max ?? Number.MAX_SAFE_INTEGER)
  )) {
    throw Object.assign(new Error('Rule density modifier is out of range for ' + statement.code), {
      code: 'MCG310',
      site: 'R:' + (statement.line ?? statement.code),
    });
  }
  if (args.dn != null && density != null && Number(args.dn) !== Number(density)) {
    throw Object.assign(new Error('Conflicting call and rule density for ' + statement.code), {
      code: 'MCG310',
      site: 'R:' + (statement.line ?? statement.code),
    });
  }

  // story= and ^N conflict (ND-001)
  if (statement.code === 'hs' && rule.conflict?.storyAndCaret === 'reject-unless-equal') {
    const storyArg = args.story;
    const caret = statement.storiesUp ?? 0;
    if (storyArg != null && caret > 0 && Number(storyArg) !== Number(caret)) {
      throw Object.assign(new Error('hs story= conflicts with ^ story operator'), {
        code: 'MCG310',
        site: 'R:' + (statement.line ?? 'hs'),
      });
    }
  }

  return true;
}

/**
 * Resolve above-ground and basement story counts (ND-001).
 * ^N and story=N are total above-ground counts (not additive on top of default).
 */
export function resolveStoryCounts(statement) {
  const caret = statement.storiesUp ?? 0;
  const basement = statement.storiesDown ?? 0;
  const storyArg = statement.args?.story;
  let above;
  if (caret > 0) above = caret;
  else if (storyArg != null && storyArg !== 'auto') above = Number(storyArg);
  else above = 1;
  if (!Number.isFinite(above) || above < 1) above = 1;
  return {
    aboveGround: above,
    basement,
    totalLevels: above + basement,
    heightM: (above + basement) * INTERIOR_STOREY_HEIGHT_M,
  };
}
