/**
 * Beat entity selection — match gated entities in beat prose and pick
 * item/object/participants for the beats table + presence rows.
 *
 * Pure TypeScript, no LLM.
 */

import type { BeatType } from '../types/v2/beats.js';

export interface BeatSelectableEntity {
  id: string;
  name: string;
  entityType: string;
}

export interface BeatEntityMention {
  entityId: string;
  name: string;
  entityType: string;
  /** Start index in prose (case-insensitive match). */
  index: number;
  length: number;
}

export interface BeatParticipant {
  entityId: string;
  name: string;
  entityType: string;
  role?: string;
}

export interface BeatEntitySelection {
  item: { entityId: string; name: string; entityType?: string } | null;
  object: { entityId: string; name: string; entityType?: string } | null;
  participants: BeatParticipant[];
}

/**
 * Find all mentions of candidate entities in prose.
 * Longer names win when overlapping; sorted by first occurrence.
 */
export function matchBeatEntityMentions(
  prose: string,
  candidates: BeatSelectableEntity[],
): BeatEntityMention[] {
  if (!prose.trim() || candidates.length === 0) return [];

  const hay = prose;
  const lowerHay = hay.toLowerCase();
  const ordered = [...candidates].sort((a, b) => b.name.length - a.name.length);
  const mentions: BeatEntityMention[] = [];
  const claimed = new Array(hay.length).fill(false);

  for (const candidate of ordered) {
    const name = candidate.name?.trim();
    if (!name || name.length < 2) continue;
    const needle = name.toLowerCase();
    let from = 0;
    while (from < lowerHay.length) {
      const idx = lowerHay.indexOf(needle, from);
      if (idx === -1) break;

      // Word-ish boundaries
      const before = idx === 0 || !/[a-z0-9]/i.test(hay[idx - 1]);
      const after =
        idx + needle.length >= hay.length || !/[a-z0-9]/i.test(hay[idx + needle.length]);
      if (before && after) {
        let overlaps = false;
        for (let i = idx; i < idx + needle.length; i++) {
          if (claimed[i]) {
            overlaps = true;
            break;
          }
        }
        if (!overlaps) {
          for (let i = idx; i < idx + needle.length; i++) claimed[i] = true;
          mentions.push({
            entityId: candidate.id,
            name: candidate.name,
            entityType: candidate.entityType,
            index: idx,
            length: needle.length,
          });
        }
      }
      from = idx + needle.length;
    }
  }

  return mentions.sort((a, b) => a.index - b.index || b.length - a.length);
}

/**
 * Pick item/object roles from mentions + beat type heuristics.
 * Setting beats prefer scene location as object when present.
 */
export function selectBeatEntitiesFromMentions(input: {
  prose: string;
  mentions: BeatEntityMention[];
  beatType: BeatType;
  sceneLocationId: string | null;
  sceneLocationName: string | null;
}): BeatEntitySelection {
  const { mentions, beatType, sceneLocationId, sceneLocationName } = input;
  const uniqueById = new Map<string, BeatEntityMention>();
  for (const m of mentions) {
    if (!uniqueById.has(m.entityId)) uniqueById.set(m.entityId, m);
  }
  const ordered = [...uniqueById.values()].sort((a, b) => a.index - b.index);

  const characters = ordered.filter((m) => m.entityType === 'character');
  const locations = ordered.filter((m) => m.entityType === 'location');
  const others = ordered.filter(
    (m) => m.entityType !== 'character' && m.entityType !== 'location',
  );

  let item: BeatEntitySelection['item'] = null;
  let object: BeatEntitySelection['object'] = null;

  if (beatType === 'setting') {
    // Location-forward: location as item or object, characters as participants
    if (locations[0]) {
      item = {
        entityId: locations[0].entityId,
        name: locations[0].name,
        entityType: locations[0].entityType,
      };
    } else if (sceneLocationId && sceneLocationName) {
      item = {
        entityId: sceneLocationId,
        name: sceneLocationName,
        entityType: 'location',
      };
    }
    if (characters[0]) {
      object = {
        entityId: characters[0].entityId,
        name: characters[0].name,
        entityType: characters[0].entityType,
      };
    }
  } else if (beatType === 'dialogue' || beatType === 'action' || beatType === 'relation') {
    // First character is agent (item); second char/prop/loc is object
    if (characters[0]) {
      item = {
        entityId: characters[0].entityId,
        name: characters[0].name,
        entityType: characters[0].entityType,
      };
    } else if (ordered[0]) {
      item = {
        entityId: ordered[0].entityId,
        name: ordered[0].name,
        entityType: ordered[0].entityType,
      };
    }
    const objectPool = [
      ...characters.slice(1),
      ...others,
      ...locations,
    ];
    if (objectPool[0] && objectPool[0].entityId !== item?.entityId) {
      object = {
        entityId: objectPool[0].entityId,
        name: objectPool[0].name,
        entityType: objectPool[0].entityType,
      };
    }
  } else {
    // state / default
    if (characters[0] || ordered[0]) {
      const m = characters[0] ?? ordered[0];
      item = { entityId: m.entityId, name: m.name, entityType: m.entityType };
    }
  }

  // Setting: attach scene location as participant if not already mentioned
  const participants: BeatParticipant[] = [];
  const seen = new Set<string>();

  const push = (
    entityId: string,
    name: string,
    entityType: string,
    role?: string,
  ) => {
    if (seen.has(entityId)) return;
    seen.add(entityId);
    participants.push({ entityId, name, entityType, role });
  };

  if (item) {
    push(item.entityId, item.name, item.entityType ?? 'character', 'item');
  }
  if (object) {
    push(object.entityId, object.name, object.entityType ?? 'character', 'object');
  }
  for (const m of ordered) {
    push(
      m.entityId,
      m.name,
      m.entityType,
      m.entityType === 'character' ? 'supporting' : 'mentioned',
    );
  }
  if (
    sceneLocationId &&
    sceneLocationName &&
    beatType === 'setting' &&
    !seen.has(sceneLocationId)
  ) {
    push(sceneLocationId, sceneLocationName, 'location', 'mentioned');
  }

  return { item, object, participants };
}
