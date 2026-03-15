/**
 * Enrichment Sync — reads from PostgreSQL (Drizzle) and writes to SQLite mirror.
 * One .db file per source at data/enrichment/{sourceId}.db
 */

import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  sources,
  entities,
  entityFields,
  entityGlyphs,
  entityEvidence,
  entityFactions,
  points,
  pointCharacters,
  pointGlyphs,
  worldContext,
  frameComponents,
} from '../db/schema.js';
import { EnrichmentDB } from './enrichment-db.js';
import type { PipelineLogger } from '../lib/pipeline-logger.js';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { dirname } from 'node:path';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const DATA_DIR = join(__dirname, '..', '..', 'data', 'enrichment');

function dbPathForSource(sourceId: string): string {
  return join(DATA_DIR, `${sourceId}.db`);
}

/**
 * Full sync: mirrors all data for a source from PostgreSQL into a local SQLite DB.
 * Creates the DB if it doesn't exist; rebuilds all breadcrumbs at the end.
 */
export async function fullSync(sourceId: string, logger?: PipelineLogger): Promise<void> {
  const edb = new EnrichmentDB(dbPathForSource(sourceId), logger);
  logger?.startTimer('fullSync');

  try {
    // ── 1. Source ──────────────────────────────────────────────────────────
    logger?.info('enrichment-sync', 'Stage 1: syncing source', { sourceId });
    let sqSourceId: number;
    try {
      const [source] = await db
        .select()
        .from(sources)
        .where(eq(sources.id, sourceId))
        .limit(1);

      if (!source) throw new Error(`Source not found in PostgreSQL: ${sourceId}`);
      sqSourceId = edb.upsertSource(source.name, source.filePath ?? '');
    } catch (err) {
      logger?.error('enrichment-sync', 'Stage 1 failed', err instanceof Error ? err : undefined, { sourceId });
      throw err;
    }

    // ── 2. World context ───────────────────────────────────────────────────
    logger?.info('enrichment-sync', 'Stage 2: syncing world context');
    try {
      const wcRows = await db
        .select()
        .from(worldContext)
        .where(eq(worldContext.sourceId, sourceId));

      for (const wc of wcRows) {
        const fields: Record<string, string | null> = {
          era: wc.era,
          culture: wc.culture,
          clothing_norms: wc.clothingNorms,
          architecture_style: wc.architectureStyle,
          color_palette: wc.colorPalette,
          lighting_style: wc.lightingStyle,
          mood: wc.mood,
          technology_level: wc.technologyLevel,
          technology_items: wc.technologyItems,
          infrastructure: wc.infrastructure,
          biome: wc.biome,
          climate: wc.climate,
          flora_desc: wc.floraDesc,
          natural_mood: wc.naturalMood,
        };
        for (const [k, v] of Object.entries(fields)) {
          if (v) edb.setWorldContext(sqSourceId, k, v);
        }
      }
      logger?.debug('enrichment-sync', 'Stage 2 done', { wcRows: wcRows.length });
    } catch (err) {
      logger?.error('enrichment-sync', 'Stage 2 failed', err instanceof Error ? err : undefined);
      throw err;
    }

    // ── 3. Entities + fields + glyphs + evidence ───────────────────────────
    logger?.info('enrichment-sync', 'Stage 3: syncing entities');
    const pgIdToSqId = new Map<string, number>();
    let entityRows: (typeof entities.$inferSelect)[];
    try {
      entityRows = await db
        .select()
        .from(entities)
        .where(eq(entities.sourceId, sourceId));

      for (const ent of entityRows) {
        const sqEntityId = edb.upsertEntity(sqSourceId, ent.name, ent.entityType, {
          lowConfidence: (ent.confidence ?? 1) < 0.5,
        });
        pgIdToSqId.set(ent.id, sqEntityId);

        // Fields
        const fields = await db
          .select()
          .from(entityFields)
          .where(eq(entityFields.entityId, ent.id));
        for (const f of fields) {
          if (f.fieldValue) edb.setEntityField(sqEntityId, f.fieldName, f.fieldValue);
        }

        // Glyphs
        const glyphs = await db
          .select()
          .from(entityGlyphs)
          .where(eq(entityGlyphs.entityId, ent.id));
        edb.setEntityGlyphs(
          sqEntityId,
          glyphs
            .filter((g) => g.glyphId)
            .map((g) => [g.glyphId!, g.sourceField ?? g.glyphDomain ?? ''] as [string, string]),
        );

        // Evidence
        const evidence = await db
          .select()
          .from(entityEvidence)
          .where(eq(entityEvidence.entityId, ent.id));
        for (const ev of evidence) {
          if (ev.mentionText) {
            edb['db']
              .prepare(
                'INSERT INTO entity_evidence (entity_id, mention_text, scene_number) VALUES (?, ?, ?)',
              )
              .run(sqEntityId, ev.mentionText, ev.sceneNumber ?? null);
          }
        }
      }

      // Faction links (after all entities are inserted)
      for (const ent of entityRows) {
        const factions = await db
          .select()
          .from(entityFactions)
          .where(eq(entityFactions.entityId, ent.id));
        for (const f of factions) {
          const sqEntity = pgIdToSqId.get(ent.id);
          const sqFaction = pgIdToSqId.get(f.factionId);
          if (sqEntity != null && sqFaction != null) {
            edb['db']
              .prepare(
                'INSERT OR REPLACE INTO entity_factions (entity_id, faction_entity_id, rank) VALUES (?, ?, ?)',
              )
              .run(sqEntity, sqFaction, f.role ?? '');
          }
        }
      }
      logger?.debug('enrichment-sync', 'Stage 3 done', { entityCount: entityRows.length });
    } catch (err) {
      logger?.error('enrichment-sync', 'Stage 3 failed', err instanceof Error ? err : undefined);
      throw err;
    }

    // ── 4. Points + characters + glyphs ───────────────────────────────────
    logger?.info('enrichment-sync', 'Stage 4: syncing points');
    try {
      const pointRows = await db
        .select()
        .from(points)
        .where(eq(points.sourceId, sourceId))
        .orderBy(points.ordinal, points.createdAt);

      const pgPointToSqPoint = new Map<string, number>();

      for (const pt of pointRows) {
        const sqParentId = pt.parentId ? pgPointToSqPoint.get(pt.parentId) ?? null : null;

        const sqPointId = edb.upsertPoint({
          sourceId: sqSourceId,
          parentId: sqParentId,
          pointClass: pt.pointClass,
          pointType: pt.pointType ?? '',
          tierLevel: pt.coarseLevel,
          grainLevel: pt.grainLevel,
          title: pt.title,
          summary: pt.summary,
          prose: pt.prose,
          ordinal: pt.ordinal ?? 0,
        });
        pgPointToSqPoint.set(pt.id, sqPointId);

        // Characters
        const chars = await db
          .select()
          .from(pointCharacters)
          .where(eq(pointCharacters.pointId, pt.id));
        for (const c of chars) {
          const sqEntityId = pgIdToSqId.get(c.entityId);
          if (sqEntityId != null && c.characterName) {
            edb.addPointCharacter(sqPointId, sqEntityId, c.characterName, c.role ?? undefined);
          }
        }

        // Point glyphs
        const glyphs = await db
          .select()
          .from(pointGlyphs)
          .where(eq(pointGlyphs.pointId, pt.id));
        for (const g of glyphs) {
          if (g.glyphId) {
            edb.addPointGlyph(sqPointId, g.glyphId, g.glyphDomain ?? undefined, g.sourceField ?? undefined);
          }
        }

        // Frame components
        const fcs = await db
          .select()
          .from(frameComponents)
          .where(eq(frameComponents.framePointId, pt.id));
        for (const fc of fcs) {
          if (fc.content) {
            edb['db']
              .prepare(
                'INSERT INTO frame_components (frame_point_id, component_type, content, speaker, ordinal) VALUES (?, ?, ?, ?, ?)',
              )
              .run(sqPointId, fc.componentType, fc.content, fc.speaker ?? null, fc.ordinal ?? 0);
          }
        }
      }
      logger?.debug('enrichment-sync', 'Stage 4 done', { pointCount: pointRows.length });
    } catch (err) {
      logger?.error('enrichment-sync', 'Stage 4 failed', err instanceof Error ? err : undefined);
      throw err;
    }

    // ── 5. Rebuild all breadcrumbs ─────────────────────────────────────────
    logger?.info('enrichment-sync', 'Stage 5: rebuilding breadcrumbs');
    try {
      edb.rebuildBreadcrumbs(sqSourceId);
    } catch (err) {
      logger?.error('enrichment-sync', 'Stage 5 failed', err instanceof Error ? err : undefined);
      throw err;
    }

    const ms = logger?.endTimer('fullSync');
    logger?.info('enrichment-sync', 'fullSync complete', { sourceId, durationMs: ms });
  } finally {
    edb.close();
  }
}
