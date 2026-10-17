/**
 * Step 2.2: L2 World Principle Invariant Gate
 * Evaluates candidate mutations or proposed beats against immutable L2 principles.
 * Principles are treated as hard unit-test suites.
 */

export class InvariantGate {
  constructor(principles = []) {
    this.principles = principles;
  }

  /**
   * Deterministically verify whether a set of proposed mutations violates known principles.
   * In full production, this can also query Boundless LAYA (noul).
   */
  evaluate(mutations = [], context = {}) {
    const violations = [];

    for (const mutation of mutations) {
      // Check: Supernatural / Magic violation in realistic canon
      const textToCheck = JSON.stringify(mutation.payload || {}).toLowerCase();
      
      for (const principle of this.principles) {
        const pLower = principle.toLowerCase();
        
        if (pLower.includes('no supernatural') || pLower.includes('physical human paper trail')) {
          if (/\b(magic|sorcery|teleport|ghost|demon|psychic|vampire|spell)\b/.test(textToCheck)) {
            violations.push({
              principle,
              mutation_node_id: mutation.node_id,
              reason: 'Proposed mutation introduces supernatural elements violating physical world invariant.'
            });
          }
        }

        if (pLower.includes('observable before') || pLower.includes('clue must be observable')) {
          if (mutation.category === 'PROP' && mutation.is_planted_clue && !mutation.observable_time_ref) {
            violations.push({
              principle,
              mutation_node_id: mutation.node_id,
              reason: 'Planted clue has no observable anchor before being referenced.'
            });
          }
        }
      }
    }

    return {
      passed: violations.length === 0,
      violations
    };
  }
}
