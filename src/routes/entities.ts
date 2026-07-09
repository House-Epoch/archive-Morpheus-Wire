import type { FastifyInstance } from 'fastify';
import { eq, and, inArray } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import {
  entities,
  entityFields,
  entityAliases,
  entityEvidence,
  entityGlyphs,
  entityRelationships,
  entityImages,
  pointEntityPresence,
  narrativeThreads,
  threadPoints,
  points,
  sources,
  projects,
  worldContext,
  entityFactions,
} from '../db/schema.js';
import { entitySubEntries, beats } from '../db/schema-v2.js';
import { authenticate } from '../middleware/auth.js';
import { EntityEnricher } from '../context_engine/index.js';
import type { WorldContext as WCType } from '../context_engine/index.js';

const createEntitySchema = z.object({
  name: z.string().min(1).max(255),
  entityType: z.enum(['character', 'location', 'faction', 'prop', 'world']),
  mentionCount: z.number().int().optional(),
  confidence: z.number().optional(),
  isNoise: z.boolean().optional(),
});

const updateEntitySchema = z.object({
  name: z.string().min(1).max(255).optional(),
  entityType: z.enum(['character', 'location', 'faction', 'prop', 'world']).optional(),
  mentionCount: z.number().int().optional(),
  confidence: z.number().optional(),
  isNoise: z.boolean().optional(),
});

async function verifySourceAccess(sourceId: string, userId: string): Promise<boolean> {
  const result = await db
    .select({ id: sources.id })
    .from(sources)
    .innerJoin(projects, eq(sources.projectId, projects.id))
    .where(and(eq(sources.id, sourceId), eq(projects.userId, userId)))
    .limit(1);
  return result.length > 0;
}

export async function entityRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // GET /sources/:id/entities
  app.get<{ Params: { id: string } }>('/sources/:id/entities', async (request, reply) => {
    const sourceId = request.params.id;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id!))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const sourceEntities = await db
      .select()
      .from(entities)
      .where(and(eq(entities.sourceId, sourceId), eq(entities.isNoise, false)))
      .orderBy(entities.name);

    // Batch-load all entity images in a single query, then map to entities
    const entityIds = sourceEntities.map((e) => e.id);
    const allImages = entityIds.length > 0
      ? await db.select().from(entityImages).where(inArray(entityImages.entityId, entityIds))
      : [];
    const imagesByEntity = new Map<string, typeof allImages>();
    for (const img of allImages) {
      if (!imagesByEntity.has(img.entityId)) imagesByEntity.set(img.entityId, []);
      imagesByEntity.get(img.entityId)!.push(img);
    }
    const entitiesWithImages = sourceEntities.map((entity) => ({
      ...entity,
      images: imagesByEntity.get(entity.id) ?? [],
    }));

    return reply.send({ success: true, data: entitiesWithImages });
  });

  // GET /entities/:id — full entity with fields, aliases, evidence, glyphs, relationships
  app.get<{ Params: { id: string } }>('/entities/:id', async (request, reply) => {
    const { id } = request.params;

    const [entity] = await db
      .select()
      .from(entities)
      .where(eq(entities.id, id))
      .limit(1);

    if (!entity) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    if (!entity.sourceId || !(await verifySourceAccess(entity.sourceId, request.jwtUser.id!))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    const [fields, aliases, evidence, glyphs, relationships, images] = await Promise.all([
      db.select().from(entityFields).where(eq(entityFields.entityId, id)),
      db.select().from(entityAliases).where(eq(entityAliases.entityId, id)),
      db.select().from(entityEvidence).where(eq(entityEvidence.entityId, id)),
      db.select().from(entityGlyphs).where(eq(entityGlyphs.entityId, id)),
      db.select().from(entityRelationships).where(eq(entityRelationships.sourceEntityId, id)),
      db.select().from(entityImages).where(eq(entityImages.entityId, id)),
    ]);

    // Build keyed record from field rows for easy UI consumption
    const fieldsRecord: Record<string, string> = {};
    for (const f of fields) {
      if (f.fieldName && f.fieldValue) {
        fieldsRecord[f.fieldName] = f.fieldValue;
      }
    }

    return reply.send({
      success: true,
      data: { ...entity, fields, fieldsRecord, aliases, evidence, glyphs, relationships, images },
    });
  });

  // POST /sources/:id/entities
  app.post<{ Params: { id: string } }>('/sources/:id/entities', async (request, reply) => {
    const sourceId = request.params.id;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id!))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const parsed = createEntitySchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    // Look up projectId from the source
    const [sourceRow] = await db.select({ projectId: sources.projectId }).from(sources).where(eq(sources.id, sourceId)).limit(1);
    if (!sourceRow) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    // Map 'faction' to 'world_detail' for DB enum compatibility
    const entityData = {
      ...parsed.data,
      entityType: parsed.data.entityType === 'faction' ? 'world_detail' as const : parsed.data.entityType,
    };

    const [entity] = await db
      .insert(entities)
      .values({ ...entityData, sourceId, projectId: sourceRow.projectId })
      .returning();

    return reply.status(201).send({ success: true, data: entity });
  });

  // PUT /entities/:id
  app.put<{ Params: { id: string } }>('/entities/:id', async (request, reply) => {
    const { id } = request.params;

    const [existing] = await db
      .select()
      .from(entities)
      .where(eq(entities.id, id))
      .limit(1);

    if (!existing) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    if (!existing.sourceId || !(await verifySourceAccess(existing.sourceId, request.jwtUser.id!))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    const parsed = updateEntitySchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    // Map 'faction' to 'world_detail' for DB enum compatibility
    const { entityType: rawType, ...restData } = parsed.data;
    const mappedType = rawType === 'faction' ? 'world_detail' as const : rawType;
    const updateData = { ...restData, ...(mappedType !== undefined ? { entityType: mappedType } : {}) };

    const [updated] = await db
      .update(entities)
      .set(updateData)
      .where(eq(entities.id, id))
      .returning();

    return reply.send({ success: true, data: updated });
  });

  // PATCH /entities/:id/fields — upsert individual entity fields
  app.patch<{ Params: { id: string } }>('/entities/:id/fields', async (request, reply) => {
    const { id } = request.params;

    const [entity] = await db.select().from(entities).where(eq(entities.id, id)).limit(1);
    if (!entity) return reply.status(404).send({ success: false, error: 'Entity not found' });
    if (!entity.sourceId || !(await verifySourceAccess(entity.sourceId, request.jwtUser.id!))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    const schema = z.record(z.string().max(255), z.string().nullable());
    const parsed = schema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({ success: false, error: 'Body must be a Record<string (max 255 chars), string | null>' });
    }

    for (const [fieldName, fieldValue] of Object.entries(parsed.data)) {
      if (fieldValue === null || fieldValue === '') {
        // Delete the field
        await db.delete(entityFields).where(
          and(eq(entityFields.entityId, id), eq(entityFields.fieldName, fieldName)),
        );
      } else {
        // Upsert
        const [existing] = await db
          .select({ id: entityFields.id })
          .from(entityFields)
          .where(and(eq(entityFields.entityId, id), eq(entityFields.fieldName, fieldName)))
          .limit(1);

        if (existing) {
          await db
            .update(entityFields)
            .set({ fieldValue: fieldValue.slice(0, 5000) })
            .where(eq(entityFields.id, existing.id));
        } else {
          await db.insert(entityFields).values({
            entityId: id,
            fieldName,
            fieldValue: fieldValue.slice(0, 5000),
          });
        }
      }
    }

    // Return updated fields
    const allFields = await db.select().from(entityFields).where(eq(entityFields.entityId, id));
    const fieldsRecord: Record<string, string> = {};
    for (const f of allFields) {
      if (f.fieldName && f.fieldValue) fieldsRecord[f.fieldName] = f.fieldValue;
    }

    return reply.send({ success: true, data: fieldsRecord });
  });

  // GET /entities/:id/points — all points where this entity has presence tags
  app.get<{ Params: { id: string } }>('/entities/:id/points', async (request, reply) => {
    const { id } = request.params;

    const [entity] = await db.select().from(entities).where(eq(entities.id, id)).limit(1);
    if (!entity) return reply.status(404).send({ success: false, error: 'Entity not found' });
    if (!entity.sourceId || !(await verifySourceAccess(entity.sourceId, request.jwtUser.id!))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    const rows = await db
      .select({
        presenceId: pointEntityPresence.id,
        role: pointEntityPresence.role,
        entityType: pointEntityPresence.entityType,
        point: points,
      })
      .from(pointEntityPresence)
      .innerJoin(points, eq(pointEntityPresence.pointId, points.id))
      .where(eq(pointEntityPresence.entityId, id));

    return reply.send({ success: true, data: rows });
  });

  // GET /entities/:id/context — narrative context for a selected entity
  app.get<{ Params: { id: string } }>('/entities/:id/context', async (request, reply) => {
    const { id } = request.params;

    const [entity] = await db.select().from(entities).where(eq(entities.id, id)).limit(1);
    if (!entity) return reply.status(404).send({ success: false, error: 'Entity not found' });
    if (!entity.sourceId || !(await verifySourceAccess(entity.sourceId, request.jwtUser.id!))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    // Build fields record
    const fields = await db.select().from(entityFields).where(eq(entityFields.entityId, id));
    const fieldsRecord: Record<string, string> = {};
    for (const f of fields) {
      if (f.fieldName && f.fieldValue) fieldsRecord[f.fieldName] = f.fieldValue;
    }

    // Gather point IDs from pointEntityPresence
    const presencePoints = await db
      .select({ pointId: pointEntityPresence.pointId })
      .from(pointEntityPresence)
      .where(eq(pointEntityPresence.entityId, id));

    const allPointIds = presencePoints.map((r) => r.pointId);

    // Distinct narrative threads that include any of those points
    let threadRows: {
      id: string;
      name: string;
      color: string | null;
      narrativeType: string | null;
      isMainPlot: boolean | null;
    }[] = [];
    if (allPointIds.length > 0) {
      threadRows = await db
        .selectDistinct({
          id: narrativeThreads.id,
          name: narrativeThreads.name,
          color: narrativeThreads.color,
          narrativeType: narrativeThreads.narrativeType,
          isMainPlot: narrativeThreads.isMainPlot,
        })
        .from(threadPoints)
        .innerJoin(narrativeThreads, eq(threadPoints.threadId, narrativeThreads.id))
        .where(inArray(threadPoints.pointId, allPointIds));
    }

    return reply.send({
      success: true,
      data: {
        entity: {
          id: entity.id,
          name: entity.name,
          entityType: entity.entityType,
          fields: fieldsRecord,
        },
        threads: threadRows,
      },
    });
  });

  // DELETE /entities/:id
  app.delete<{ Params: { id: string } }>('/entities/:id', async (request, reply) => {
    const { id } = request.params;

    const [existing] = await db
      .select()
      .from(entities)
      .where(eq(entities.id, id))
      .limit(1);

    if (!existing) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    if (!existing.sourceId || !(await verifySourceAccess(existing.sourceId, request.jwtUser.id!))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    await db.delete(entities).where(eq(entities.id, id));

    return reply.send({ success: true, data: { deleted: id } });
  });

  // POST /entities/:id/enrich — re-enrich a single entity using current DB state
  // Evidence = current script + existing fields + point summaries + narrative threads
  app.post<{ Params: { id: string } }>('/entities/:id/enrich', async (request, reply) => {
    const { id } = request.params;

    const [entity] = await db.select().from(entities).where(eq(entities.id, id)).limit(1);
    if (!entity) return reply.status(404).send({ success: false, error: 'Entity not found' });
    if (!entity.sourceId || !(await verifySourceAccess(entity.sourceId, request.jwtUser.id!))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    const { getLiteApiKey, getLiteModel } = await import('../api/lite-llm.js');
    const apiKey = getLiteApiKey();
    if (!apiKey) {
      return reply.status(500).send({ success: false, error: 'DEEPSEEK_API not configured' });
    }

    try {
      // ── Gather all DB evidence for this entity ──

      // 1. Current script text
      const [source] = await db
        .select({ currentText: sources.currentText, rawText: sources.rawText })
        .from(sources)
        .where(eq(sources.id, entity.sourceId!))
        .limit(1);
      const scriptText = source?.currentText || source?.rawText || '';

      // 2. Existing entity fields
      const existingFields = await db
        .select({ fieldName: entityFields.fieldName, fieldValue: entityFields.fieldValue })
        .from(entityFields)
        .where(eq(entityFields.entityId, id));
      const currentFieldsMap: Record<string, string> = {};
      for (const f of existingFields) {
        if (f.fieldName && f.fieldValue) currentFieldsMap[f.fieldName] = f.fieldValue;
      }

      // 3. Point summaries where this entity appears
      const presenceRows = await db
        .select({ pointId: pointEntityPresence.pointId })
        .from(pointEntityPresence)
        .where(eq(pointEntityPresence.entityId, id));
      const pointIds = presenceRows.map(r => r.pointId);

      let pointSummaries: { title: string | null; summary: string | null; prose: string | null }[] = [];
      if (pointIds.length > 0) {
        pointSummaries = await db
          .select({ title: points.title, summary: points.summary, prose: points.prose })
          .from(points)
          .where(inArray(points.id, pointIds));
      }

      // 4. Narrative threads this entity participates in
      let threadDescs: { name: string; description: string | null; narrativeType: string | null }[] = [];
      if (pointIds.length > 0) {
        threadDescs = await db
          .selectDistinct({
            name: narrativeThreads.name,
            description: narrativeThreads.description,
            narrativeType: narrativeThreads.narrativeType,
          })
          .from(threadPoints)
          .innerJoin(narrativeThreads, eq(threadPoints.threadId, narrativeThreads.id))
          .where(inArray(threadPoints.pointId, pointIds));
      }

      // 5. World context
      const [wc] = await db
        .select({ rawJson: worldContext.rawJson })
        .from(worldContext)
        .where(eq(worldContext.sourceId, entity.sourceId!))
        .limit(1);

      // ── Build enrichment prompt from DB state ──

      const enricher = new EntityEnricher(apiKey);
      const worldCtx: WCType = wc?.rawJson
        ? (wc.rawJson as unknown as WCType)
        : await enricher.buildWorldContext(scriptText);

      const worldXml = [
        '<world_context>',
        worldCtx.era ? `  <era>${worldCtx.era}</era>` : '',
        worldCtx.culture ? `  <culture>${worldCtx.culture}</culture>` : '',
        worldCtx.clothing_norms ? `  <clothing_norms>${worldCtx.clothing_norms}</clothing_norms>` : '',
        worldCtx.mood ? `  <mood>${worldCtx.mood}</mood>` : '',
        worldCtx.biome ? `  <biome>${worldCtx.biome}</biome>` : '',
        worldCtx.architecture_style ? `  <architecture>${worldCtx.architecture_style}</architecture>` : '',
        worldCtx.color_palette ? `  <palette>${worldCtx.color_palette}</palette>` : '',
        worldCtx.lighting_style ? `  <lighting>${worldCtx.lighting_style}</lighting>` : '',
        worldCtx.technology_level ? `  <tech>${worldCtx.technology_level}</tech>` : '',
        '</world_context>',
      ].filter(Boolean).join('\n');

      // Existing fields as context for refinement
      const existingFieldsBlock = Object.entries(currentFieldsMap).length > 0
        ? 'EXISTING FIELDS (refine and improve, do not regress):\n' +
          Object.entries(currentFieldsMap).map(([k, v]) => `  ${k}: ${v}`).join('\n')
        : '';

      // Scene/point evidence from DB
      const sceneEvidence = pointSummaries
        .filter(p => p.title || p.summary || p.prose)
        .slice(0, 20)
        .map(p => [p.title, p.summary, p.prose].filter(Boolean).join(' — '))
        .join('\n');

      // Narrative thread context
      const narrativeContext = threadDescs.length > 0
        ? 'NARRATIVE THREADS:\n' + threadDescs
            .map(t => `  - ${t.name}${t.narrativeType ? ` (${t.narrativeType})` : ''}${t.description ? `: ${t.description}` : ''}`)
            .join('\n')
        : '';

      // Script grep — pull lines around entity name from current script
      let scriptContext = '';
      if (scriptText) {
        const nameLower = entity.name.toLowerCase();
        const lines = scriptText.split('\n');
        const matchedLines: string[] = [];
        for (let i = 0; i < lines.length; i++) {
          if (lines[i].toLowerCase().includes(nameLower)) {
            const start = Math.max(0, i - 1);
            const end = Math.min(lines.length, i + 2);
            matchedLines.push(lines.slice(start, end).join('\n'));
            if (matchedLines.length >= 15) break;
          }
        }
        if (matchedLines.length > 0) {
          scriptContext = 'SCRIPT REFERENCES:\n' + matchedLines.join('\n---\n');
        }
      }

      // ── Build the type-specific prompt ──

      const entityType = entity.entityType as string;
      let fieldSpec: string;
      if (entityType === 'character') {
        fieldSpec =
          `Generate these EXACT fields as JSON (no markdown fences):\n` +
          `- "body": ethnicity, age, gender, build, height, skin tone, distinguishing physical traits. MUST match world context. (30-50 words)\n` +
          `- "head_face": face shape, eye details, nose, lips, jaw, hair color/length/style, facial hair, scars/marks. (30-50 words)\n` +
          `- "clothing": garment types, silhouettes, fabrics, colors, patterns, accessories. MUST match world era. (30-50 words)\n` +
          `- "posture": stance, movement style, body language, energy. (20-30 words)\n` +
          `- "faction_affiliation": faction/organization name, or "none". Just the name.\n` +
          `- "summary": 1-2 sentence overview — who they are and their role. (20-40 words)\n` +
          `- "appearance": prose paragraph combining hair, build, skin, clothing. (40-60 words)\n` +
          `- "psychology": personality traits, motivations, inner conflicts. (30-50 words)\n` +
          `- "tendencies": behavioral patterns from scene dynamics, recurring props, spatial habits. (30-50 words)\n` +
          `- "language": speech patterns, formality, rhythm, register. (30-50 words)\n\n` +
          `Return ONLY valid JSON with these 10 keys.`;
      } else if (entityType === 'location' || entityType === 'world') {
        fieldSpec =
          `Generate these EXACT fields as JSON (no markdown fences):\n` +
          `- "atmosphere": overall mood, ambiance, sensory experience. (30-50 words)\n` +
          `- "architecture": building style, materials, structural features. (30-50 words)\n` +
          `- "props": objects, furnishings, notable items present. (20-40 words)\n` +
          `- "lighting": natural/artificial light, time-of-day character. (20-30 words)\n` +
          `- "summary": 1-2 sentence overview of this location and its narrative role. (20-40 words)\n` +
          `- "appearance": prose paragraph combining all visual elements. (40-60 words)\n\n` +
          `Return ONLY valid JSON with these 6 keys.`;
      } else if (entityType === 'faction') {
        fieldSpec =
          `Generate these EXACT fields as JSON (no markdown fences):\n` +
          `- "ideology": core beliefs, goals, driving philosophy. (30-50 words)\n` +
          `- "structure": leadership, hierarchy, organization. (20-40 words)\n` +
          `- "visual_identity": uniforms, symbols, colors, insignia. (20-40 words)\n` +
          `- "summary": 1-2 sentence overview of the faction. (20-40 words)\n` +
          `- "appearance": prose describing how members/territory look. (40-60 words)\n\n` +
          `Return ONLY valid JSON with these 5 keys.`;
      } else {
        fieldSpec =
          `Generate these EXACT fields as JSON (no markdown fences):\n` +
          `- "appearance": full visual description. (30-50 words)\n` +
          `- "material": materials, texture, construction. (20-30 words)\n` +
          `- "function": purpose and usage. (20-30 words)\n` +
          `- "summary": 1-2 sentence overview. (20-40 words)\n\n` +
          `Return ONLY valid JSON with these 4 keys.`;
      }

      const prompt =
        `You are a world-builder for cinematic pre-production.\n\n` +
        `${worldXml}\n\n` +
        `ENTITY: ${entity.name} (${entityType})\n\n` +
        (existingFieldsBlock ? `${existingFieldsBlock}\n\n` : '') +
        (sceneEvidence ? `SCENE APPEARANCES:\n${sceneEvidence}\n\n` : '') +
        (narrativeContext ? `${narrativeContext}\n\n` : '') +
        (scriptContext ? `${scriptContext}\n\n` : '') +
        `CRITICAL: If direct description is limited, INFER from the world context, narratives, and scene evidence. ` +
        `Every field MUST have a complete, specific answer. Do NOT say "insufficient evidence".\n\n` +
        fieldSpec;

      // ── Call lite LLM (DeepSeek V4 Flash) ──
      const client = enricher['getGrokClient']();
      const response = await client.chat.completions.create({
        model: getLiteModel(),
        messages: [{ role: 'user', content: prompt }],
        max_tokens: 800,
      });

      let raw = response.choices[0]?.message?.content?.trim() ?? '{}';
      request.log.info({ entityName: entity.name, liteRawLength: raw.length, liteRaw: raw.slice(0, 500) }, 'DeepSeek enrich response');

      if (raw.startsWith('```')) {
        raw = raw.replace(/^```(?:json)?\s*/, '').replace(/\s*```$/, '');
      }

      let fields: Record<string, string>;
      try {
        fields = JSON.parse(raw);
      } catch (parseErr) {
        request.log.error({ raw: raw.slice(0, 500), parseErr }, 'Lite LLM returned invalid JSON');
        return reply.status(500).send({ success: false, error: 'Lite LLM returned invalid JSON', raw: raw.slice(0, 300) });
      }

      request.log.info({ entityName: entity.name, fieldKeys: Object.keys(fields), fieldCount: Object.keys(fields).length }, 'Parsed enrichment fields');

      // ── Wipe + write fields ──
      await db.delete(entityFields).where(eq(entityFields.entityId, id));
      await db.delete(entityFactions).where(eq(entityFactions.entityId, id));

      let fieldCount = 0;
      for (const [fieldName, fieldValue] of Object.entries(fields)) {
        if (fieldValue) {
          await db.insert(entityFields).values({
            entityId: id,
            fieldName,
            fieldValue: String(fieldValue).slice(0, 600),
          });
          fieldCount++;
        }
      }

      request.log.info({ entityId: id, fieldCount }, 'Entity fields written to DB');

      const fieldsRecord: Record<string, string> = {};
      for (const [k, v] of Object.entries(fields)) {
        if (v) fieldsRecord[k] = String(v).slice(0, 600);
      }

      return reply.send({
        success: true,
        data: { entityId: id, fieldCount, fields: fieldsRecord },
      });
    } catch (err) {
      request.log.error(err, 'Entity enrichment failed');
      return reply.status(500).send({
        success: false,
        error: err instanceof Error ? err.message : 'Enrichment failed',
      });
    }
  });

  // ============================================================
  // ENTITY MERGE
  // ============================================================

  /**
   * POST /projects/:projectId/entities/merge
   *
   * Merge two entities into one. The primary entity absorbs the secondary:
   * - Sub-entries from secondary are transferred (unless conflicting + excluded)
   * - All beat FKs (itemEntityId, objectEntityId) repointed to primary
   * - Secondary entity name becomes an alias on primary (aliasType='alter_ego')
   * - Secondary entity is soft-deleted (or hard-deleted)
   */
  const mergeSchema = z.object({
    primaryEntityId: z.string().uuid(),
    secondaryEntityId: z.string().uuid(),
    /** Sub-entry IDs from secondary to merge (defaults to all) */
    includeSubEntryIds: z.array(z.string().uuid()).optional(),
    /** Sub-entry IDs to exclude from merge */
    excludeSubEntryIds: z.array(z.string().uuid()).optional(),
  });

  app.post<{
    Params: { projectId: string };
    Body: z.infer<typeof mergeSchema>;
  }>('/projects/:projectId/entities/merge', async (request, reply) => {
    const { projectId } = request.params;
    const parsed = mergeSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({ success: false, error: parsed.error.issues.map(i => i.message).join(', ') });
    }

    const { primaryEntityId, secondaryEntityId, excludeSubEntryIds = [] } = parsed.data;

    if (primaryEntityId === secondaryEntityId) {
      return reply.status(400).send({ success: false, error: 'Cannot merge entity with itself' });
    }

    try {
      // Verify both entities exist and belong to the project
      const [primary] = await db.select().from(entities).where(and(eq(entities.id, primaryEntityId), eq(entities.projectId, projectId))).limit(1);
      const [secondary] = await db.select().from(entities).where(and(eq(entities.id, secondaryEntityId), eq(entities.projectId, projectId))).limit(1);

      if (!primary || !secondary) {
        return reply.status(404).send({ success: false, error: 'One or both entities not found in this project' });
      }

      // 1. Transfer sub-entries from secondary to primary (excluding specified)
      const secondarySubEntries = await db
        .select()
        .from(entitySubEntries)
        .where(eq(entitySubEntries.entityId, secondaryEntityId));

      let transferredCount = 0;
      for (const se of secondarySubEntries) {
        if (excludeSubEntryIds.includes(se.id)) continue;
        await db
          .update(entitySubEntries)
          .set({ entityId: primaryEntityId })
          .where(eq(entitySubEntries.id, se.id));
        transferredCount++;
      }

      // 2. Repoint all beat FKs from secondary to primary
      const [itemResult] = await db.execute(
        `UPDATE beats SET item_entity_id = '${primaryEntityId}' WHERE item_entity_id = '${secondaryEntityId}'`
      ) as any;
      const [objectResult] = await db.execute(
        `UPDATE beats SET object_entity_id = '${primaryEntityId}' WHERE object_entity_id = '${secondaryEntityId}'`
      ) as any;

      // 3. Transfer entity aliases from secondary to primary
      await db
        .update(entityAliases)
        .set({ entityId: primaryEntityId })
        .where(eq(entityAliases.entityId, secondaryEntityId));

      // 4. Auto-alias: add secondary entity name as alias on primary
      await db.insert(entityAliases).values({
        entityId: primaryEntityId,
        aliasName: secondary.name,
        aliasType: 'alter_ego',
        origin: 'merge',
      }).onConflictDoNothing();

      // 5. Transfer entity presence records
      await db.execute(
        `UPDATE point_entity_presence SET entity_id = '${primaryEntityId}' WHERE entity_id = '${secondaryEntityId}' AND NOT EXISTS (SELECT 1 FROM point_entity_presence WHERE entity_id = '${primaryEntityId}' AND point_id = point_entity_presence.point_id)`
      );

      // 6. Transfer entity fields (legacy EAV)
      await db
        .update(entityFields)
        .set({ entityId: primaryEntityId })
        .where(eq(entityFields.entityId, secondaryEntityId));

      // 7. Delete the secondary entity
      await db.delete(entities).where(eq(entities.id, secondaryEntityId));

      return reply.send({
        success: true,
        data: {
          primaryEntityId,
          mergedEntityId: secondaryEntityId,
          mergedEntityName: secondary.name,
          subEntriesTransferred: transferredCount,
          aliasCreated: secondary.name,
        },
      });
    } catch (err) {
      request.log.error(err, 'Entity merge failed');
      return reply.status(500).send({
        success: false,
        error: err instanceof Error ? err.message : 'Entity merge failed',
      });
    }
  });
}
