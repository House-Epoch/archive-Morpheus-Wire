/**
 * Step 1.2: Deterministic Regex & Heuristic Entity Discovery
 * Extracts speaking roles, locations, and props, assigning initial Specificity Ranks:
 * Rank 1: Full Proper Name ("Bill Hampshire")
 * Rank 2: Title / Surname ("Officer Reed")
 * Rank 3: First Name / Moniker ("Bill", "Evan")
 * Rank 4: Visual Descriptor ("Limping Man", "Yellowed Folder")
 */

export function extractProvisionalEntities(temporalPoints) {
  const entityMap = new Map();

  for (const tp of temporalPoints) {
    const rawText = tp.source_slice.text;

    // 1. Extract ALL-CAPS Character Cues:
    // A) Dialogue line headers: e.g. "EVAN", "OFFICER REED"
    // B) ALL-CAPS character introductions in action lines: e.g. "A LIMPING MAN stands under...", "EVAN (30s)"
    const charPatterns = [
      /^[ \t]*([A-Z][A-Z0-9 '.-]{1,30})(?:\s*\(.*?\))?[ \t]*$/gm,
      /\b((?:(?:A|AN|THE)\s+)?[A-Z]{2,}(?:\s+[A-Z]{2,}){0,3})\b/g
    ];

    for (const pat of charPatterns) {
      let match;
      while ((match = pat.exec(rawText)) !== null) {
        const candidate = match[1].trim();
        // Filter out sluglines, common screenplay keywords, or single letters
        if (/^(INT|EXT|CUT|FADE|DISSOLVE|SCENE|BEAT|CONTINUOUS|NIGHT|DAY|MOMENTS|LAPD|PREV|NEXT|ACTIVE|CONTEXT|PREVIEW)/i.test(candidate)) continue;
        if (candidate.length < 3) continue;

        const slug = candidate.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
        const canonicalId = `L4:CHAR:provisional_${slug}`;

        // Calculate initial Specificity Rank
        let rank = 3; // default: single name
        const words = candidate.split(/\s+/);
        if (words.length >= 2) {
          if (/^(OFFICER|DETECTIVE|AGENT|DR|DOCTOR|SERGEANT|CHIEF|CAPTAIN|MR|MRS|MS)/i.test(candidate)) {
            rank = 2; // Title / Role
          } else if (/^(THE|A|AN)\s+/i.test(candidate) || /MAN|WOMAN|FIGURE|STRANGER|DRIVER/i.test(candidate)) {
            rank = 4; // Visual descriptor
          } else {
            rank = 1; // Full proper name
          }
        } else if (/MAN|WOMAN|FIGURE|STRANGER|DRIVER/i.test(candidate)) {
          rank = 4;
        }

        if (!entityMap.has(canonicalId)) {
          entityMap.set(canonicalId, {
            canonical_id: canonicalId,
            display_name: candidate,
            level: 4,
            category: 'CHAR',
            specificity_rank: rank,
            first_seen_tp: tp.tp_id,
            active_tps: [tp.tp_id],
            akas: [candidate]
          });
        } else {
          const existing = entityMap.get(canonicalId);
          if (!existing.active_tps.includes(tp.tp_id)) {
            existing.active_tps.push(tp.tp_id);
          }
        }
      }
    }

    // 2. Extract Location Entities from Slugline
    const locSlug = tp.scene_slugline.replace(/^(INT\.|EXT\.|INT\.\/EXT\.|I\/E\.)\s*/i, '').split('-')[0].trim();
    if (locSlug) {
      const locId = `L4:LOC:provisional_${locSlug.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')}`;
      if (!entityMap.has(locId)) {
        entityMap.set(locId, {
          canonical_id: locId,
          display_name: locSlug,
          level: 4,
          category: 'LOC',
          specificity_rank: 2,
          first_seen_tp: tp.tp_id,
          active_tps: [tp.tp_id],
          akas: [locSlug]
        });
      } else {
        const existing = entityMap.get(locId);
        if (!existing.active_tps.includes(tp.tp_id)) {
          existing.active_tps.push(tp.tp_id);
        }
      }
    }
  }

  // Populate active_entities array onto each Temporal Point
  for (const tp of temporalPoints) {
    tp.active_entities = Array.from(entityMap.values())
      .filter(e => e.active_tps.includes(tp.tp_id))
      .map(e => e.canonical_id);
  }

  return Array.from(entityMap.values());
}
