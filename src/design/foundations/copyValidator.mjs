/**
 * Zero-Ghost-Copy, Prompt-Echo, and Legacy-Wallet Chrome Validator (`T-17` / `T42` / `T46`).
 * Scans UI chrome strings (headings, empty states, subtitles, menus, tooltips, placeholders, alerts)
 * while intentionally preserving user-authored scripts, dialogue, creative notes, and chat content.
 */

export const FORBIDDEN_GHOST_COPY_PATTERNS = Object.freeze([
  {
    code: 'ghost_explanatory_filler',
    pattern: /A project holds one story:\s*its script,\s*graph,\s*video and comic/i,
    reason: 'Explanatory subtitle filler on empty shelf',
  },
  {
    code: 'ghost_explanatory_filler',
    pattern: /Send Morpheus a script in the chat and your graph appears here/i,
    reason: 'Explanatory filler on empty graph',
  },
  {
    code: 'ghost_explanatory_filler',
    pattern: /Building your story\.\s*Watch it grow in the graph/i,
    reason: 'Workflow narration in build card',
  },
  {
    code: 'ghost_explanatory_filler',
    pattern: /Explore your interconnected narrative universe|Interactive Graph Navigator/i,
    reason: 'Marketing/decorative subtitle filler',
  },
  {
    code: 'ghost_explanatory_filler',
    pattern: /Click any card to inspect its detailed relationships/i,
    reason: 'Instructional filler prose',
  },
  {
    code: 'ghost_prompt_example',
    pattern: /For example:\s*trim the first clip to five seconds/i,
    reason: 'Permanent ghost prompt example inside writing field',
  },
  {
    code: 'ghost_explanatory_filler',
    pattern: /Same story and graph;\s*each conversation keeps its own settings/i,
    reason: 'Persistent menu prose',
  },
  {
    code: 'ghost_explanatory_filler',
    pattern: /Your projects are safe\./i,
    reason: 'Unverified reassurance filler in error state',
  },
  {
    code: 'ghost_prompt_echo',
    pattern: /Seamless workflow|Ready for integration|Cohesive reference library|Local-first agent-native|Contract-safe|Deterministic pipeline active/i,
    reason: 'Brief/prompt echo or marketing slogan in chrome',
  },
  {
    code: 'ghost_explanatory_filler',
    pattern: /Enter your own API keys,\s*Higgsfield connector,\s*or CLI subscription profile\.\s*Keys are encrypted write-only/i,
    reason: 'Explanatory paragraph in vault header',
  },
  {
    code: 'ghost_impl_narration',
    pattern: /studio_private\.user_connections|no platform wallet or credit ledger/i,
    reason: 'Database/implementation narration exposed in UI chrome',
  },
  {
    code: 'legacy_wallet_chrome',
    pattern: /\b(Morpheus Wallet|Add credits|Wallet activity|Your balance is low|Card payment is coming soon|Uses credits|No credits used|Paid by Morpheus Wallet)\b/i,
    reason: 'Legacy platform wallet or credit-balance chrome must be retired',
  },
  {
    code: 'ghost_prompt_example',
    pattern: /^\s*(e\.g\.|for example\b)/i,
    reason: 'Planted example prompt (belongs in deliberate help, not in a field or chrome)',
  },
  {
    code: 'ghost_explanatory_filler',
    pattern: /Add a clip from your library to start|Use Add on a clip in the Library|Upload video, audio or images|Ask Morpheus to turn your story into comic pages|Your account is not affected|Synthesize starter cards on Overview|Build Style Collage to generate/i,
    reason: 'Instructional narration under an already labelled action (PLAN-022 design spec section 5)',
  },
  {
    code: 'ghost_prompt_echo',
    pattern: /\b(System prompt|You are an AI assistant|Return valid JSON only)\b/i,
    reason: 'Prompt template leakage into UI chrome',
  },
]);

/**
 * Validate an array of UI chrome text entries (`string | { text: string; location?: string; kind?: string }`).
 * Entries with `kind === 'user_content'` (authored story/dialogue/chat) are never flagged.
 */
export function validateChromeCopy(entries) {
  const violations = [];
  for (let i = 0; i < entries.length; i += 1) {
    const raw = entries[i];
    const entry = typeof raw === 'string' ? { text: raw, location: `entry[${i}]`, kind: 'chrome' } : raw;
    if (!entry || typeof entry.text !== 'string' || entry.kind === 'user_content') continue;
    const text = entry.text.trim();
    if (!text) continue;
    for (const rule of FORBIDDEN_GHOST_COPY_PATTERNS) {
      if (rule.pattern.test(text)) {
        violations.push({
          code: rule.code,
          location: entry.location ?? `entry[${i}]`,
          reason: rule.reason,
          excerpt: text.slice(0, 140),
        });
        break; // one violation per string, from the first rule it breaks
      }
    }
  }
  return {
    valid: violations.length === 0,
    violations,
  };
}

export function assertZeroGhostCopy(entries) {
  const result = validateChromeCopy(entries);
  if (!result.valid) {
    const details = result.violations.map((v) => `[${v.code}] ${v.location}: ${v.reason} (${v.excerpt})`).join('; ');
    throw new Error(`Zero-ghost-copy validation failed: ${details}`);
  }
  return result;
}
