/**
 * Inspect what behavioral hints the linter produces for Inter_Knotted.txt
 */
import 'dotenv/config';
import fs from 'fs';
import { normalizeSourceText } from '../src/context_engine/extraction/script-linter.js';

const text = fs.readFileSync('/home/nikoles16/Downloads/Inter_Knotted.txt', 'utf-8');
const { report } = normalizeSourceText(text);

console.log('=== Proper Nouns ===');
for (const [name, info] of report.vocabulary.properNouns) {
  const count = typeof info === 'object' ? (info.count ?? info.length ?? JSON.stringify(info).length) : info;
  console.log(`  ${name}: ${JSON.stringify(info).slice(0, 120)}`);
}

console.log('\n=== Variant Groups ===');
for (const group of report.vocabulary.variantGroups) {
  console.log(`  ${JSON.stringify(group)}`);
}

console.log('\n=== Behavior Hints ===');
if (report.vocabulary.behaviorHints && report.vocabulary.behaviorHints.size > 0) {
  for (const [name, hints] of report.vocabulary.behaviorHints) {
    console.log(`  ${name}:`);
    console.log(`    dialogue=${hints.dialogueCount} action=${hints.actionSubject} passive=${hints.passiveContext} possessive=${hints.possessiveLinks} header=${hints.headerPresence}`);
    if (hints.possessedObjects && hints.possessedObjects.length > 0) {
      const unique = [...new Set(hints.possessedObjects)];
      console.log(`    props: ${JSON.stringify(unique)}`);
    }
  }
} else {
  console.log('  (empty or undefined)');
}

console.log('\n=== Dialogue Patterns ===');
console.log(report.vocabulary.dialoguePatterns);

process.exit(0);
