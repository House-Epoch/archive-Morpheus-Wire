// Every product-chrome string in the Studio front end (PLAN-022 T-04 / T-17 zero ghost copy): JSX text, and the user-facing
// attributes (title, placeholder, aria-label, alt, label). Prints JSON lines { file, line, kind, text } or, with --check,
// runs each through the copy validator and exits 1 on a violation.
//   node scripts/copy-inventory.mjs [--check] [--md]
import fs from 'node:fs';
import path from 'node:path';
import ts from 'typescript';
import { validateChromeCopy } from '../src/design/foundations/copyValidator.mjs';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..');
const ATTRS = new Set(['title', 'placeholder', 'aria-label', 'alt', 'label', 'summary']);

function files(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap(d => {
    const p = path.join(dir, d.name);
    if (d.isDirectory()) return files(p);
    return /\.tsx$/.test(d.name) && !/\.test\./.test(d.name) ? [p] : [];
  });
}

export function inventory(root = ROOT) {
  const out = [];
  for (const file of files(path.join(root, 'src'))) {
    const text = fs.readFileSync(file, 'utf8');
    const sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
    const rel = path.relative(root, file).replace(/\\/g, '/');
    const add = (node, kind, value) => {
      const t = value.replace(/\s+/g, ' ').trim();
      if (!t || !/[A-Za-z]/.test(t)) return;
      out.push({ file: rel, line: sf.getLineAndCharacterOfPosition(node.getStart()).line + 1, kind, text: t });
    };
    const visit = node => {
      if (ts.isJsxText(node)) add(node, 'text', node.getText());
      else if (ts.isJsxAttribute(node) && ATTRS.has(node.name.getText())) {
        const init = node.initializer;
        if (init && ts.isStringLiteral(init)) add(node, node.name.getText(), init.text);
        else if (init && ts.isJsxExpression(init) && init.expression) {
          const e = init.expression;
          if (ts.isStringLiteral(e) || ts.isNoSubstitutionTemplateLiteral(e)) add(node, node.name.getText(), e.text);
          else if (ts.isConditionalExpression(e)) for (const b of [e.whenTrue, e.whenFalse]) if (ts.isStringLiteral(b)) add(node, node.name.getText(), b.text);
        }
      } else if (ts.isJsxExpression(node) && node.parent && ts.isJsxElement(node.parent) && node.expression) {
        const e = node.expression;
        if (ts.isStringLiteral(e) || ts.isNoSubstitutionTemplateLiteral(e)) add(node, 'text', e.text);
        else if (ts.isConditionalExpression(e)) for (const b of [e.whenTrue, e.whenFalse]) if (ts.isStringLiteral(b)) add(node, 'text', b.text);
      }
      ts.forEachChild(node, visit);
    };
    visit(sf);
  }
  return out;
}

if (import.meta.url === `file://${process.argv[1].replace(/\\/g, '/').replace(/^([A-Za-z]:)/, '/$1')}` || process.argv[1]?.endsWith('copy-inventory.mjs')) {
  const rows = inventory();
  if (process.argv.includes('--check')) {
    const result = validateChromeCopy(rows.map(r => ({ text: r.text, location: `${r.file}:${r.line}` })));
    const violations = result.violations ?? result;
    for (const v of violations) console.log(JSON.stringify(v));
    console.log(`${rows.length} strings, ${violations.length} violations`);
    process.exit(violations.length ? 1 : 0);
  } else if (process.argv.includes('--md')) {
    console.log('| File | Line | Kind | Text |\n|---|---|---|---|');
    for (const r of rows) console.log(`| ${r.file} | ${r.line} | ${r.kind} | ${r.text.replace(/\|/g, '\\|')} |`);
  } else for (const r of rows) console.log(JSON.stringify(r));
}
