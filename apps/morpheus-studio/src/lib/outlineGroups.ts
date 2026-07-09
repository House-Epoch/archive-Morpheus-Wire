/**
 * Shared Scene → Beat grouping for Outline + Script tabs.
 * Prefers narrative fields (what_happens, intent) over camera/frame leaves.
 */

import type {
  OutlineTreeBeat,
  OutlineTreeScene,
  SkeletonPlan,
} from '../types';

export interface OutlineBeatCard {
  key: string;
  beatNumber: number;
  title: string;
  intent: string;
  entryState: string;
  exitState: string;
  action: string;
  location: string;
  cast: string[];
  props: string[];
  cameraCount: number;
  item: Record<string, unknown>;
}

export interface OutlineSceneGroup {
  key: string;
  sceneNumber: number;
  label: string;
  intent: string;
  entryState: string;
  exitState: string;
  location: string;
  timeOfDay: string;
  cast: string[];
  beats: OutlineBeatCard[];
}

export function textValue(value: unknown): string {
  if (value === null || value === undefined) return '';
  if (Array.isArray(value)) return value.map(textValue).filter(Boolean).join(', ');
  if (typeof value === 'object') return '';
  return String(value).trim();
}

export function listValue(value: unknown): string[] {
  if (!Array.isArray(value)) {
    const text = textValue(value);
    return text ? [text] : [];
  }
  return value.map(textValue).filter(Boolean);
}

/** cast_lyra / loc_starlight_weaver → readable labels */
export function prettyEntityLabel(raw: string): string {
  const s = (raw || '').trim();
  if (!s) return '';
  const stripped = s
    .replace(/^(cast|loc|prop|beat|scene)_/i, '')
    .replace(/_/g, ' ')
    .trim();
  if (!stripped) return s;
  return stripped.replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function prettyEntityList(values: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const v of values) {
    const label = prettyEntityLabel(v);
    const key = label.toLowerCase();
    if (!label || seen.has(key)) continue;
    seen.add(key);
    out.push(label);
  }
  return out;
}

function isThinBeatText(text: string, title = ''): boolean {
  const t = (text || '').replace(/\s+/g, ' ').trim();
  if (!t) return true;
  const titleS = (title || '').replace(/\s+/g, ' ').trim();
  if (titleS && (t === titleS || (t.toLowerCase().startsWith(titleS.toLowerCase()) && t.length < titleS.length + 24))) {
    return true;
  }
  if (/^chapter\s+\d+/i.test(t) && t.length < 80) return true;
  return t.length < 36;
}

/** Prefer real story prose for Script/Outline cards (beats, not camera leaves). */
export function beatActionText(item: Record<string, unknown>): string {
  const title = textValue(item.title) || textValue(item.heading);
  const candidates = [
    textValue(item.whatHappens),
    textValue(item.actionSummary),
    textValue(item.line),
    textValue(item.proseSpan),
    textValue(item.prose_span),
    textValue(item.beatIntent),
    textValue(item.narrativeBeat),
    textValue(item.description),
    title,
  ]
    .map((s) => s.replace(/\s+/g, ' ').trim())
    .filter(Boolean);

  for (const candidate of candidates) {
    if (!isThinBeatText(candidate, title)) {
      return candidate.length > 600 ? `${candidate.slice(0, 599).trimEnd()}…` : candidate;
    }
  }
  return candidates[0] || 'Beat description pending.';
}

function sceneHeadingLabel(parts: {
  number: number;
  title?: string;
  timeOfDay?: string;
  location?: string;
}): string {
  const base = parts.number > 0 ? `Scene ${parts.number}` : 'Scene';
  const title = parts.title && !/^scene[_\s]?\d+$/i.test(parts.title) ? parts.title : '';
  const location = parts.location ? prettyEntityLabel(parts.location) : '';
  return [base, title, parts.timeOfDay, location].filter(Boolean).join(' · ');
}

function chapterBucket(title: string, description: string): string {
  const blob = `${title}\n${description}`;
  const m = blob.match(/chapter\s+(\d+|[IVXLC]+)(?:\s*[:.—-]\s*([^\n]{0,60}))?/i);
  if (!m) return '';
  const rest = (m[2] || '').trim();
  return rest ? `Chapter ${m[1]}: ${rest}` : `Chapter ${m[1]}`;
}

function groupsFromOutlineTree(scenes: OutlineTreeScene[]): OutlineSceneGroup[] {
  return scenes.map((scene, sceneIndex) => {
    const sceneNumber = scene.number ?? sceneIndex + 1;
    const location = textValue(scene.locationId);
    const timeOfDay = textValue(scene.timeOfDay);
    const sceneTitle = textValue(scene.title);
    const beats = (scene.beats || [])
      // Script cards are narrative beats — skip empty virtual placeholders when real beats exist
      .filter((beat: OutlineTreeBeat, _i, all) => {
        if (!beat.virtual) return true;
        return all.every((b) => b.virtual);
      })
      .map((beat: OutlineTreeBeat, beatIndex) => {
        const beatNumber = beat.number ?? beatIndex + 1;
        const item: Record<string, unknown> = {
          ...beat,
          sceneId: scene.sceneId || scene.id,
          sceneNumber,
          sceneTitle,
          beatId: beat.beatId || beat.id,
          whatHappens: beat.whatHappens,
          proseSpan: beat.proseSpan,
          dialogueGist: beat.dialogueGist,
          cast: beat.castPresent,
          props: beat.propsPresent,
          title: beat.title,
        };
        return {
          key: beat.id || beat.beatId || `${scene.id}-beat-${beatNumber}`,
          beatNumber,
          title: textValue(beat.title) || `Beat ${beatNumber}`,
          intent: textValue(beat.beatIntent),
          entryState: textValue(beat.entryState),
          exitState: textValue(beat.exitState),
          action: beatActionText(item),
          location: prettyEntityLabel(textValue(beat.locationId) || location),
          cast: prettyEntityList(listValue(beat.castPresent)),
          props: prettyEntityList(listValue(beat.propsPresent)),
          cameraCount: beat.cameraCount ?? beat.cameras?.length ?? 0,
          item,
        };
      });

    if (beats.length === 0) {
      const item: Record<string, unknown> = {
        sceneId: scene.sceneId || scene.id,
        sceneNumber,
        sceneTitle,
        beatId: scene.sceneId || scene.id,
        whatHappens: scene.whatHappens,
        beatIntent: scene.sceneIntent,
        entryState: scene.entryState,
        exitState: scene.exitState,
        cast: scene.castPresent,
        props: scene.propsPresent,
        locationId: scene.locationId,
        title: sceneTitle,
      };
      beats.push({
        key: `${scene.id}-primary`,
        beatNumber: 1,
        title: sceneTitle || 'Primary beat',
        intent: textValue(scene.sceneIntent),
        entryState: textValue(scene.entryState),
        exitState: textValue(scene.exitState),
        action: beatActionText(item),
        location: prettyEntityLabel(location),
        cast: prettyEntityList(listValue(scene.castPresent)),
        props: prettyEntityList(listValue(scene.propsPresent)),
        cameraCount: scene.cameraCount ?? 0,
        item,
      });
    }

    return {
      key: scene.id || scene.sceneId || `scene-${sceneNumber}`,
      sceneNumber,
      label: sceneHeadingLabel({
        number: sceneNumber,
        title: sceneTitle,
        timeOfDay,
        location,
      }),
      intent: textValue(scene.sceneIntent) || textValue(scene.whatHappens),
      entryState: textValue(scene.entryState),
      exitState: textValue(scene.exitState),
      location: prettyEntityLabel(location),
      timeOfDay,
      cast: prettyEntityList(listValue(scene.castPresent)),
      beats,
    };
  });
}

/**
 * Flat skeletonPlan.scenes are often one entry per beat (graph era).
 * Group by chapter heading when present; otherwise one continuous outline.
 */
function groupsFromSkeletonScenes(plan: SkeletonPlan): OutlineSceneGroup[] {
  const scenes = plan.scenes || [];
  if (!scenes.length) return [];

  const allBeatLike = scenes.every((scene) => {
    const id = String(scene.id || '');
    return /^beat_/i.test(id) || /beat/i.test(id) || !/^scene_/i.test(id);
  });

  type Row = {
    scene: (typeof scenes)[number];
    raw: Record<string, unknown>;
    index: number;
    bucket: string;
  };

  const rows: Row[] = scenes.map((scene, index) => {
    const raw = scene as unknown as Record<string, unknown>;
    const title = textValue(raw.title || raw.heading);
    const description = textValue(raw.description || raw.whatHappens || raw.line);
    const bucket = chapterBucket(title, description) || (allBeatLike ? 'Story' : '');
    return { scene, raw, index, bucket };
  });

  if (allBeatLike || rows.some((r) => r.bucket && r.bucket !== 'Story')) {
    const buckets: { key: string; label: string; rows: Row[] }[] = [];
    for (const row of rows) {
      const label = row.bucket || 'Story';
      const last = buckets[buckets.length - 1];
      if (last && last.label === label) {
        last.rows.push(row);
      } else {
        buckets.push({ key: `ch-${buckets.length + 1}`, label, rows: [row] });
      }
    }

    return buckets.map((bucket, bIndex) => {
      const first = bucket.rows[0]?.raw || {};
      const location = textValue(first.location || first.locationId);
      const timeOfDay = textValue(first.timeOfDay);
      const beats: OutlineBeatCard[] = bucket.rows.map((row, beatIndex) => {
        const raw = row.raw;
        const sceneId = textValue(raw.id || raw.sceneId) || `beat-${row.index + 1}`;
        const item: Record<string, unknown> = {
          ...raw,
          sceneId,
          beatId: textValue(raw.beatId) || sceneId,
          whatHappens: raw.whatHappens || raw.description,
          cast: raw.characters || raw.cast || raw.castPresent,
          props: raw.propsPresent || raw.props,
        };
        return {
          key: sceneId,
          beatNumber: beatIndex + 1,
          title: textValue(raw.title || raw.heading) || `Beat ${beatIndex + 1}`,
          intent: textValue(raw.beatIntent || raw.sceneIntent),
          entryState: textValue(raw.entryState || raw.entryConditions),
          exitState: textValue(raw.exitState || raw.exitConditions),
          action: beatActionText(item),
          location: prettyEntityLabel(textValue(raw.location || raw.locationId) || location),
          cast: prettyEntityList(listValue(raw.characters || raw.cast || raw.castPresent)),
          props: prettyEntityList(listValue(raw.propsPresent || raw.props)),
          cameraCount: Number(
            raw.estimatedFrames || (Array.isArray(raw.frames) ? raw.frames.length : 0) || 0,
          ),
          item,
        };
      });

      return {
        key: bucket.key,
        sceneNumber: bIndex + 1,
        label: sceneHeadingLabel({
          number: bIndex + 1,
          title: bucket.label === 'Story' ? '' : bucket.label,
          timeOfDay,
          location,
        }),
        intent: '',
        entryState: '',
        exitState: '',
        location: prettyEntityLabel(location),
        timeOfDay,
        cast: prettyEntityList(beats.flatMap((b) => b.cast)),
        beats,
      };
    });
  }

  // True multi-scene packs: one group per scene, single primary beat.
  return scenes.map((scene, index) => {
    const raw = scene as unknown as Record<string, unknown>;
    const sceneNumber = Number(raw.number || raw.sceneNumber || index + 1) || index + 1;
    const sceneId = textValue(raw.id || raw.sceneId) || `scene-${sceneNumber}`;
    const location = textValue(raw.location || raw.locationId);
    const timeOfDay = textValue(raw.timeOfDay);
    const title = textValue(raw.title || raw.heading);
    const item: Record<string, unknown> = {
      ...raw,
      sceneId,
      sceneNumber,
      beatId: textValue(raw.beatId) || sceneId,
      whatHappens: raw.whatHappens || raw.description,
      cast: raw.characters || raw.cast,
      props: raw.propsPresent || raw.props,
    };
    return {
      key: sceneId,
      sceneNumber,
      label: sceneHeadingLabel({ number: sceneNumber, title, timeOfDay, location }),
      intent: textValue(raw.beatIntent || raw.sceneIntent),
      entryState: textValue(raw.entryState || raw.entryConditions),
      exitState: textValue(raw.exitState || raw.exitConditions),
      location: prettyEntityLabel(location),
      timeOfDay,
      cast: prettyEntityList(listValue(raw.characters || raw.cast)),
      beats: [
        {
          key: textValue(raw.beatId) || sceneId,
          beatNumber: 1,
          title: title || 'Beat 1',
          intent: textValue(raw.beatIntent || raw.sceneIntent),
          entryState: textValue(raw.entryState || raw.entryConditions),
          exitState: textValue(raw.exitState || raw.exitConditions),
          action: beatActionText(item),
          location: prettyEntityLabel(location),
          cast: prettyEntityList(listValue(raw.characters || raw.cast)),
          props: prettyEntityList(listValue(raw.propsPresent || raw.props)),
          cameraCount: Number(
            raw.estimatedFrames || (Array.isArray(raw.frames) ? raw.frames.length : 0) || 0,
          ),
          item,
        },
      ],
    };
  });
}

function groupsFromOutlineSectionItems(items: Record<string, unknown>[]): OutlineSceneGroup[] {
  const groups: OutlineSceneGroup[] = [];
  for (const item of items) {
    // Frame leaves are not Script cards — fold into beat cameraCount only.
    const isFrameLeaf =
      item.focusType === 'outline_frame' ||
      item.localFrame != null ||
      (Boolean(textValue(item.frameId)) && !textValue(item.whatHappens) && !textValue(item.beatId));

    const sceneId =
      textValue(item.sceneId) ||
      textValue(item.parentSceneId) ||
      `scene-${textValue(item.sceneNumber) || groups.length + 1}`;
    let group = groups.find((entry) => entry.key === sceneId);
    const sceneNumber = Number(item.sceneNumber) || groups.length + 1;
    if (!group) {
      group = {
        key: sceneId,
        sceneNumber,
        label: sceneHeadingLabel({
          number: sceneNumber,
          title: textValue(item.sceneTitle) || (!isFrameLeaf ? textValue(item.title) : ''),
          timeOfDay: textValue(item.beatTimeOfDay),
          location: textValue(item.beatPrimaryLocation) || textValue(item.locationId),
        }),
        intent: textValue(item.sceneIntent) || textValue(item.beatIntent),
        entryState: textValue(item.entryState),
        exitState: textValue(item.exitState),
        location: prettyEntityLabel(
          textValue(item.beatPrimaryLocation) || textValue(item.locationId),
        ),
        timeOfDay: textValue(item.beatTimeOfDay),
        cast: prettyEntityList(listValue(item.beatCastPresent || item.cast)),
        beats: [],
      };
      groups.push(group);
    }

    const beatId =
      textValue(item.beatId) ||
      (!isFrameLeaf ? textValue(item.id) : '') ||
      sceneId;

    let beat = group.beats.find((b) => b.key === beatId || textValue(b.item.beatId) === beatId);
    if (!beat && !isFrameLeaf) {
      beat = {
        key: beatId,
        beatNumber: group.beats.length + 1,
        title: textValue(item.title) || textValue(item.name) || `Beat ${group.beats.length + 1}`,
        intent: textValue(item.beatIntent),
        entryState: textValue(item.entryState),
        exitState: textValue(item.exitState),
        action: beatActionText(item),
        location: prettyEntityLabel(textValue(item.locationId) || group.location),
        cast: prettyEntityList(listValue(item.cast || item.beatCastPresent)),
        props: prettyEntityList(listValue(item.props || item.beatPropsPresent)),
        cameraCount: Number(item.cameraCount) || 0,
        item: { ...item, beatId, sceneId },
      };
      group.beats.push(beat);
    } else if (beat && isFrameLeaf) {
      beat.cameraCount += 1;
      if (beat.action === 'Beat description pending.' || beat.action.length < 12) {
        const next = beatActionText(item);
        if (next && next !== 'Beat description pending.') beat.action = next;
      }
      for (const name of prettyEntityList(listValue(item.cast))) {
        if (!beat.cast.includes(name)) beat.cast.push(name);
      }
    }
  }
  return groups;
}

export function buildOutlineGroups(skeletonPlan?: SkeletonPlan | null): OutlineSceneGroup[] {
  const treeScenes = skeletonPlan?.outlineTree?.scenes;
  // Always prefer ontology tree when present: Script is Scene → Beats, not frames.
  if (Array.isArray(treeScenes) && treeScenes.length > 0) {
    return groupsFromOutlineTree(treeScenes);
  }

  // Prefer beat section items (focusType outline_beat) over flat frame-ish scenes.
  const sectionItems =
    skeletonPlan?.outlineSections
      ?.find((section) => section.kind === 'beats' || section.kind === 'scenes')
      ?.items?.filter(
        (item): item is Record<string, unknown> =>
          Boolean(item && typeof item === 'object') &&
          String((item as Record<string, unknown>).focusType || '') !== 'outline_frame',
      ) ?? [];
  const fromSections = groupsFromOutlineSectionItems(sectionItems);
  if (fromSections.some((g) => g.beats.length > 0)) {
    return fromSections;
  }

  const fromScenes = skeletonPlan ? groupsFromSkeletonScenes(skeletonPlan) : [];
  return fromScenes;
}
