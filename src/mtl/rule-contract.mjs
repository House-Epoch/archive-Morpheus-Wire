/**
 * Strict rule-parameter contracts (ND-004).
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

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

  // story= and ^N conflict (ND-001)
  if (statement.code === 'bld' && rule.conflict?.storyAndCaret === 'reject-unless-equal') {
    const storyArg = args.story;
    const caret = statement.storiesUp ?? 0;
    if (storyArg != null && caret > 0 && Number(storyArg) !== Number(caret)) {
      throw Object.assign(new Error('bld story= conflicts with ^ story operator'), {
        code: 'MCG310',
        site: 'R:' + (statement.line ?? 'bld'),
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
    heightM: (above + basement) * 3,
  };
}
