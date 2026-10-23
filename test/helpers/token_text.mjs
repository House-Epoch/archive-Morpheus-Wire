// Test text with an exact token count: every word is ONE o200k_base token both with and without a leading space,
// so tokenText(n) is n tokens, n words, and a time point is a slice of it. Deterministic; offset picks a different run.
import { getEncoding } from 'js-tiktoken';

const enc = getEncoding('o200k_base');
const one = t => enc.encode(t, [], []).length === 1;
let vocab = null;
function words() {
  if (vocab) return vocab;
  vocab = [];
  for (let r = 1000; r < 100000 && vocab.length < 4000; r++) {
    let w; try { w = enc.decode([r]); } catch { continue; }
    if (/^ [a-z]{3,9}$/.test(w) && one(w.slice(1)) && one(w)) vocab.push(w.slice(1));
  }
  return vocab;
}
export const tokenText = (n, offset = 0) => { const v = words(); return Array.from({ length: n }, (_, i) => v[(offset + i) % v.length]).join(' '); };
