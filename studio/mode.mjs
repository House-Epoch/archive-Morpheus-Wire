// The Studio's two working modes (Morpheus Wire plan Phase 7, principle 10: adaptive autonomy,
// negotiated in conversation). One agent, two modes:
//   'build' — build with me: the Socratic co-production flow. One question at a time, propose and
//             confirm, approval machinery waits for the person. The default: a project that never
//             negotiated a mode behaves exactly as the Studio always has.
//   'make'  — just make it: the agent runs the flow end to end itself. Delegated approval is
//             confined to this mode (see Plan-Phase7-Report-2026-11-10.md for the press list).
// The mode is per-project state on the project record (store.setProject { mode }), read at every
// turn start and changeable mid-conversation through the set_mode chat tool. Mode is a working
// preference, never a semantic judgment: code stores and applies it; the agent and the person
// negotiate it in words (principle 6).
import { DEADLINE_MS, TOOL_BUDGET_MS, TOOL_ROUNDS, TOOL_WAIT_MS } from './chat.mjs';

export const MODES = ['build', 'make'];
export const DEFAULT_MODE = 'build';

export const isMode = value => MODES.includes(value);
export const modeOf = record => (isMode(record?.mode) ? record.mode : DEFAULT_MODE);

/** The project's mode from the store's project record; the default when unreadable or unset. */
export async function readMode(store, user, project) {
  try {
    if (typeof store?.getProjects !== 'function' || !user || !project) return DEFAULT_MODE;
    const projects = await store.getProjects(user);
    return modeOf(projects?.[project]);
  } catch { return DEFAULT_MODE; }
}

/** Persist the mode on the project record. Throws on an invalid mode (the store validates too). */
export async function writeMode(store, user, project, mode) {
  if (!isMode(mode)) throw new Error('invalid_mode');
  await store.setProject(user, project, { mode });
  return mode;
}

/**
 * The turn budgets of a mode. Build keeps the shipped constants: a person waits on the reply, so a
 * turn is short. Make carries NO budget allotment (Nik, 2026-11-11: no gates around budget — the
 * run just runs to the end of the flow; the person manages their own credits, and the only stop is
 * a provider refusing). Its deadline, tool budget, rounds and turns are therefore effectively
 * unbounded (a day, a hundred thousand); the per-call wait stays, as a hang guard on a single call
 * that never returns — it is not a budget and never stops work that is still returning.
 */
export function modeBudgets(mode) {
  if (mode === 'make') return { deadlineMs: 86400000, toolBudgetMs: 86340000, maxToolRounds: 100000, toolWaitMs: 120000, maxTurns: 100000 };
  return { deadlineMs: DEADLINE_MS, toolBudgetMs: TOOL_BUDGET_MS, maxToolRounds: TOOL_ROUNDS, toolWaitMs: TOOL_WAIT_MS, maxTurns: 12 };
}
