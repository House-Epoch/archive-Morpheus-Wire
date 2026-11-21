// READ BUDGETS (WP4, spec 2026-11-09): every LLM-facing read has a token budget and pagination. Defaults: brief 2K tokens,
// cards 8K, node 3K. A read fills its lists in priority order until the next item would pass the budget; whatever is left is
// reported in `page` with a cursor to ask for it, so nothing is silently lost. Tokens are counted with gpt-tokenizer over the
// JSON the tool returns (the same text the agent receives).
import { countTokens } from 'gpt-tokenizer';

export const READ_BUDGETS = Object.freeze({ brief: 2000, cards: 8000, node: 3000 });
export const tokensOf = v => countTokens(JSON.stringify(v));

/**
 * base: the object without the paged lists. lists: [{key, items}] in priority order; cursors: {key: offset}.
 * Returns {out, page, tokens}: out = base + each list cut to fit, page[key] = {from, returned, total, next_cursor?}.
 * The first list always returns at least one item when it has any, so a cursor can always move forward.
 */
export function fitBudget(base, lists, budget, cursors = {}) {
  const out = { ...base };
  const page = {};
  for (const { key } of lists) out[key] = [];
  let first = true;
  for (const { key, items } of lists) {
    const from = Math.max(0, Math.min(items.length, Number(cursors?.[key]) || 0));
    const rest = items.slice(from);
    // largest prefix of rest that keeps the whole payload within budget (binary search on the prefix length)
    let lo = 0, hi = rest.length;
    while (lo < hi) {
      const mid = Math.ceil((lo + hi) / 2);
      out[key] = rest.slice(0, mid);
      if (tokensOf({ ...out, page: { ...page, [key]: { from, returned: mid, total: items.length, next_cursor: 0 } } }) <= budget) lo = mid; else hi = mid - 1;
    }
    const take = first && rest.length && lo === 0 ? 1 : lo;
    out[key] = rest.slice(0, take);
    page[key] = { from, returned: take, total: items.length, ...(from + take < items.length ? { next_cursor: from + take } : {}) };
    if (rest.length) first = false;
  }
  out.page = page;
  // the page notes themselves cost tokens the search could not see in full: give back items from the last lists until it fits
  for (let k = lists.length - 1; k >= 0 && tokensOf(out) > budget; ) {
    const { key, items } = lists[k], pg = page[key];
    if (pg.returned <= (k === 0 ? 1 : 0)) { k--; continue; }
    out[key] = out[key].slice(0, -1);
    pg.returned -= 1; pg.next_cursor = pg.from + pg.returned;
    if (pg.next_cursor >= items.length) delete pg.next_cursor;
  }
  return { out, page, tokens: tokensOf(out) };
}

/** ['time_point_0001','time_point_0002','time_point_0004'] -> ['time_point_0001..time_point_0002', 'time_point_0004'] (by the given order) */
export function tpRanges(ids = [], orderOf = id => Number(String(id).match(/(\d+)(?:_(\d+))?$/)?.[1] ?? NaN)) {
  const sorted = [...new Set(ids)].sort((a, b) => (orderOf(a) - orderOf(b)) || String(a).localeCompare(String(b)));
  const out = [];
  let start = null, prev = null;
  for (const id of sorted) {
    if (start !== null && orderOf(id) === orderOf(prev) + 1) { prev = id; continue; }
    if (start !== null) out.push(start === prev ? start : `${start}..${prev}`);
    start = prev = id;
  }
  if (start !== null) out.push(start === prev ? start : `${start}..${prev}`);
  return out;
}
