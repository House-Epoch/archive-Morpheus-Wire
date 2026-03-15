/**
 * Test: Generate images for location and prop entities from the Inter-Knotted project.
 *
 * Usage: npx tsx test/test-location-prop-images.ts [--dry-run]
 *
 * --dry-run: Only prints the prompts that would be sent, no actual generation.
 */
import 'dotenv/config';
import { db } from '../src/db/index.js';
import { entities, entityFields, sources, projects } from '../src/db/schema.js';
import { eq, and, inArray } from 'drizzle-orm';
import { generateEntityPortrait } from '../src/services/image-generator.js';

const DRY_RUN = process.argv.includes('--dry-run');

async function main() {
  // Find the inter-knotted project
  const allProjects = await db
    .select({ id: projects.id, name: projects.name })
    .from(projects);

  const project = allProjects.find((p) =>
    p.name.toLowerCase().includes('inter') || p.name.toLowerCase().includes('knot'),
  );

  if (!project) {
    console.log('Available projects:', allProjects.map((p) => p.name).join(', '));
    console.error('Could not find inter-knotted project');
    process.exit(1);
  }

  console.log(`\nProject: "${project.name}" (${project.id})`);

  // Get source
  const [source] = await db
    .select({ id: sources.id, name: sources.name })
    .from(sources)
    .where(eq(sources.projectId, project.id))
    .limit(1);

  if (!source) {
    console.error('No source found for project');
    process.exit(1);
  }

  console.log(`Source: "${source.name}" (${source.id})\n`);

  // Get location + prop entities (non-noise only)
  const targetEntities = await db
    .select({
      id: entities.id,
      name: entities.name,
      entityType: entities.entityType,
      isNoise: entities.isNoise,
    })
    .from(entities)
    .where(
      and(
        eq(entities.sourceId, source.id),
        eq(entities.isNoise, false),
        inArray(entities.entityType, ['location', 'prop']),
      ),
    );

  console.log(`Found ${targetEntities.length} location/prop entities:\n`);

  for (const ent of targetEntities) {
    console.log(`── ${ent.entityType.toUpperCase()}: ${ent.name} (${ent.id}) ──`);

    // Load fields
    const fields = await db
      .select({ fieldName: entityFields.fieldName, fieldValue: entityFields.fieldValue })
      .from(entityFields)
      .where(eq(entityFields.entityId, ent.id));

    if (fields.length === 0) {
      console.log('  ⚠ No enriched fields — would be skipped by pipeline');
      console.log();
      continue;
    }

    console.log('  Fields:');
    for (const f of fields) {
      console.log(`    ${f.fieldName}: ${f.fieldValue?.slice(0, 120)}${(f.fieldValue?.length ?? 0) > 120 ? '...' : ''}`);
    }

    if (DRY_RUN) {
      // Build what the prompt would look like
      const fieldMap: Record<string, string> = {};
      for (const f of fields) {
        if (f.fieldValue) fieldMap[f.fieldName] = f.fieldValue;
      }

      const parts: string[] = [];
      if (ent.entityType === 'location') {
        parts.push('cinematic establishing wide shot, location reference, empty scene with no people');
        if (fieldMap.atmosphere) parts.push(fieldMap.atmosphere);
        if (fieldMap.architecture) parts.push(fieldMap.architecture);
        if (fieldMap.props) parts.push(fieldMap.props);
        parts.push(`location: ${ent.name}`);
        parts.push('no people, no figures, no characters, no humans visible');
      } else if (ent.entityType === 'prop') {
        parts.push('product photography, isolated object on neutral background, studio lighting');
        if (fieldMap.appearance) parts.push(fieldMap.appearance);
        if (fieldMap.material) parts.push(fieldMap.material);
        if (fieldMap.function) parts.push(fieldMap.function);
        parts.push(`object: ${ent.name}`);
        parts.push('no people, no hands, no figures, no characters visible');
      }

      const prompt = parts.filter(Boolean).join(', ')
        + ', no text, no watermark, no words, no writing visible in image';

      console.log(`\n  PROMPT (dry-run):\n  "${prompt}"\n`);
    } else {
      // Fire actual generation
      console.log('  Generating image...');
      try {
        const result = await generateEntityPortrait(ent.id, source.id);
        console.log(`  ✓ Success: ${result.imageUrl.slice(0, 80)}...`);
        console.log(`  Prompt used: "${result.prompt.slice(0, 150)}..."`);
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        console.log(`  ✗ Failed: ${msg}`);
      }
      console.log();
    }
  }

  console.log('Done.');
  process.exit(0);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
