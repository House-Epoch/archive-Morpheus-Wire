/**
 * Run the pipeline on a local text file and monitor what entities/points get created.
 * Usage: npx tsx test/run-pipeline-test.ts
 */
import 'dotenv/config';
import fs from 'fs';
import { db } from '../src/db/index.js';
import { projects, sources, entities, points } from '../src/db/schema.js';
import { eq } from 'drizzle-orm';

const FILE_PATH = '/home/nikoles16/Downloads/Inter_Knotted.txt';
const BASE_URL = 'http://localhost:3000';

async function main() {
  const text = fs.readFileSync(FILE_PATH, 'utf-8');
  console.log(`Read ${text.length} chars from ${FILE_PATH}`);

  // Get auth token via agent-test login
  const loginRes = await fetch(`${BASE_URL}/agent-test/login`, { method: 'POST' });
  const loginData = await loginRes.json() as any;
  const token = loginData.data.token;
  console.log('Got auth token for user:', loginData.data.user.email);

  const headers = {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${token}`,
  };

  // Create project with the text file
  const projRes = await fetch(`${BASE_URL}/projects`, {
    method: 'POST',
    headers,
    body: JSON.stringify({
      name: 'Pipeline Test - IK Direct',
      projectType: 'series',
      pitchText: text,
    }),
  });

  if (!projRes.ok) {
    console.error('Failed to create project:', projRes.status, await projRes.text());
    process.exit(1);
  }

  const projData = await projRes.json() as any;
  const projectId = projData.data?.project?.id ?? projData.project?.id ?? projData.id;
  console.log('Created project:', projectId);

  // Wait for sources to appear
  await new Promise(r => setTimeout(r, 3000));

  const srcs = await db.select({ id: sources.id, name: sources.name })
    .from(sources).where(eq(sources.projectId, projectId));
  console.log('Sources:', srcs);

  if (srcs.length === 0) {
    console.error('No sources created');
    process.exit(1);
  }

  const sourceId = srcs[0].id;

  // Poll for pipeline completion
  console.log('\nMonitoring pipeline...');
  for (let i = 0; i < 120; i++) {
    await new Promise(r => setTimeout(r, 5000));

    const proj = await db.select({ status: projects.status })
      .from(projects).where(eq(projects.id, projectId));
    const status = proj[0]?.status;

    const pts = await db.select({ id: points.id, pointClass: points.pointClass, grainLevel: points.grainLevel })
      .from(points).where(eq(points.sourceId, sourceId));
    const ents = await db.select({ id: entities.id, name: entities.name, entityType: entities.entityType, confidence: entities.confidence })
      .from(entities).where(eq(entities.sourceId, sourceId));

    const coarse = pts.filter(p => p.pointClass === 'coarse').length;
    const g1 = pts.filter(p => p.grainLevel === 1).length;
    const g2 = pts.filter(p => p.grainLevel === 2).length;

    console.log(`[${(i+1)*5}s] status=${status} points=${pts.length} (coarse=${coarse}, g1=${g1}, g2=${g2}) entities=${ents.length}`);

    if (ents.length > 0) {
      console.log('  Current entities:');
      ents.sort((a, b) => a.name.localeCompare(b.name));
      ents.forEach(e => console.log(`    ${e.entityType.padEnd(10)} conf=${String(e.confidence).padEnd(6)} ${e.name}`));
    }

    if (status === 'active' || status === 'completed') {
      console.log('\n=== PIPELINE COMPLETE ===');

      // Check what the API returns to the frontend
      const apiRes = await fetch(`${BASE_URL}/sources/${sourceId}/entities`, { headers });
      const apiEntities = await apiRes.json() as any[];
      console.log(`\n=== API RESPONSE (what frontend sees) === ${apiEntities.length} entities`);
      if (Array.isArray(apiEntities)) {
        apiEntities.forEach((e: any) => console.log(`  ${(e.entityType ?? e.entity_type ?? '?').padEnd(10)} ${e.name}`));
      } else {
        console.log('Raw response:', JSON.stringify(apiEntities).slice(0, 500));
      }
      break;
    }
  }

  process.exit(0);
}

main().catch(e => { console.error(e); process.exit(1); });
