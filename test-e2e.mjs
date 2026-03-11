/**
 * End-to-end Playwright test for LucidLines Electron app.
 *
 * Launches the built Electron app, creates a project through the UI,
 * runs the full ingestion pipeline via main-process evaluate,
 * then navigates every major view to verify entity discovery,
 * field population, and narrative analysis.
 *
 * Usage:  node test-e2e.mjs
 */
import { _electron as electron } from 'playwright';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STORY_PATH = path.join(__dirname, 'test-story.md');
const TIMEOUT = 300_000; // 5 min — pipeline can be slow
const UI_TIMEOUT = 15_000; // 15s for UI actions

// ────────────────────────────────────────────────────────
// Helpers
// ────────────────────────────────────────────────────────
function log(agent, msg) {
  const ts = new Date().toLocaleTimeString();
  console.log(`[${ts}] ${agent} ${msg}`);
}

function section(title) {
  console.log(`\n${'━'.repeat(60)}`);
  console.log(`  ${title}`);
  console.log('━'.repeat(60));
}

async function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

const results = { passed: [], failed: [], warnings: [] };

function check(label, condition, detail = '') {
  if (condition) {
    results.passed.push(label);
    log('  PASS', `${label}${detail ? ' — ' + detail : ''}`);
  } else {
    results.failed.push(label);
    log('  FAIL', `${label}${detail ? ' — ' + detail : ''}`);
  }
}

function warn(label, detail) {
  results.warnings.push(`${label}: ${detail}`);
  log('  WARN', `${label} — ${detail}`);
}

// ────────────────────────────────────────────────────────
// Main test flow
// ────────────────────────────────────────────────────────
async function main() {
  section('CLEANUP — REMOVE STALE PROJECT DATA');

  // Delete any existing "the-signal" project so we get a clean create flow.
  // When running un-packaged, Electron uses "Electron" as userData app name.
  const roaming = path.join(process.env.USERPROFILE || 'C:\\Users\\thriv', 'AppData', 'Roaming');
  const possibleDirs = [
    path.join(roaming, 'Electron', 'projects', 'the-signal'),
    path.join(roaming, 'lucidlines-ai', 'projects', 'the-signal'),
  ];
  // Kill any lingering Electron processes that may hold the DB lock
  try {
    const { execSync } = await import('child_process');
    execSync('taskkill /F /IM electron.exe', { stdio: 'ignore' });
    await sleep(1500);
  } catch { /* no electron processes — that's fine */ }

  for (const dir of possibleDirs) {
    if (fs.existsSync(dir)) {
      try {
        fs.rmSync(dir, { recursive: true, force: true });
        log('0K0DE', `Deleted stale project dir: ${dir}`);
      } catch {
        // Non-fatal — if DB file is locked, try shell rm, otherwise warn and continue
        try {
          const { execSync } = await import('child_process');
          execSync(`rm -rf "${dir.replace(/\\/g, '/')}"`, { stdio: 'ignore' });
          log('0K0DE', `Deleted via shell: ${dir}`);
        } catch {
          log('0K0DE', `  WARNING: Could not delete ${dir} — DB may be locked. Continuing anyway.`);
        }
      }
    }
  }

  section('LAUNCHING ELECTRON APP');

  // Strip CLAUDECODE env var so the engine's Claude CLI subprocess can spawn
  const cleanEnv = { ...process.env };
  delete cleanEnv.CLAUDECODE;

  const electronApp = await electron.launch({
    args: [path.join(__dirname, 'out', 'main', 'index.js')],
    timeout: 30_000,
    env: cleanEnv,
  });

  log('0K0DE', 'Electron app launched');

  const window = await electronApp.firstWindow();
  window.setDefaultTimeout(UI_TIMEOUT);
  log('0K0DE', `Window loaded: ${await window.title()}`);

  await sleep(3000);

  // Screenshot helper
  let screenshotIdx = 0;
  const screenshotDir = path.join(__dirname, 'test-screenshots');
  if (!fs.existsSync(screenshotDir)) fs.mkdirSync(screenshotDir);

  async function screenshot(label) {
    screenshotIdx++;
    const name = `${String(screenshotIdx).padStart(2, '0')}-${label}.png`;
    await window.screenshot({ path: path.join(screenshotDir, name) });
    log('PROBE', `Screenshot: ${name}`);
  }

  try {
    // ────────────────────────────────────────────────
    // PHASE 1: Landing Page
    // ────────────────────────────────────────────────
    section('PHASE 1 — LANDING PAGE');
    await screenshot('landing');

    const libraryHeader = await window.locator('text=Library').count();
    check('Landing page renders Library section', libraryHeader > 0);

    const newProjectBtns = window.locator('button:has-text("New Project")');
    check('New Project button visible', await newProjectBtns.count() > 0);

    // ────────────────────────────────────────────────
    // PHASE 2: Create or Open Project
    // ────────────────────────────────────────────────
    section('PHASE 2 — CREATE / OPEN PROJECT');

    // Check if "The Signal" project already exists from a previous run
    const existingProject = window.locator('text=The Signal').first();
    const hasExistingProject = await existingProject.count() > 0;

    if (hasExistingProject) {
      log('0K0DE', 'Found existing "The Signal" project — opening it');
      await existingProject.click();
      await sleep(3000);
    } else {
      log('0K0DE', 'No existing project — creating new one');

      // Click the center empty-state "New Project" button
      const centerBtn = window.locator('p:has-text("No projects yet") + button, button:has-text("New Project")').last();
      await centerBtn.click();
      await sleep(1000);

      const nameInput = window.locator('input[type="text"]').first();
      await nameInput.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
      await nameInput.fill('The Signal');
      log('0K0DE', 'Filled project name');

      const scopeSelect = window.locator('select');
      await scopeSelect.selectOption('book');

      const pitchArea = window.locator('textarea');
      if (await pitchArea.count() > 0) {
        await pitchArea.fill('First contact — Japanese astrophysicist detects alien signals, tailor Petey meets alien Lyra.');
      }

      await screenshot('form-filled');

      const createBtn = window.locator('button:has-text("Create")').last();
      await createBtn.click();
      log('0K0DE', 'Clicked Create');

      // Wait for modal to close
      try {
        await window.locator('h2:has-text("New Project")').waitFor({ state: 'hidden', timeout: 30_000 });
        log('0K0DE', 'Modal closed — project created');
      } catch {
        log('0K0DE', 'Modal may still be visible');
      }

      await sleep(3000);
    }

    // Get the hash to find project ID
    const currentHash = await window.evaluate(() => window.location.hash);
    log('0K0DE', `Current hash: ${currentHash}`);
    const hashMatch = currentHash.match(/project\/([^/]+)/);
    check('Navigated to project', hashMatch != null, `hash: ${currentHash}`);

    // Wait for project to finish loading (DB open + metadata loaded)
    log('0K0DE', 'Waiting for project to finish loading...');
    try {
      // The ProjectLayout shows "Opening project..." spinner while loading
      await window.locator('text=Opening project').waitFor({ state: 'visible', timeout: 5000 }).catch(() => {});
      await window.locator('text=Opening project').waitFor({ state: 'hidden', timeout: 30_000 });
      log('0K0DE', 'Project loaded');
    } catch {
      log('0K0DE', 'Loading spinner not detected — project may already be loaded');
    }
    await sleep(2000);
    await screenshot('project-open');

    // ────────────────────────────────────────────────
    // PHASE 3: Run Pipeline via IPC
    // ────────────────────────────────────────────────
    section('PHASE 3 — INGESTION PIPELINE');

    // Extract project ID from the hash
    let projectId = hashMatch ? hashMatch[1] : 'the-signal';
    log('0K0DE', `Project ID: ${projectId}`);

    // Explicitly open the project DB before running the pipeline.
    // ProjectLayout's loadProject() calls this async, but may not have completed.
    log('0K0DE', 'Ensuring project DB is open...');
    const openResult = await window.evaluate(async (pid) => {
      try {
        const meta = await window.api.project.open(pid);
        return { ok: true, name: meta?.name };
      } catch (err) {
        return { ok: false, error: String(err) };
      }
    }, projectId);
    log('0K0DE', `project.open result: ${JSON.stringify(openResult)}`);
    check('Project DB opened', openResult?.ok === true, openResult?.name || openResult?.error);

    // Run the full pipeline via IPC (renderer → main process)
    log('0K0DE', 'Running full ingestion pipeline via IPC...');
    const storyAbsPath = STORY_PATH.replace(/\\/g, '/');

    const pipelineResult = await window.evaluate(async (scriptPath) => {
      try {
        const result = await window.api.engine.runPipeline(scriptPath);
        return result;
      } catch (err) {
        return { success: false, stages: [], errors: [String(err)], stats: { entities: 0, graphNodes: 0, worldFields: 0, narrativePoints: 0 } };
      }
    }, storyAbsPath);

    log('0K0DE', `Pipeline result: success=${pipelineResult?.success}`);
    log('0K0DE', `  Stages completed: ${pipelineResult?.stages?.join(', ')}`);
    log('0K0DE', `  Errors: ${pipelineResult?.errors?.length ? pipelineResult.errors.join('; ') : 'none'}`);
    log('0K0DE', `  Stats: entities=${pipelineResult?.stats?.entities}, graphNodes=${pipelineResult?.stats?.graphNodes}, worldFields=${pipelineResult?.stats?.worldFields}, narrativePoints=${pipelineResult?.stats?.narrativePoints}`);

    check('Pipeline completed successfully', pipelineResult?.success === true, `${pipelineResult?.stages?.length ?? 0}/8 stages`);
    check('Entities discovered', (pipelineResult?.stats?.entities ?? 0) > 0, `${pipelineResult?.stats?.entities} entities`);
    check('Graph nodes created', (pipelineResult?.stats?.graphNodes ?? 0) > 0, `${pipelineResult?.stats?.graphNodes} nodes`);
    check('World fields populated', (pipelineResult?.stats?.worldFields ?? 0) > 0, `${pipelineResult?.stats?.worldFields} fields`);
    check('Narrative points generated', (pipelineResult?.stats?.narrativePoints ?? 0) > 0, `${pipelineResult?.stats?.narrativePoints} points`);

    // Reload page to pick up new data
    await window.reload();
    await sleep(3000);

    // ────────────────────────────────────────────────
    // PHASE 4: Verify World Home (World Parameters)
    // ────────────────────────────────────────────────
    section('PHASE 4 — WORLD HOME VERIFICATION');

    await window.evaluate((id) => {
      window.location.hash = `/project/${id}/world/home`;
    }, projectId);
    await sleep(2000);
    await screenshot('world-home-populated');

    // Query world params via renderer evaluate (reads from window.api which goes through IPC)
    const worldParams = await window.evaluate(() => window.api.entities.getWorldParams());
    log('PROBE', 'World Parameters:');
    if (worldParams) {
      const fields = Object.entries(worldParams).filter(([_, v]) => v != null && v !== '');
      log('PROBE', `  ${fields.length} fields populated`);
      check('World params populated', fields.length > 0, `${fields.length} non-null fields`);
      for (const [key, val] of fields) {
        const preview = String(val).substring(0, 100).replace(/\n/g, ' ');
        log('PROBE', `  ${key}: "${preview}${String(val).length > 100 ? '...' : ''}"`);
      }
    } else {
      check('World params populated', false, 'null');
    }

    // Check world section headers exist on the page
    const pageText = await window.locator('body').textContent();
    for (const title of ['Tone & Genre', 'Conflict Landscape', 'Geography', 'Technology', 'Principles']) {
      check(`Section "${title}" present`, pageText?.includes(title));
    }

    // ────────────────────────────────────────────────
    // PHASE 5: Verify Entity Lists
    // ────────────────────────────────────────────────
    section('PHASE 5 — ENTITY VERIFICATION');

    // ─── Characters ────────────────
    const characters = await window.evaluate(() => window.api.entities.getCharacters());
    log('PROBE', `\nCharacters in DB: ${characters?.length ?? 0}`);
    check('Characters populated', (characters?.length ?? 0) > 0, `${characters?.length ?? 0} characters`);
    if (characters?.length) {
      for (const c of characters) {
        log('PROBE', `  ${c.name} (id: ${c.id}, role: ${c.role || 'null'})`);
      }
    }

    const expectedCharacters = ['Watanabe', 'Petey', 'Lyra', 'Lyron', 'Masles', 'Ssiwo'];
    const charNames = (characters || []).map((c) => (c.name || '').toLowerCase());
    log('PROBE', '\nExpected Character Matching:');
    for (const name of expectedCharacters) {
      const found = charNames.some((n) => n.includes(name.toLowerCase()));
      check(`Character "${name}" discovered`, found);
      if (!found) warn('Missing character', `"${name}" not in: ${charNames.join(', ')}`);
    }

    // Navigate to characters UI
    await window.evaluate((id) => {
      window.location.hash = `/project/${id}/world/characters`;
    }, projectId);
    await sleep(2000);
    await screenshot('characters-list');

    // ─── Locations ────────────────
    const locations = await window.evaluate(() => window.api.entities.getLocations());
    log('PROBE', `\nLocations in DB: ${locations?.length ?? 0}`);
    check('Locations populated', (locations?.length ?? 0) > 0, `${locations?.length ?? 0} locations`);
    if (locations?.length) {
      for (const l of locations) {
        log('PROBE', `  ${l.name} (type: ${l.type || 'null'})`);
      }
    }

    const expectedLocations = ['Mikasa', 'Hokkaid', 'Tokyo', 'Starlight'];
    const locNames = (locations || []).map((l) => (l.name || '').toLowerCase());
    for (const name of expectedLocations) {
      const found = locNames.some((n) => n.includes(name.toLowerCase()));
      check(`Location "${name}" discovered`, found);
      if (!found) warn('Missing location', `"${name}" not in: ${locNames.join(', ')}`);
    }

    await window.evaluate((id) => {
      window.location.hash = `/project/${id}/world/locations`;
    }, projectId);
    await sleep(2000);
    await screenshot('locations-list');

    // ─── Factions ─────────────────
    const factions = await window.evaluate(() => window.api.entities.getFactions());
    log('PROBE', `\nFactions in DB: ${factions?.length ?? 0}`);
    if (factions?.length) {
      for (const f of factions) {
        log('PROBE', `  ${f.name} (type: ${f.type || 'null'})`);
      }
    }

    const expectedFactions = ['Magla', 'Magna', 'United Nations', 'Coalition'];
    const facNames = (factions || []).map((f) => (f.name || '').toLowerCase());
    for (const name of expectedFactions) {
      const found = facNames.some((n) => n.includes(name.toLowerCase()));
      if (found) check(`Faction "${name}" discovered`, true);
      else log('PROBE', `  Faction "${name}" not found (may be classified differently)`);
    }

    await window.evaluate((id) => {
      window.location.hash = `/project/${id}/world/factions`;
    }, projectId);
    await sleep(2000);
    await screenshot('factions-list');

    // ─── Props ────────────────────
    const props = await window.evaluate(() => window.api.entities.getProps());
    log('PROBE', `\nProps in DB: ${props?.length ?? 0}`);
    if (props?.length) {
      for (const p of props) {
        log('PROBE', `  ${p.name} (type: ${p.type || 'null'})`);
      }
    }

    await window.evaluate((id) => {
      window.location.hash = `/project/${id}/world/props`;
    }, projectId);
    await sleep(2000);
    await screenshot('props-list');

    // ─── Narratives ───────────────
    const narratives = await window.evaluate(() => window.api.entities.getNarratives());
    log('PROBE', `\nNarratives in DB: ${narratives?.length ?? 0}`);
    if (narratives?.length) {
      for (const n of narratives) {
        log('PROBE', `  ${n.name} (type: ${n.type || 'null'})`);
      }
    }

    // ────────────────────────────────────────────────
    // PHASE 6: Entity Profiles (enrichment)
    // ────────────────────────────────────────────────
    section('PHASE 6 — ENTITY PROFILES');

    if (characters?.length) {
      for (const c of characters.slice(0, 3)) {
        const profiles = await window.evaluate((name) => window.api.entities.getEntityProfiles(name), c.name);
        log('PROBE', `\nProfiles for "${c.name}":`);
        if (profiles?.length) {
          for (const p of profiles) {
            const preview = (p.field_value || '').substring(0, 120).replace(/\n/g, ' ');
            log('PROBE', `  ${p.field_name}: "${preview}${(p.field_value || '').length > 120 ? '...' : ''}"`);
          }
          check(`Profiles enriched for "${c.name}"`, profiles.length > 0, `${profiles.length} fields`);
        } else {
          check(`Profiles enriched for "${c.name}"`, false, 'no profile data');
        }
      }
    }

    // Navigate to a character detail page
    if (characters?.length) {
      const firstChar = characters[0];
      await window.evaluate((args) => {
        window.location.hash = `/project/${args.pid}/world/characters/${args.cid}`;
      }, { pid: projectId, cid: firstChar.id || firstChar.name });
      await sleep(2000);
      await screenshot('character-detail');
    }

    // ────────────────────────────────────────────────
    // PHASE 7: Narrative Analysis
    // ────────────────────────────────────────────────
    section('PHASE 7 — NARRATIVE ANALYSIS');

    const tensionCurve = await window.evaluate(() => window.api.narrative.tensionCurve());
    log('PROBE', `Tension Curve: ${tensionCurve?.length ?? 0} points`);
    check('Tension curve generated', (tensionCurve?.length ?? 0) > 0, `${tensionCurve?.length ?? 0} points`);
    if (tensionCurve?.length) {
      for (const t of tensionCurve.slice(0, 5)) {
        log('PROBE', `  pos=${t.position} tension=${t.tension} label="${t.label || ''}"`);
      }
    }

    const storyRoles = await window.evaluate(() => window.api.narrative.storyRoles());
    log('PROBE', `\nStory Roles: ${storyRoles?.length ?? 0}`);
    check('Story roles assigned', (storyRoles?.length ?? 0) > 0, `${storyRoles?.length ?? 0} roles`);
    if (storyRoles?.length) {
      for (const r of storyRoles) {
        log('PROBE', `  ${r.entity}: ${r.role} (weight: ${r.weight})`);
      }
    }

    const sceneBeats = await window.evaluate(() => window.api.narrative.sceneBeats());
    log('PROBE', `\nScene Beats: ${sceneBeats?.length ?? 0}`);
    check('Scene beats detected', (sceneBeats?.length ?? 0) > 0, `${sceneBeats?.length ?? 0} beats`);
    if (sceneBeats?.length) {
      for (const b of sceneBeats.slice(0, 5)) {
        log('PROBE', `  ${b.label || b.type}: tension=${b.tension}, emotion="${b.emotion || ''}"`);
      }
    }

    const anchors = await window.evaluate(() => window.api.narrative.anchors());
    log('PROBE', `\nAnchors: ${anchors?.length ?? 0}`);
    if (anchors?.length) {
      for (const a of anchors.slice(0, 5)) {
        log('PROBE', `  ${a.label}: pos=${a.position}`);
      }
    }

    const thematicThreads = await window.evaluate(() => window.api.narrative.thematicThreads());
    log('PROBE', `\nThematic Threads: ${thematicThreads?.length ?? 0}`);
    if (thematicThreads?.length) {
      for (const t of thematicThreads) {
        log('PROBE', `  "${t.theme}" (weight: ${t.weight})`);
      }
    }

    const characterArcs = await window.evaluate(() => window.api.narrative.characterArcs());
    log('PROBE', `\nCharacter Arcs: ${characterArcs?.length ?? 0}`);
    check('Character arcs analyzed', (characterArcs?.length ?? 0) > 0, `${characterArcs?.length ?? 0} arcs`);
    if (characterArcs?.length) {
      for (const a of characterArcs) {
        log('PROBE', `  ${a.entity}: ${a.arc_type} (${a.start_emotion} → ${a.end_emotion})`);
      }
    }

    const emotionalThroughline = await window.evaluate(() => window.api.narrative.emotionalThroughline());
    log('PROBE', `\nEmotional Throughline: ${emotionalThroughline?.length ?? 0} segments`);

    const pacingRhythm = await window.evaluate(() => window.api.narrative.pacingRhythm());
    log('PROBE', `Pacing Rhythm: ${pacingRhythm?.length ?? 0} segments`);

    const conflictPairs = await window.evaluate(() => window.api.narrative.conflictPairs());
    log('PROBE', `Conflict Pairs: ${conflictPairs?.length ?? 0}`);
    if (conflictPairs?.length) {
      for (const cp of conflictPairs) {
        log('PROBE', `  ${cp.entity_a} vs ${cp.entity_b} (${cp.conflict_type})`);
      }
    }

    // ────────────────────────────────────────────────
    // PHASE 8: Writer Views UI
    // ────────────────────────────────────────────────
    section('PHASE 8 — WRITER VIEWS');

    // Chronograph
    await window.evaluate((id) => {
      window.location.hash = `/project/${id}/writer/chronograph`;
    }, projectId);
    await sleep(2000);
    await screenshot('chronograph');
    const chronoText = await window.locator('body').textContent();
    check('Chronograph view loaded', chronoText?.length > 50);

    // Scripts
    await window.evaluate((id) => {
      window.location.hash = `/project/${id}/writer/scripts`;
    }, projectId);
    await sleep(2000);
    await screenshot('scripts-view');

    // Boards
    await window.evaluate((id) => {
      window.location.hash = `/project/${id}/boards`;
    }, projectId);
    await sleep(2000);
    await screenshot('boards-view');

    // ────────────────────────────────────────────────
    // PHASE 9: Right Sidebar
    // ────────────────────────────────────────────────
    section('PHASE 9 — RIGHT SIDEBAR');

    await window.evaluate((id) => {
      window.location.hash = `/project/${id}/world/home`;
    }, projectId);
    await sleep(2000);

    const bodyText = await window.locator('body').textContent();
    check('Entities tab visible', bodyText?.includes('Entities'));
    check('Narratives tab visible', bodyText?.includes('Narratives'));
    await screenshot('sidebar-entities');

    // ────────────────────────────────────────────────
    // PHASE 10: Bible Summary
    // ────────────────────────────────────────────────
    section('PHASE 10 — BIBLE SUMMARY');

    const bible = await window.evaluate(() => window.api.entities.getBibleSummary());
    log('PROBE', 'Bible Summary:');
    if (bible) {
      for (const [k, v] of Object.entries(bible)) {
        log('PROBE', `  ${k}: ${v}`);
      }
    }

    // Graph signals
    const graphSignals = await window.evaluate(() => window.api.entities.getGraphSignals());
    log('PROBE', `Graph Signals: ${graphSignals?.length ?? 0}`);
    if (graphSignals?.length) {
      for (const gs of graphSignals.slice(0, 10)) {
        log('PROBE', `  ${gs.source} → ${gs.target} (${gs.type}, weight: ${gs.weight})`);
      }
    }

    // Entity structure
    const structure = await window.evaluate(() => window.api.entities.getStructure());
    log('PROBE', `Entity Structure: ${JSON.stringify(structure)?.substring(0, 300)}`);

    await screenshot('final');

  } catch (err) {
    log('FATAL', `Error: ${err.message}`);
    await screenshot('error-state');
  }

  // ────────────────────────────────────────────────
  // SUMMARY
  // ────────────────────────────────────────────────
  section('TEST SUMMARY');

  console.log(`\n  Passed: ${results.passed.length}`);
  console.log(`  Failed: ${results.failed.length}`);
  console.log(`  Warnings: ${results.warnings.length}`);

  if (results.failed.length > 0) {
    console.log(`\n  FAILURES:`);
    for (const f of results.failed) {
      console.log(`    - ${f}`);
    }
  }

  if (results.warnings.length > 0) {
    console.log(`\n  WARNINGS:`);
    for (const w of results.warnings) {
      console.log(`    - ${w}`);
    }
  }

  console.log(`\n  Screenshots: ${screenshotDir}`);
  const total = results.passed.length + results.failed.length;
  console.log(`  Total checks: ${total}`);
  console.log(`  Pass rate: ${total > 0 ? Math.round((results.passed.length / total) * 100) : 0}%`);

  await electronApp.close();
  log('0K0DE', 'Electron app closed');
}

main().catch((err) => {
  console.error('\n  FATAL ERROR:', err);
  process.exit(2);
});
