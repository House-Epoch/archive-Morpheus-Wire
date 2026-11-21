/**
 * Fix duplicate points: keep the newest set (latest CP3 root), delete older duplicates.
 * Usage: npx tsx test/fix-point-dupes.ts
 */
import 'dotenv/config';
import { db } from '../src/db/index.js';
import { points, pointCharacters, pointGlyphs, frameComponents, sources } from '../src/db/schema.js';
import { eq, inArray, and } from 'drizzle-orm';

async function main() {
  const allSources = await db.select({ id: sources.id, name: sources.name }).from(sources);

  for (const source of allSources) {
    // Find all CP3 root points for this source
    const roots = await db
      .select({ id: points.id, createdAt: points.createdAt })
      .from(points)
      .where(and(eq(points.sourceId, source.id), eq(points.pointClass, 'coarse')));

    if (roots.length <= 1) {
      console.log(`${source.name}: OK (${roots.length} root)`);
      continue;
    }

    // Sort by createdAt descending — keep the newest
    roots.sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime());
    const keepRootId = roots[0].id;
    const deleteRootIds = roots.slice(1).map(r => r.id);

    console.log(`${source.name}: ${roots.length} CP3 roots — keeping ${keepRootId}, deleting ${deleteRootIds.length} old ones`);

    // Find all points that are children of the old roots (recursively)
    const allPts = await db
      .select({ id: points.id, parentId: points.parentId })
      .from(points)
      .where(eq(points.sourceId, source.id));

    // Build parent→children map
    const childrenOf = new Map<string, string[]>();
    for (const pt of allPts) {
      if (pt.parentId) {
        const arr = childrenOf.get(pt.parentId) || [];
        arr.push(pt.id);
        childrenOf.set(pt.parentId, arr);
      }
    }

    // Collect all point IDs to delete (old roots + their descendants)
    const toDelete = new Set<string>();
    const queue = [...deleteRootIds];
    while (queue.length > 0) {
      const id = queue.pop()!;
      toDelete.add(id);
      const children = childrenOf.get(id) || [];
      queue.push(...children);
    }

    if (toDelete.size === 0) continue;

    const deleteIds = [...toDelete];
    console.log(`  Deleting ${deleteIds.length} points (${deleteRootIds.length} old roots + descendants)`);

    // Delete related records first
    await db.delete(pointCharacters).where(inArray(pointCharacters.pointId, deleteIds));
    await db.delete(pointGlyphs).where(inArray(pointGlyphs.pointId, deleteIds));
    await db.delete(frameComponents).where(inArray(frameComponents.framePointId, deleteIds));
    await db.delete(points).where(inArray(points.id, deleteIds));

    console.log(`  ✓ Cleaned`);
  }

  // Verify
  console.log('\n--- Verification ---');
  for (const source of allSources) {
    const pts = await db.select({ id: points.id, grainLevel: points.grainLevel, pointClass: points.pointClass })
      .from(points).where(eq(points.sourceId, source.id));
    const g1 = pts.filter(p => p.grainLevel === 1).length;
    const coarse = pts.filter(p => p.pointClass === 'coarse').length;
    console.log(`${source.name}: ${pts.length} total, ${coarse} coarse, ${g1} G1 scenes`);
  }

  process.exit(0);
}

main().catch(e => { console.error(e); process.exit(1); });
