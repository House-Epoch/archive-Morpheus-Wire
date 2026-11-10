// SCHEMA DRIFT HELPERS (tests only). The in-memory store accepts any field, so a row field no migration creates passes
// every test and is rejected only by the live database. migrationSchema() reads supabase/migrations/*.sql into
// {table: Set(columns)}; strictStore() wraps a base store and records every written field that is not a column.
import fs from 'node:fs';
import { sanitizeRow } from '../../service/sa/store/supabase.mjs';

const DIR = new URL('../../supabase/migrations/', import.meta.url);
const ID = '(?:"([^"]+)"|([a-z_][a-z0-9_]*))';
const TABLE = `(?:if\\s+(?:not\\s+)?exists\\s+)?(?:only\\s+)?(?:public\\.)?${ID}`;
const CREATE = new RegExp(`create\\s+table\\s+${TABLE}\\s*\\(`, 'gi');
const ALTER = new RegExp(`alter\\s+table\\s+${TABLE}([^;]*)`, 'gi');
const CLAUSE = new RegExp(`(add|drop)\\s+column\\s+(?:if\\s+(?:not\\s+)?exists\\s+)?${ID}|rename\\s+column\\s+${ID}\\s+to\\s+${ID}`, 'gi');
const COLUMN = new RegExp('^' + ID, 'i');
const CONSTRAINT = /^(?:constraint|primary\s+key|unique|check|foreign\s+key|exclude|like)\b/i;
const name = (quoted, bare) => quoted ?? bare.toLowerCase();   // an unquoted identifier is lower case in Postgres

// The comma-separated parts of a bracket that opens just before `from`, split at its top level only.
function parts(sql, from) {
  const out = [];
  let depth = 1, start = from;
  for (let i = from; depth && i < sql.length; i++) {
    if (sql[i] === '(') depth++;
    else if (sql[i] === ')') depth--;
    if (!depth || (sql[i] === ',' && depth === 1)) { out.push(sql.slice(start, i).trim()); start = i + 1; }
  }
  return out;
}

/** {table: Set(columns)} after every migration, applied in file name order. exclude(fileName) leaves a migration out. */
export function migrationSchema({ exclude = () => false } = {}) {
  const schema = {};
  for (const file of fs.readdirSync(DIR).filter(f => f.endsWith('.sql') && !exclude(f)).sort()) {
    // comments and string literals are emptied first, so their commas, brackets and words are never read as SQL
    const sql = fs.readFileSync(new URL(file, DIR), 'utf8').replace(/--[^\n]*|\/\*[\s\S]*?\*\/|'(?:[^']|'')*'/g, m => (m[0] === "'" ? "''" : ' '));
    for (const m of sql.matchAll(CREATE)) {
      const cols = (schema[name(m[1], m[2])] ??= new Set());
      for (const part of parts(sql, m.index + m[0].length)) {
        const c = part.match(COLUMN);
        if (c && !CONSTRAINT.test(part)) cols.add(name(c[1], c[2]));
      }
    }
    for (const m of sql.matchAll(ALTER)) {
      const cols = (schema[name(m[1], m[2])] ??= new Set());
      for (const c of m[3].matchAll(CLAUSE)) {
        if (c[1]?.toLowerCase() === 'add') cols.add(name(c[2], c[3]));
        else if (c[1]) cols.delete(name(c[2], c[3]));
        else { cols.delete(name(c[4], c[5])); cols.add(name(c[6], c[7])); }
      }
    }
  }
  return schema;
}

/**
 * The base store with every write checked against the schema. Nothing is refused: each field (row, patch or filter
 * column) that is not a column of its table is recorded once in `violations` as {table, column, method}.
 * Rows are checked as supabase.mjs sends them (sanitizeRow), so a field it drops is not a violation.
 */
export function strictStore(base, schema) {
  const violations = [];
  const check = (method, table, fields) => {
    for (const column of Object.keys(fields ?? {})) {
      if (schema[table]?.has(column) || violations.some(v => v.table === table && v.column === column && v.method === method)) continue;
      violations.push({ table, column, method });
    }
  };
  return {
    ...base,
    violations,
    insert(table, row) { check('insert', table, sanitizeRow(table, row)); return base.insert(table, row); },
    update(table, key, patch, match) { check('update', table, { ...key, ...patch, ...match }); return base.update(table, key, patch, match); },
    updateWhere(table, where, patch) { check('updateWhere', table, { ...where, ...patch }); return base.updateWhere(table, where, patch); },
    remove(table, where) { check('remove', table, where); return base.remove(table, where); },
    bulkUpsert(table, rows) { for (const row of rows) check('bulkUpsert', table, sanitizeRow(table, row)); return base.bulkUpsert(table, rows); },
    bulkRemove(table, keys) { for (const key of keys) check('bulkRemove', table, key); return base.bulkRemove(table, keys); },
  };
}
