/**
 * Gate H / MCG-GATE-01 — offline multi-proxy tokenizer inventory for every
 * published SpatialLang mnemonic. Live model tokenizers can plug in later; CI stays offline.
 */

/** Target models with offline stand-in tokenizers (not official vendor APIs). */
export const TARGET_TOKENIZERS = [
  {
    id: 'char-proxy-v1',
    models: ['generic-offline', 'spatiallang-ci'],
    note: 'chars/4 floor with short-mnemonic boost',
  },
  {
    id: 'word-proxy-v1',
    models: ['grok-4.3-proxy', 'claude-proxy'],
    note: 'whitespace + punctuation split; mnemonics are usually 1 token',
  },
  {
    id: 'bpe-proxy-v1',
    models: ['gpt-4o-proxy', 'cl100k-proxy'],
    note: 'greedy 1–3 char chunks + digits; approximates BPE fragmentation risk',
  },
];

/**
 * Collect every mnemonic code from the published registry artifacts.
 * @returns {{ code: string, namespace: string, id: string }[]}
 */
export function listAllMnemonics(registry) {
  const out = [];
  const push = (namespace, items, codeKey = 'code', idKey = 'id') => {
    for (const item of items || []) {
      const code = item[codeKey];
      if (!code) continue;
      out.push({
        code: String(code),
        namespace,
        id: String(item[idKey] ?? code),
      });
    }
  };

  push('object', registry.entries);
  push('material', registry.materials);
  push('relation', registry.relations);
  push('pose', registry.poses);
  push('camera', registry.cameras);
  push('rule', registry.rules);
  push('statement', registry.statements || [], 'prefix', 'id');

  // Wire prefixes always included even if statements array omitted
  const prefixes = new Set((registry.statements || []).map((s) => s.prefix));
  for (const p of ['W', 'P', 'R', 'L', 'C', 'X', 'A', 'K', 'M', 'D', 'Q', 'E']) {
    if (!prefixes.has(p)) out.push({ code: p, namespace: 'statement', id: 'statement.' + p });
  }

  // Deduplicate by namespace+code
  const seen = new Set();
  return out.filter((m) => {
    const k = m.namespace + ':' + m.code;
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  });
}

/** char-proxy: ~4 chars per token, min 1 */
export function tokenizeCharProxy(text) {
  const s = String(text ?? '');
  if (!s) return [];
  if (/^[a-z]{1,4}$/i.test(s) || /^[WPRLCAXKMDQE]$/.test(s)) return [s];
  const n = Math.max(1, Math.ceil(s.length / 4));
  const parts = [];
  const step = Math.ceil(s.length / n);
  for (let i = 0; i < s.length; i += step) parts.push(s.slice(i, i + step));
  return parts;
}

/** word-proxy: split on non-alphanumeric */
export function tokenizeWordProxy(text) {
  const s = String(text ?? '').trim();
  if (!s) return [];
  return s.split(/[^A-Za-z0-9_]+/).filter(Boolean);
}

/**
 * bpe-proxy: prefer whole mnemonic if short; else 1–3 char pieces + digit runs.
 * Flags multi-piece codes as fragmentation risk.
 */
export function tokenizeBpeProxy(text) {
  const s = String(text ?? '');
  if (!s) return [];
  if (/^[a-z]{1,3}$/i.test(s) || /^[WPRLCAXKMDQE]$/.test(s)) return [s.toLowerCase()];
  const tokens = [];
  let i = 0;
  while (i < s.length) {
    if (/\d/.test(s[i])) {
      let j = i + 1;
      while (j < s.length && /\d/.test(s[j])) j += 1;
      tokens.push(s.slice(i, j));
      i = j;
      continue;
    }
    if (/[A-Za-z]/.test(s[i])) {
      const take = Math.min(3, s.length - i);
      tokens.push(s.slice(i, i + take).toLowerCase());
      i += take;
      continue;
    }
    tokens.push(s[i]);
    i += 1;
  }
  return tokens;
}

export function countTokens(tokenizerId, text) {
  if (tokenizerId === 'char-proxy-v1') return tokenizeCharProxy(text).length;
  if (tokenizerId === 'word-proxy-v1') return tokenizeWordProxy(text).length;
  if (tokenizerId === 'bpe-proxy-v1') return tokenizeBpeProxy(text).length;
  throw new Error('Unknown tokenizer ' + tokenizerId);
}

/**
 * Inventory every mnemonic under every offline target tokenizer.
 */
export function inventoryMnemonics(registry) {
  const mnemonics = listAllMnemonics(registry);
  const byTokenizer = {};
  for (const tok of TARGET_TOKENIZERS) {
    const rows = mnemonics.map((m) => {
      const pieces =
        tok.id === 'char-proxy-v1'
          ? tokenizeCharProxy(m.code)
          : tok.id === 'word-proxy-v1'
            ? tokenizeWordProxy(m.code)
            : tokenizeBpeProxy(m.code);
      return {
        code: m.code,
        namespace: m.namespace,
        id: m.id,
        tokens: pieces.length,
        pieces,
        singleToken: pieces.length === 1,
      };
    });
    const multi = rows.filter((r) => !r.singleToken);
    byTokenizer[tok.id] = {
      models: tok.models,
      note: tok.note,
      mnemonicCount: rows.length,
      singleTokenCount: rows.filter((r) => r.singleToken).length,
      multiTokenCount: multi.length,
      multiTokenCodes: multi.map((r) => r.code).sort(),
      rows,
    };
  }

  // ASCII + uniqueness checks across object codes (normative collision surface)
  const objectCodes = mnemonics.filter((m) => m.namespace === 'object').map((m) => m.code);
  const uniqueObjects = new Set(objectCodes);
  const invalidShape = mnemonics.filter((m) => !/^[A-Za-z][A-Za-z0-9]{0,5}$/.test(m.code) && !/^[WPRLCAXKMDQE]$/.test(m.code));

  return {
    format: 'spatiallang-mnemonic-token-inventory',
    formatVersion: '0.1.1',
    offline: true,
    note: 'Offline multi-proxy inventory. Certified claims require live vendor tokenizers.',
    registryId: registry.id + '@' + registry.version,
    totalMnemonics: mnemonics.length,
    namespaces: countBy(mnemonics, (m) => m.namespace),
    objectCodeUnique: uniqueObjects.size === objectCodes.length,
    objectCodeCount: objectCodes.length,
    invalidShapeCodes: invalidShape.map((m) => m.code),
    targetTokenizers: TARGET_TOKENIZERS.map((t) => ({ id: t.id, models: t.models })),
    byTokenizer,
  };
}

/**
 * Assert inventory quality for CI (GATE-01 offline pass).
 */
export function assertMnemonicInventory(inventory) {
  if (!inventory?.totalMnemonics || inventory.totalMnemonics < 100) {
    throw new Error('Mnemonic inventory too small: ' + inventory?.totalMnemonics);
  }
  if (!inventory.objectCodeUnique) throw new Error('Object codes are not unique');
  if (inventory.invalidShapeCodes?.length) {
    throw new Error('Invalid mnemonic shapes: ' + inventory.invalidShapeCodes.join(','));
  }
  for (const tok of TARGET_TOKENIZERS) {
    const block = inventory.byTokenizer[tok.id];
    if (!block) throw new Error('Missing tokenizer block ' + tok.id);
    if (block.mnemonicCount !== inventory.totalMnemonics) {
      throw new Error('Tokenizer ' + tok.id + ' missing mnemonics');
    }
    // Object/material/pose/rule/camera codes should almost always be single-token under word proxy
    if (tok.id === 'word-proxy-v1') {
      const objectMulti = block.rows.filter((r) => r.namespace === 'object' && !r.singleToken);
      if (objectMulti.length) {
        throw new Error('Object codes multi-token under word-proxy: ' + objectMulti.map((r) => r.code).join(','));
      }
    }
  }
  return true;
}

function countBy(items, keyFn) {
  const out = {};
  for (const item of items) {
    const k = keyFn(item);
    out[k] = (out[k] || 0) + 1;
  }
  return out;
}
