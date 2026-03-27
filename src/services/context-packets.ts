import { and, asc, desc, eq, inArray, isNull } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  beatAttachments,
  beats,
  characterStates,
  entities,
  entitySubEntries,
  narrativeThreads,
  points,
  sceneEntityPresence,
  sceneTags,
} from '../db/schema.js';
import { WORLD_ENTITY_NAME, resolveNarrativeFieldDefinition } from '../lib/narrative-model.js';
import { assembleContextChain } from '../modules/context-chain/index.js';
import { projectSceneParagraphs } from './beat-projection.js';

export interface ContextPacketField {
  fieldName: string;
  category: string;
  value: string;
  origin: string;
  confidence: number | null;
  mergeStrategy: string;
  temporal: boolean;
}

export interface ContextPacketThreadTag {
  threadId: string;
  name: string;
  color: string | null;
  intensity: number | null;
  inherited: boolean;
}

export interface ContextPacketEntity {
  entityId: string;
  name: string;
  entityType: string;
  scope: 'focus' | 'scene';
  summary: string | null;
  fields: ContextPacketField[];
  activeStates: string[];
}

export interface NarrativeContextPacket {
  point: {
    pointId: string;
    pointClass: string;
    pointType: string | null;
    title: string | null;
  };
  ancestors: {
    seriesSummary: string | null;
    seasonSummary: string | null;
    episodeSummary: string | null;
  };
  world: {
    entityId: string | null;
    fields: ContextPacketField[];
  };
  threads: {
    focusThreadId: string | null;
    focusThreadName: string | null;
    active: ContextPacketThreadTag[];
  };
  scene: null | {
    sceneId: string;
    title: string | null;
    location: string | null;
    timeOfDay: string | null;
    explicitTime: string | null;
    entities: Array<{
      entityId: string;
      name: string;
      entityType: string;
      role: string | null;
    }>;
    beatSummaries: string[];
    projectedParagraphs?: string[];
    projectedProse?: string | null;
  };
  beat: null | {
    beatId: string;
    beatType: string;
    shorthandLine: string | null;
    proseSpan: string | null;
    focusEntityIds: string[];
    inheritedThreads: ContextPacketThreadTag[];
  };
  entities: ContextPacketEntity[];
  styleAnchor: string[];
}

export interface AssembleNarrativeContextPacketOptions {
  pointId: string;
  beatId?: string;
  focusThreadId?: string;
}

const FOCUS_FIELD_CATEGORIES = new Set([
  'identity',
  'appearance',
  'personality',
  'behavior',
  'speech',
  'voice',
  'affiliation',
  'goals',
  'abilities',
]);

const SCENE_FIELD_CATEGORIES = new Set([
  'identity',
  'appearance',
  'affiliation',
  'environment',
]);

function humanizeFieldName(fieldName: string): string {
  return fieldName.replace(/_/g, ' ');
}

function truncateValue(value: string, maxLength = 220): string {
  if (value.length <= maxLength) return value;
  return `${value.slice(0, Math.max(0, maxLength - 3)).trim()}...`;
}

function toContextPacketField(row: typeof entitySubEntries.$inferSelect): ContextPacketField {
  const definition = resolveNarrativeFieldDefinition(row.fieldName, {
    categoryHint: row.fieldCategory,
  });

  return {
    fieldName: row.fieldName,
    category: row.fieldCategory,
    value: row.value ?? '',
    origin: row.origin,
    confidence: row.confidence ?? null,
    mergeStrategy: definition?.mergeStrategy ?? 'replace',
    temporal: definition?.temporal ?? false,
  };
}

function formatFieldLines(fields: ContextPacketField[], limit = fields.length): string {
  return fields
    .slice(0, limit)
    .map((field) => `- ${humanizeFieldName(field.fieldName)}: ${truncateValue(field.value)}`)
    .join('\n');
}

function formatThreadLines(tags: ContextPacketThreadTag[]): string {
  return tags
    .map((tag) => `- ${tag.name}${tag.inherited ? ' (inherited)' : ''}${tag.intensity != null ? ` [${tag.intensity.toFixed(2)}]` : ''}`)
    .join('\n');
}

export async function assembleNarrativeContextPacket(
  options: AssembleNarrativeContextPacketOptions,
): Promise<NarrativeContextPacket> {
  const [targetPoint] = await db
    .select({
      id: points.id,
      sourceId: points.sourceId,
      pointClass: points.pointClass,
      pointType: points.pointType,
      title: points.title,
      grainLevel: points.grainLevel,
      locationText: points.locationText,
      timeOfDay: points.timeOfDay,
      explicitTime: points.explicitTime,
    })
    .from(points)
    .where(eq(points.id, options.pointId))
    .limit(1);

  if (!targetPoint) {
    throw new Error(`Point ${options.pointId} not found`);
  }

  const chain = await assembleContextChain(options.pointId, options.beatId);
  const isScenePoint = targetPoint.pointClass === 'grain' && targetPoint.grainLevel === 1;

  const [focusThread, worldEntity, beatRow, sceneTagRows, scenePresenceRows, sceneBeatRows] = await Promise.all([
    options.focusThreadId
      ? db
          .select({
            id: narrativeThreads.id,
            name: narrativeThreads.name,
            color: narrativeThreads.color,
          })
          .from(narrativeThreads)
          .where(eq(narrativeThreads.id, options.focusThreadId))
          .limit(1)
          .then((rows) => rows[0] ?? null)
      : Promise.resolve(null),
    db
      .select({ id: entities.id })
      .from(entities)
      .where(
        and(
          eq(entities.sourceId, targetPoint.sourceId),
          eq(entities.name, WORLD_ENTITY_NAME),
          eq(entities.entityType, 'world'),
        ),
      )
      .limit(1)
      .then((rows) => rows[0] ?? null),
    options.beatId
      ? db.select().from(beats).where(eq(beats.id, options.beatId)).limit(1).then((rows) => rows[0] ?? null)
      : Promise.resolve(null),
    isScenePoint
      ? db
          .select({
            threadId: sceneTags.threadId,
            name: narrativeThreads.name,
            color: narrativeThreads.color,
            intensity: sceneTags.intensity,
          })
          .from(sceneTags)
          .innerJoin(narrativeThreads, eq(sceneTags.threadId, narrativeThreads.id))
          .where(eq(sceneTags.pointId, options.pointId))
          .orderBy(asc(narrativeThreads.name))
      : Promise.resolve([]),
    isScenePoint
      ? db
          .select({
            entityId: sceneEntityPresence.entityId,
            role: sceneEntityPresence.role,
            name: entities.name,
            entityType: entities.entityType,
            summary: entities.description,
          })
          .from(sceneEntityPresence)
          .innerJoin(entities, eq(sceneEntityPresence.entityId, entities.id))
          .where(eq(sceneEntityPresence.pointId, options.pointId))
          .orderBy(asc(entities.name))
      : Promise.resolve([]),
    isScenePoint
      ? db
          .select({
            id: beats.id,
            ordinal: beats.ordinal,
            beatType: beats.beatType,
            shorthandLine: beats.shorthandLine,
            itemText: beats.itemText,
            verbCanonical: beats.verbCanonical,
            objectText: beats.objectText,
          })
          .from(beats)
          .where(eq(beats.pointId, options.pointId))
          .orderBy(asc(beats.ordinal))
      : Promise.resolve([]),
  ]);

  const worldFields = worldEntity
    ? await db
        .select()
        .from(entitySubEntries)
        .where(eq(entitySubEntries.entityId, worldEntity.id))
        .orderBy(asc(entitySubEntries.fieldCategory), asc(entitySubEntries.ordinal))
    : [];

  const sceneBeatIds = sceneBeatRows.map((row) => row.id);
  const sceneBeatAttachmentRows = sceneBeatIds.length > 0
    ? await db
        .select({
          beatId: beatAttachments.beatId,
          attachmentType: beatAttachments.attachmentType,
          content: beatAttachments.content,
          signalType: beatAttachments.signalType,
          signalContent: beatAttachments.signalContent,
        })
        .from(beatAttachments)
        .where(inArray(beatAttachments.beatId, sceneBeatIds))
        .orderBy(asc(beatAttachments.ordinal))
    : [];

  const focusEntityIds = new Set<string>();
  if (beatRow?.itemEntityId) focusEntityIds.add(beatRow.itemEntityId);
  if (beatRow?.objectEntityId) focusEntityIds.add(beatRow.objectEntityId);

  const sceneEntityIds = scenePresenceRows.map((row) => row.entityId);
  const packetSubEntries = sceneEntityIds.length > 0
    ? await db
        .select()
        .from(entitySubEntries)
        .where(inArray(entitySubEntries.entityId, sceneEntityIds))
        .orderBy(asc(entitySubEntries.fieldCategory), asc(entitySubEntries.ordinal))
    : [];

  const activeStateRows = sceneEntityIds.length > 0
    ? await db
        .select()
        .from(characterStates)
        .where(and(
          inArray(characterStates.entityId, sceneEntityIds),
          isNull(characterStates.resolutionBeatId),
        ))
        .orderBy(desc(characterStates.createdAt))
    : [];

  const subEntriesByEntity = new Map<string, typeof packetSubEntries>();
  for (const row of packetSubEntries) {
    const bucket = subEntriesByEntity.get(row.entityId) ?? [];
    bucket.push(row);
    subEntriesByEntity.set(row.entityId, bucket);
  }

  const activeStatesByEntity = new Map<string, string[]>();
  for (const row of activeStateRows) {
    const bucket = activeStatesByEntity.get(row.entityId) ?? [];
    bucket.push(`${row.stateType}: ${row.stateValue}`);
    activeStatesByEntity.set(row.entityId, bucket);
  }

  const attachmentsByBeat = new Map<string, typeof sceneBeatAttachmentRows>();
  for (const row of sceneBeatAttachmentRows) {
    const bucket = attachmentsByBeat.get(row.beatId) ?? [];
    bucket.push(row);
    attachmentsByBeat.set(row.beatId, bucket);
  }

  const projectedSceneParagraphs = projectSceneParagraphs(sceneBeatRows.map((row) => ({
    beatId: row.id,
    ordinal: row.ordinal,
    beatType: row.beatType,
    itemText: row.itemText,
    verbCanonical: row.verbCanonical,
    objectText: row.objectText,
    shorthandLine: row.shorthandLine,
    attachments: attachmentsByBeat.get(row.id) ?? [],
  })));
  const projectedSceneProse = projectedSceneParagraphs.length > 0
    ? projectedSceneParagraphs.join('\n\n')
    : null;

  const activeThreads = sceneTagRows.map((row) => ({
    threadId: row.threadId,
    name: row.name,
    color: row.color ?? null,
    intensity: row.intensity ?? null,
    inherited: false,
  }));

  if (focusThread && !activeThreads.some((tag) => tag.threadId === focusThread.id)) {
    activeThreads.unshift({
      threadId: focusThread.id,
      name: focusThread.name,
      color: focusThread.color ?? null,
      intensity: null,
      inherited: false,
    });
  }

  const packetEntities: ContextPacketEntity[] = scenePresenceRows.map((row) => {
    const scope = focusEntityIds.has(row.entityId) ? 'focus' as const : 'scene' as const;
    const allowedCategories = scope === 'focus' ? FOCUS_FIELD_CATEGORIES : SCENE_FIELD_CATEGORIES;
    const fields = (subEntriesByEntity.get(row.entityId) ?? [])
      .filter((entry) => allowedCategories.has(entry.fieldCategory))
      .map(toContextPacketField)
      .filter((entry) => !entry.temporal);

    return {
      entityId: row.entityId,
      name: row.name,
      entityType: row.entityType,
      scope,
      summary: row.summary ?? null,
      fields: scope === 'focus' ? fields.slice(0, 8) : fields.slice(0, 4),
      activeStates: activeStatesByEntity.get(row.entityId) ?? [],
    };
  });

  return {
    point: {
      pointId: targetPoint.id,
      pointClass: targetPoint.pointClass,
      pointType: targetPoint.pointType ?? null,
      title: targetPoint.title ?? null,
    },
    ancestors: {
      seriesSummary: chain.series_summary,
      seasonSummary: chain.season_summary,
      episodeSummary: chain.episode_outline,
    },
    world: {
      entityId: worldEntity?.id ?? null,
      fields: worldFields.map(toContextPacketField),
    },
    threads: {
      focusThreadId: focusThread?.id ?? null,
      focusThreadName: focusThread?.name ?? null,
      active: activeThreads,
    },
    scene: isScenePoint ? {
      sceneId: targetPoint.id,
      title: targetPoint.title ?? null,
      location: targetPoint.locationText ?? null,
      timeOfDay: targetPoint.timeOfDay ?? null,
      explicitTime: targetPoint.explicitTime ?? null,
      entities: scenePresenceRows.map((row) => ({
        entityId: row.entityId,
        name: row.name,
        entityType: row.entityType,
        role: row.role ?? null,
      })),
      beatSummaries: sceneBeatRows
        .map((row) => row.shorthandLine || `${row.itemText} ${row.verbCanonical}`.trim())
        .filter(Boolean),
      projectedParagraphs: projectedSceneParagraphs,
      projectedProse: projectedSceneProse,
    } : null,
    beat: beatRow ? {
      beatId: beatRow.id,
      beatType: beatRow.beatType,
      shorthandLine: beatRow.shorthandLine,
      proseSpan: beatRow.proseSpan,
      focusEntityIds: [...focusEntityIds],
      inheritedThreads: activeThreads.map((tag) => ({ ...tag, inherited: true })),
    } : null,
    entities: packetEntities,
    styleAnchor: chain.style_anchor,
  };
}

export function renderNarrativeContextPacketSections(packet: NarrativeContextPacket): string[] {
  const sections: string[] = [];

  if (packet.ancestors.seriesSummary) {
    sections.push(`SERIES CONTEXT:\n${packet.ancestors.seriesSummary}`);
  }
  if (packet.ancestors.seasonSummary) {
    sections.push(`SEASON CONTEXT:\n${packet.ancestors.seasonSummary}`);
  }
  if (packet.ancestors.episodeSummary) {
    sections.push(`EPISODE CONTEXT:\n${packet.ancestors.episodeSummary}`);
  }
  if (packet.world.fields.length > 0) {
    sections.push(`WORLD CANON:\n${formatFieldLines(packet.world.fields, 12)}`);
  }
  if (packet.threads.active.length > 0) {
    sections.push(`ACTIVE THREADS:\n${formatThreadLines(packet.threads.active)}`);
  } else if (packet.threads.focusThreadName) {
    sections.push(`ACTIVE THREADS:\n- ${packet.threads.focusThreadName}`);
  }
  if (packet.scene) {
    const sceneLines = [
      `- title: ${packet.scene.title || 'Untitled scene'}`,
      packet.scene.location ? `- location: ${packet.scene.location}` : null,
      packet.scene.timeOfDay ? `- time of day: ${packet.scene.timeOfDay}` : null,
      packet.scene.explicitTime ? `- explicit time: ${packet.scene.explicitTime}` : null,
      packet.scene.entities.length > 0
        ? `- present entities: ${packet.scene.entities.map((entity) => entity.name).join(', ')}`
        : null,
    ].filter((line): line is string => Boolean(line));

    sections.push(`SCENE CONTEXT:\n${sceneLines.join('\n')}`);

    if (packet.scene.projectedParagraphs && packet.scene.projectedParagraphs.length > 0) {
      sections.push(`SCENE BEAT PROJECTION:\n${packet.scene.projectedParagraphs.join('\n\n')}`);
    }
  }
  if (packet.beat) {
    const beatLines = [
      `- type: ${packet.beat.beatType}`,
      packet.beat.shorthandLine ? `- shorthand: ${packet.beat.shorthandLine}` : null,
      packet.beat.proseSpan ? `- prose anchor: ${truncateValue(packet.beat.proseSpan, 180)}` : null,
      packet.beat.inheritedThreads.length > 0
        ? `- inherited threads: ${packet.beat.inheritedThreads.map((tag) => tag.name).join(', ')}`
        : null,
    ].filter((line): line is string => Boolean(line));

    sections.push(`BEAT CONTEXT:\n${beatLines.join('\n')}`);
  }

  const focusEntities = packet.entities.filter((entity) => entity.scope === 'focus');
  if (focusEntities.length > 0) {
    const block = focusEntities.map((entity) => {
      const lines = [
        `- ${entity.name} (${entity.entityType})`,
        entity.summary ? `  summary: ${truncateValue(entity.summary, 180)}` : null,
        entity.fields.length > 0 ? `  fields: ${entity.fields.map((field) => `${humanizeFieldName(field.fieldName)}=${truncateValue(field.value, 80)}`).join('; ')}` : null,
        entity.activeStates.length > 0 ? `  active states: ${entity.activeStates.join('; ')}` : null,
      ].filter((line): line is string => Boolean(line));

      return lines.join('\n');
    }).join('\n');

    sections.push(`FOCUS ENTITIES:\n${block}`);
  }

  if (packet.styleAnchor.length > 0) {
    sections.push(`WRITING STYLE REFERENCE (match this tone):\n${packet.styleAnchor.join('\n')}`);
  }

  return sections;
}
