#!/usr/bin/env node
import 'dotenv/config';
import { Command } from 'commander';
import { resolve, basename } from 'path';
import { writeFileSync, readFileSync, mkdirSync } from 'fs';

const program = new Command();

program
  .name('lucidlines')
  .description('LucidLines AI Context Engine POC — 7-phase trickle-down extraction')
  .version('0.1.0');

program
  .command('ingest <file>')
  .description('Parse a script file (MD, TXT, or PDF) into segments')
  .option('-o, --output <path>', 'Output directory', './output')
  .action(async (file, opts) => {
    const { parseScript } = await import('./ingestion/parser.js');
    const { chunkSegments, chunkSummary } = await import('./ingestion/chunker.js');

    const filePath = resolve(file);
    console.log(`\nIngesting: ${filePath}`);

    const result = await parseScript(filePath);
    console.log(`Format: ${result.format}`);
    console.log(`Segments: ${result.segments.length}`);
    console.log(`Total chars: ${result.totalChars.toLocaleString()}`);
    console.log(`Estimated tokens: ~${result.totalEstimatedTokens.toLocaleString()}`);

    const chunks = chunkSegments(result.segments);
    console.log(`\n${chunkSummary(chunks)}`);

    // Save segments to output
    mkdirSync(resolve(opts.output), { recursive: true });
    const outPath = resolve(opts.output, 'segments.json');
    writeFileSync(outPath, JSON.stringify(result.segments, null, 2));
    console.log(`\nSegments saved to: ${outPath}`);
  });

program
  .command('extract <file>')
  .description('Run concurrent field-level extraction into SQLite database')
  .option('-o, --output <path>', 'Output directory', './output')
  .option('-n, --name <name>', 'Project name')
  .action(async (file, opts) => {
    const { parseScript } = await import('./ingestion/parser.js');
    const { combineSegments } = await import('./ingestion/chunker.js');
    const { initDatabase, getBibleSummary } = await import('./context/db.js');
    const { runDbPipeline } = await import('./extraction/db-pipeline.js');

    const filePath = resolve(file);
    const projectName = opts.name ?? basename(file, '.md').replace(/[-_]/g, ' ');
    console.log(`\nExtracting from: ${filePath}`);

    // Parse
    const result = await parseScript(filePath);
    console.log(`Parsed: ${result.segments.length} segments | ~${result.totalEstimatedTokens.toLocaleString()} tokens`);

    // Combine segments into single text
    const scriptText = combineSegments(result.segments);

    // Init SQLite database
    mkdirSync(resolve(opts.output), { recursive: true });
    const dbPath = resolve(opts.output, `${projectName.replace(/\s+/g, '-').toLowerCase()}.db`);
    const db = initDatabase(dbPath);
    console.log(`Database: ${dbPath}`);

    // Run concurrent pipeline
    console.log(`\nRunning concurrent field-level extraction...`);
    await runDbPipeline(db, scriptText, projectName, file);

    // Summary
    const summary = getBibleSummary(db);
    console.log(`\nDatabase saved: ${dbPath}`);
    console.log(`  Total tokens: ${summary.totalTokens.toLocaleString()}`);
    console.log(`  Duration: ${(summary.totalDurationMs / 1000).toFixed(1)}s`);

    db.close();
  });

program
  .command('judge <dbFile>')
  .description('Judge an extracted World Bible database against its source script')
  .action(async (dbFile) => {
    const { chatJSON } = await import('./api/grok.js');
    const Database = (await import('better-sqlite3')).default;
    const {
      getProject, getWorldParams, getAllCharacters, getAllLocations,
      getAllFactions, getAllProps, getAllNarratives, getBibleSummary,
    } = await import('./context/db.js');

    const dbPath = resolve(dbFile);
    const db = new Database(dbPath, { readonly: true });

    const project = getProject(db) as { name: string; source_file: string } | undefined;
    console.log(`\nJudging: ${dbPath}`);
    console.log(`Source: ${project?.source_file ?? 'unknown'}`);

    const summary = getBibleSummary(db);
    const chars = getAllCharacters(db) as Array<{ name: string }>;
    const locs = getAllLocations(db) as Array<{ name: string }>;
    const worldParams = getWorldParams(db);

    const judgeSummary = {
      characters: summary.characters,
      locations: summary.locations,
      factions: summary.factions,
      props: summary.props,
      narratives: summary.narratives,
      worldParams: worldParams ? 'present' : 'missing',
      characterNames: chars.map((c) => c.name),
      locationNames: locs.map((l) => l.name),
    };

    // Build a text representation of the database for judging
    const allChars = getAllCharacters(db);
    const allFacs = getAllFactions(db);
    const allProps = getAllProps(db);
    const allNars = getAllNarratives(db);
    const dbDump = JSON.stringify({ worldParams, characters: allChars, locations: locs, factions: allFacs, props: allProps, narratives: allNars }, null, 2).slice(0, 50000);

    const { data, usage } = await chatJSON<{
      verdict: 'pass' | 'fail';
      score: number;
      strengths: string[];
      weaknesses: string[];
      missingEntities: string[];
      hallucinations: string[];
    }>(
      `You are a script analysis judge. You are given a World Bible (structured data extracted from a script) and must evaluate its quality.
Score from 0-100. Verdict: pass (>=60) or fail (<60).
Check for: completeness (all characters/locations captured?), accuracy (does it match the script?), hallucinations (invented content not in script?), consistency (do character traits match world rules?).
Output JSON: { verdict, score, strengths, weaknesses, missingEntities, hallucinations }`,
      `World Bible summary:\n${JSON.stringify(judgeSummary, null, 2)}\n\nFull data:\n${dbDump}`,
      { maxTokens: 2048 }
    );

    console.log(`\n========================================`);
    console.log(`VERDICT: ${(data as { verdict: string }).verdict.toUpperCase()} (${(data as { score: number }).score}/100)`);
    console.log(`\nStrengths:`);
    for (const s of (data as { strengths: string[] }).strengths) console.log(`  + ${s}`);
    console.log(`\nWeaknesses:`);
    for (const w of (data as { weaknesses: string[] }).weaknesses) console.log(`  - ${w}`);
    if ((data as { missingEntities: string[] }).missingEntities.length > 0) {
      console.log(`\nMissing entities:`);
      for (const m of (data as { missingEntities: string[] }).missingEntities) console.log(`  ? ${m}`);
    }
    if ((data as { hallucinations: string[] }).hallucinations.length > 0) {
      console.log(`\nHallucinations:`);
      for (const h of (data as { hallucinations: string[] }).hallucinations) console.log(`  ! ${h}`);
    }
    console.log(`\nTokens used: ${usage.totalTokens}`);
    console.log(`========================================`);
    db.close();
  });

program
  .command('browse <dbFile>')
  .description('Browse a World Bible database — list all entities and counts')
  .action(async (dbFile) => {
    const Database = (await import('better-sqlite3')).default;
    const {
      getProject, getWorldParams, getAllCharacters, getAllLocations,
      getAllFactions, getAllProps, getAllNarratives, getAllStructure,
      getBibleSummary, getExtractionLog,
      getAllCharacterRelationships, getAllFactionRelationships,
      getEntityMentions, getCoOccurrences,
    } = await import('./context/db.js');

    const dbPath = resolve(dbFile);
    const db = new Database(dbPath, { readonly: true });

    const project = getProject(db) as { name: string; source_file: string } | undefined;
    const summary = getBibleSummary(db);

    console.log(`\n========================================`);
    console.log(`Project: ${project?.name ?? 'Unknown'}`);
    console.log(`Source: ${project?.source_file ?? 'Unknown'}`);
    console.log(`========================================`);

    console.log(`\n  Characters: ${summary.characters}`);
    const chars = getAllCharacters(db) as Array<{ name: string; role: string }>;
    for (const c of chars) console.log(`    - ${c.name} (${c.role ?? 'unknown role'})`);

    console.log(`\n  Locations: ${summary.locations}`);
    const locs = getAllLocations(db) as Array<{ name: string; type: string }>;
    for (const l of locs) console.log(`    - ${l.name} (${l.type ?? ''})`);

    console.log(`\n  Factions: ${summary.factions}`);
    const facs = getAllFactions(db) as Array<{ name: string; type: string }>;
    for (const f of facs) console.log(`    - ${f.name} (${f.type ?? ''})`);

    console.log(`\n  Props: ${summary.props}`);
    const props = getAllProps(db) as Array<{ name: string; type: string }>;
    for (const p of props) console.log(`    - ${p.name} (${p.type ?? ''})`);

    console.log(`\n  Narratives: ${summary.narratives}`);
    const nars = getAllNarratives(db) as Array<{ name: string; type: string; status: string }>;
    for (const n of nars) console.log(`    - ${n.name} (${n.type ?? ''}, ${n.status ?? ''})`);

    console.log(`\n  Structure: ${summary.structure}`);
    const structs = getAllStructure(db) as Array<{ type: string; title: string }>;
    for (const s of structs) console.log(`    - [${s.type}] ${s.title}`);

    // Relationships
    const charRels = getAllCharacterRelationships(db) as Array<{ character_id: string; target_name: string; relationship_type: string; description: string }>;
    if (charRels.length > 0) {
      console.log(`\n  Character Relationships: ${charRels.length}`);
      for (const r of charRels) console.log(`    - ${r.character_id} → ${r.target_name} (${r.relationship_type})`);
    }

    const facRels = getAllFactionRelationships(db) as Array<{ faction_id: string; target_name: string; relationship_type: string; description: string }>;
    if (facRels.length > 0) {
      console.log(`\n  Faction Relationships: ${facRels.length}`);
      for (const r of facRels) console.log(`    - ${r.faction_id} → ${r.target_name} (${r.relationship_type})`);
    }

    // Graph data
    const mentions = getEntityMentions(db) as Array<{ entity_name: string; entity_type: string; mention_count: number; grab_count: number; importance_score: number }>;
    if (mentions.length > 0) {
      console.log(`\n  Entity Importance (top 15):`);
      for (const m of mentions.slice(0, 15)) {
        console.log(`    - ${m.entity_name} [${m.entity_type}] mentions=${m.mention_count} grabs=${m.grab_count} importance=${m.importance_score.toFixed(2)}`);
      }
    }

    const coOccs = getCoOccurrences(db) as Array<{ entity_a: string; entity_b: string; co_occurrence_count: number }>;
    if (coOccs.length > 0) {
      console.log(`\n  Top Co-occurrences (top 15):`);
      for (const c of coOccs.slice(0, 15)) {
        console.log(`    - ${c.entity_a} ↔ ${c.entity_b} (${c.co_occurrence_count}x)`);
      }
    }

    console.log(`\n  Summary:`);
    console.log(`    Char relationships: ${summary.characterRelationships}`);
    console.log(`    Faction relationships: ${summary.factionRelationships}`);
    console.log(`    Co-occurrences: ${summary.coOccurrences}`);
    console.log(`    Total tokens: ${summary.totalTokens.toLocaleString()}`);
    console.log(`    Total duration: ${(summary.totalDurationMs / 1000).toFixed(1)}s`);

    // Extraction log
    const log = getExtractionLog(db) as Array<{ phase: string; entity_count: number; tokens_used: number; duration_ms: number }>;
    if (log.length > 0) {
      console.log(`\n  Extraction Log:`);
      for (const entry of log) {
        console.log(`    ${entry.phase}: ${entry.entity_count} entities | ${entry.tokens_used} tokens | ${(entry.duration_ms / 1000).toFixed(1)}s`);
      }
    }

    console.log(`========================================`);
    db.close();
  });

program
  .command('graph <dbFile> <scriptFile>')
  .description('Run P0 story graph analysis — PageRank, centrality, communities, temporal, dialogue')
  .action(async (dbFile, scriptFile) => {
    const Database = (await import('better-sqlite3')).default;
    const {
      insertGraphSignal, insertTemporalPosition, insertSceneCopresence,
      insertDialogueStat, insertDialogueEdge,
    } = await import('./context/db.js');
    const { buildGraphFromDb } = await import('./graph/builder.js');
    const { rankedPageRank } = await import('./graph/pagerank.js');
    const { computeBetweenness, computeDegreeCentrality } = await import('./graph/centrality.js');
    const { detectCommunities, getCommunityList } = await import('./graph/community.js');
    const { computeTemporalPositions, buildSegmentBoundaries } = await import('./graph/temporal.js');
    const { computeSceneCopresence, getSceneSummaries } = await import('./graph/scene-presence.js');
    const { computeImportance } = await import('./graph/importance.js');
    const { parseDialogue, buildDialogueEdges, buildDialogueStats } = await import('./wash/dialogue-parser.js');

    const dbPath = resolve(dbFile);
    const db = new Database(dbPath);

    // Ensure graph tables exist (for DBs created before this feature)
    db.exec(`
      CREATE TABLE IF NOT EXISTS graph_signals (
        id INTEGER PRIMARY KEY AUTOINCREMENT, entity_id TEXT, entity_name TEXT,
        pagerank REAL DEFAULT 0, betweenness REAL DEFAULT 0, degree_centrality REAL DEFAULT 0,
        community_id TEXT, importance_composite REAL DEFAULT 0
      );
      CREATE TABLE IF NOT EXISTS temporal_positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, entity_id TEXT, entity_name TEXT, entity_type TEXT,
        first_offset INTEGER, last_offset INTEGER, peak_offset INTEGER, presence_ratio REAL DEFAULT 0,
        first_segment TEXT, peak_segment TEXT, last_segment TEXT
      );
      CREATE TABLE IF NOT EXISTS scene_copresence (
        id INTEGER PRIMARY KEY AUTOINCREMENT, structure_id TEXT, structure_title TEXT,
        entity_id TEXT, entity_name TEXT, entity_type TEXT, mention_count INTEGER DEFAULT 0
      );
      CREATE TABLE IF NOT EXISTS dialogue_stats (
        id INTEGER PRIMARY KEY AUTOINCREMENT, entity_name TEXT,
        line_count INTEGER DEFAULT 0, word_count INTEGER DEFAULT 0,
        unique_addressees INTEGER DEFAULT 0, addressee_list TEXT
      );
      CREATE TABLE IF NOT EXISTS dialogue_edges (
        id INTEGER PRIMARY KEY AUTOINCREMENT, speaker TEXT, addressee TEXT,
        exchange_count INTEGER DEFAULT 1, sample_context TEXT
      );
    `);

    // Clear previous graph data
    db.exec('DELETE FROM graph_signals');
    db.exec('DELETE FROM temporal_positions');
    db.exec('DELETE FROM scene_copresence');
    db.exec('DELETE FROM dialogue_stats');
    db.exec('DELETE FROM dialogue_edges');

    // Load script text
    const scriptText = readFileSync(resolve(scriptFile), 'utf-8');
    const scriptLength = scriptText.length;

    console.log(`\nSTORY GRAPH ANALYSIS`);
    console.log(`${'='.repeat(60)}\n`);

    // ─── 1. Build graph from existing DB data ────────────────
    const graph = buildGraphFromDb(db);
    console.log(`Graph loaded: ${graph.nodes.size} nodes, ${graph.edges.length} edges\n`);

    // ─── 2. PageRank ─────────────────────────────────────────
    const prRanked = rankedPageRank(graph);
    console.log(`STRUCTURAL IMPORTANCE (PageRank)`);
    for (let i = 0; i < Math.min(15, prRanked.length); i++) {
      const r = prRanked[i];
      const bar = '\u2588'.repeat(Math.round(r.score * 200));
      console.log(`  ${String(i + 1).padStart(2)}. ${r.name.padEnd(25)} ${r.score.toFixed(4)}  ${bar}`);
    }
    console.log();

    // ─── 3. Betweenness Centrality ───────────────────────────
    const betweenness = computeBetweenness(graph);
    const betRanked = Array.from(betweenness.entries())
      .map(([name, score]) => ({ name, score }))
      .sort((a, b) => b.score - a.score);

    console.log(`BRIDGE CHARACTERS (Betweenness Centrality)`);
    for (let i = 0; i < Math.min(10, betRanked.length); i++) {
      const r = betRanked[i];
      if (r.score < 0.001) break;
      console.log(`  ${String(i + 1).padStart(2)}. ${r.name.padEnd(25)} ${r.score.toFixed(4)}`);
    }
    console.log();

    // ─── 4. Degree Centrality ────────────────────────────────
    const degreeCentrality = computeDegreeCentrality(graph);

    // ─── 5. Community Detection ──────────────────────────────
    const communityLabels = detectCommunities(graph);
    const communities = getCommunityList(communityLabels);

    console.log(`COMMUNITIES (auto-detected: ${communities.length} clusters)`);
    for (let i = 0; i < communities.length; i++) {
      const c = communities[i];
      if (c.size < 2) continue; // skip singletons
      const label = String.fromCharCode(65 + i); // A, B, C...
      console.log(`  Cluster ${label} (${c.size}): ${c.members.join(', ')}`);
    }
    console.log();

    // ─── 6. Temporal Positioning ─────────────────────────────
    const structures = db.prepare('SELECT id, title, idx FROM structure ORDER BY idx').all() as Array<{ id: string; title: string; idx: number }>;
    const segBoundaries = buildSegmentBoundaries(scriptText, structures);

    const entityList = (db.prepare('SELECT entity_id, entity_name, entity_type FROM entity_mentions').all() as Array<{
      entity_id: string; entity_name: string; entity_type: string;
    }>).map((e) => ({ id: e.entity_id, name: e.entity_name, type: e.entity_type }));

    const temporal = computeTemporalPositions(scriptText, entityList, segBoundaries);

    // Store temporal positions
    for (const t of temporal) {
      insertTemporalPosition(db, t.entityId, t.entityName, t.entityType,
        t.firstOffset, t.lastOffset, t.peakOffset, t.presenceRatio,
        t.firstSegment, t.peakSegment, t.lastSegment);
    }

    console.log(`TIMELINE`);
    const timelineChars = temporal
      .filter((t) => t.entityType === 'character' && t.firstOffset >= 0)
      .sort((a, b) => a.firstOffset - b.firstOffset);

    // Draw timeline bars
    const barWidth = 50;
    console.log(`  ${''.padEnd(22)} 0%${''.padEnd(barWidth / 2 - 5)}50%${''.padEnd(barWidth / 2 - 5)}100%`);
    for (const t of timelineChars) {
      const startPct = t.firstOffset / scriptLength;
      const endPct = t.lastOffset / scriptLength;
      const peakPct = t.peakOffset / scriptLength;

      const startCol = Math.round(startPct * barWidth);
      const endCol = Math.round(endPct * barWidth);
      const peakCol = Math.round(peakPct * barWidth);

      let bar = '';
      for (let i = 0; i < barWidth; i++) {
        if (i === peakCol) bar += '\u2593'; // peak marker
        else if (i >= startCol && i <= endCol) bar += '\u2591';
        else bar += ' ';
      }

      console.log(`  ${t.entityName.padEnd(22)} ${bar}  span=${(t.presenceRatio * 100).toFixed(0)}%`);
    }
    console.log();

    // ─── 7. Scene Co-presence ────────────────────────────────
    const copresence = computeSceneCopresence(scriptText, entityList, segBoundaries);
    const sceneSummaries = getSceneSummaries(copresence);

    // Store co-presence
    for (const cp of copresence) {
      insertSceneCopresence(db, cp.structureId, cp.structureTitle,
        cp.entityId, cp.entityName, cp.entityType, cp.mentionCount);
    }

    console.log(`SCENE CO-PRESENCE`);
    for (const scene of sceneSummaries) {
      const charEntities = scene.entities
        .filter((e) => e.type === 'character')
        .slice(0, 6);
      if (charEntities.length === 0) continue;
      console.log(`  ${scene.scene}: ${charEntities.map((e) => `${e.name}(${e.mentions})`).join(', ')}`);
    }
    console.log();

    // ─── 8. Dialogue Analysis ────────────────────────────────
    const knownChars = (db.prepare('SELECT name FROM characters').all() as Array<{ name: string }>)
      .map((c) => c.name);
    const dialogueLines = parseDialogue(scriptText, knownChars);
    const dialogueEdges = buildDialogueEdges(dialogueLines);
    const dialogueStats = buildDialogueStats(dialogueLines, dialogueEdges);

    // Store dialogue data
    for (const stat of dialogueStats) {
      insertDialogueStat(db, stat.entityName, stat.lineCount, stat.wordCount,
        stat.uniqueAddressees, stat.addresseeList);
    }
    for (const edge of dialogueEdges) {
      insertDialogueEdge(db, edge.speaker, edge.addressee, edge.exchangeCount, edge.sampleContext);
    }

    console.log(`DIALOGUE ANALYSIS (${dialogueLines.length} lines parsed)`);
    if (dialogueStats.length > 0) {
      console.log(`  Speaking Characters:`);
      for (const s of dialogueStats.slice(0, 10)) {
        console.log(`    ${s.entityName.padEnd(22)} ${s.lineCount} lines, ${s.wordCount} words, talks to ${s.uniqueAddressees} others`);
      }
      console.log();
      if (dialogueEdges.length > 0) {
        console.log(`  Dialogue Pairs:`);
        for (const e of dialogueEdges.slice(0, 10)) {
          console.log(`    ${e.speaker} \u2194 ${e.addressee}: ${e.exchangeCount} exchanges`);
        }
      }
    } else {
      console.log(`  No dialogue patterns detected (prose format may need different patterns)`);
    }
    console.log();

    // ─── 9. 5-Factor Importance ──────────────────────────────
    const prScores = new Map(prRanked.map((r) => [r.name, r.score]));
    const charRoles = new Map(
      (db.prepare('SELECT name, role FROM characters').all() as Array<{ name: string; role: string }>)
        .map((c) => [c.name, c.role])
    );

    const importanceInputs = entityList.map((e) => ({
      entityId: e.id,
      entityName: e.name,
      entityType: e.type,
      entityRole: charRoles.get(e.name) ?? undefined,
      pagerank: prScores.get(e.name) ?? 0,
      degreeCentrality: degreeCentrality.get(e.name) ?? 0,
      temporalPresence: temporal.find((t) => t.entityId === e.id)?.presenceRatio ?? 0,
    }));

    const importanceResults = computeImportance(importanceInputs);
    importanceResults.sort((a, b) => b.composite - a.composite);

    // Store graph signals
    for (const imp of importanceResults) {
      const communityId = communityLabels.get(imp.entityName) ?? 'none';
      insertGraphSignal(db, imp.entityId, imp.entityName,
        prScores.get(imp.entityName) ?? 0,
        betweenness.get(imp.entityName) ?? 0,
        degreeCentrality.get(imp.entityName) ?? 0,
        communityId, imp.composite);
    }

    console.log(`COMPOSITE IMPORTANCE (5-factor)`);
    console.log(`  ${'Entity'.padEnd(22)} ${'Score'.padEnd(7)} ${'PR'.padEnd(6)} ${'Conn'.padEnd(6)} ${'Time'.padEnd(6)} ${'Type'.padEnd(6)} ${'Sem'.padEnd(5)}`);
    console.log(`  ${'─'.repeat(60)}`);
    for (const r of importanceResults.slice(0, 15)) {
      console.log(`  ${r.entityName.padEnd(22)} ${r.composite.toFixed(3).padEnd(7)} ${r.factors.pagerank.toFixed(2).padEnd(6)} ${r.factors.connections.toFixed(2).padEnd(6)} ${r.factors.temporal.toFixed(2).padEnd(6)} ${r.factors.typeWeight.toFixed(2).padEnd(6)} ${r.factors.semantic.toFixed(2)}`);
    }

    console.log(`\n${'='.repeat(60)}`);
    console.log(`Graph analysis complete. Data stored in: ${dbPath}`);
    console.log(`  Graph signals: ${importanceResults.length}`);
    console.log(`  Temporal positions: ${temporal.filter((t) => t.firstOffset >= 0).length}`);
    console.log(`  Scene co-presence records: ${copresence.length}`);
    console.log(`  Dialogue lines: ${dialogueLines.length}`);
    console.log(`  Dialogue edges: ${dialogueEdges.length}`);
    console.log(`${'='.repeat(60)}`);

    db.close();
  });

program
  .command('lint <scriptFile>')
  .description('Run script linter — evolving spellcheck that learns your script\'s vocabulary')
  .option('--fix', 'Apply auto-fixable corrections')
  .option('--db <dbFile>', 'Use known entities from an existing database for enhanced checking')
  .option('--threshold <n>', 'Variant detection threshold (0.0-1.0, default 0.75)', '0.75')
  .action(async (scriptFile, opts) => {
    const { lintScript, formatLintReport, applyAutoFixes } = await import('./wash/script-linter.js');
    const scriptPath = resolve(scriptFile);
    const text = readFileSync(scriptPath, 'utf-8');
    const threshold = parseFloat(opts.threshold);

    console.log(`\nLinting: ${scriptPath}`);
    console.log(`Text length: ${text.length.toLocaleString()} chars\n`);

    // Optionally load known entities from DB for enhanced checking
    let knownEntities: string[] | undefined;
    if (opts.db) {
      const Database = (await import('better-sqlite3')).default;
      const db = Database(resolve(opts.db));
      const chars = (db.prepare('SELECT name FROM characters').all() as Array<{ name: string }>).map(r => r.name);
      const locs = (db.prepare('SELECT name FROM locations').all() as Array<{ name: string }>).map(r => r.name);
      const facs = (db.prepare('SELECT name FROM factions').all() as Array<{ name: string }>).map(r => r.name);
      knownEntities = [...chars, ...locs, ...facs];
      console.log(`Loaded ${knownEntities.length} known entities from DB for enhanced checking\n`);
      db.close();
    }

    const report = lintScript(text, knownEntities, { variantThreshold: threshold });
    console.log(formatLintReport(report));

    // Apply auto-fixes if --fix flag is set
    if (opts.fix && report.suggestions.some(s => s.autoFixable)) {
      const autoFixable = report.suggestions.filter(s => s.autoFixable);
      console.log(`\nApplying ${autoFixable.length} auto-fixes...`);
      const { text: fixedText, applied } = applyAutoFixes(text, report.suggestions);

      // Write fixed text back
      const fixedPath = scriptPath.replace(/(\.[^.]+)$/, '.linted$1');
      writeFileSync(fixedPath, fixedText, 'utf-8');
      console.log(`Fixed file written to: ${fixedPath}`);
      console.log(`Applied ${applied.length} corrections`);

      // Re-lint to show remaining issues
      const reReport = lintScript(fixedText, knownEntities, { variantThreshold: threshold });
      console.log(`\nRemaining issues: ${reReport.totalIssues}`);
    }
  });

program
  .command('wash <scriptFile>')
  .description('Full wash pipeline: lint → verify → fix → roster. Produces clean script + entity roster')
  .option('-o, --output <path>', 'Output directory', './output')
  .option('--skip-verify', 'Skip LLM verification (free-only mode)')
  .option('--concurrency <n>', 'Max parallel API calls (default 5)', '5')
  .option('--min-mentions <n>', 'Minimum mentions to be roster candidate (default 2)', '2')
  .action(async (scriptFile, opts) => {
    const { runWashPipeline } = await import('./wash/wash-pipeline.js');
    const scriptPath = resolve(scriptFile);
    const projectName = basename(scriptPath, '.txt').replace(/\.[^.]+$/, '').replace(/\s+/g, '-');
    const outputDir = resolve(opts.output, projectName);

    await runWashPipeline(scriptPath, outputDir, {
      concurrency: parseInt(opts.concurrency),
      minMentions: parseInt(opts.minMentions),
      skipVerify: opts.skipVerify,
    });
  });

program
  .command('lint-verify <scriptFile>')
  .description('Verify linter suggestions using LLM — produces merge/block lists for dedup')
  .option('--db <dbFile>', 'Use known entities from an existing database')
  .option('--concurrency <n>', 'Max parallel API calls (default 5)', '5')
  .option('--save <path>', 'Save verification results to JSON file')
  .action(async (scriptFile, opts) => {
    const { lintScript } = await import('./wash/script-linter.js');
    const { verifyLintSuggestions, formatVerificationReport } = await import('./wash/lint-verifier.js');
    const scriptPath = resolve(scriptFile);
    const text = readFileSync(scriptPath, 'utf-8');
    const concurrency = parseInt(opts.concurrency);

    console.log(`\nLint Verification: ${scriptPath}`);
    console.log(`Text length: ${text.length.toLocaleString()} chars\n`);

    // Load known entities if DB provided
    let knownEntities: string[] | undefined;
    if (opts.db) {
      const Database = (await import('better-sqlite3')).default;
      const db = Database(resolve(opts.db));
      const chars = (db.prepare('SELECT name FROM characters').all() as Array<{ name: string }>).map(r => r.name);
      const locs = (db.prepare('SELECT name FROM locations').all() as Array<{ name: string }>).map(r => r.name);
      const facs = (db.prepare('SELECT name FROM factions').all() as Array<{ name: string }>).map(r => r.name);
      knownEntities = [...chars, ...locs, ...facs];
      db.close();
    }

    // Step 1: Run linter to get variant groups
    console.log('Step 1: Running script linter...');
    const report = lintScript(text, knownEntities);
    console.log(`  Found ${report.vocabulary.variantGroups.length} variant groups to verify\n`);

    // Step 2: Verify each variant group with LLM
    console.log('Step 2: LLM verification (parallel chunk grabs)...');
    const verified = await verifyLintSuggestions(text, report.vocabulary.variantGroups, concurrency);
    console.log();

    // Display results
    console.log(formatVerificationReport(verified));

    // Save results if requested
    if (opts.save) {
      const savePath = resolve(opts.save);
      const saveData = {
        mergeList: verified.mergeList,
        blockList: verified.blockList,
        reviewList: verified.reviewList,
        verified: verified.verified.map(v => ({
          termA: v.termA,
          termB: v.termB,
          verdict: v.verdict,
          confidence: v.confidence,
          reasoning: v.reasoning,
          canonicalForm: v.canonicalForm,
        })),
        totalTokens: verified.totalTokens,
        estimatedCost: verified.estimatedCost,
      };
      writeFileSync(savePath, JSON.stringify(saveData, null, 2));
      console.log(`\nResults saved to: ${savePath}`);
      console.log('Use this file with "extract" to block/force merges during dedup.');
    }
  });

program
  .command('audit <scriptFile>')
  .description('Audit entity roster: type scoring, alias detection, scene detection, batch grouping')
  .option('-o, --output <path>', 'Output directory', './output')
  .option('--roster <path>', 'Path to wash roster JSON (auto-detected from output dir if not set)')
  .option('--db <dbFile>', 'Use existing DB for graph context')
  .option('--min-mentions <n>', 'Minimum mentions to include (default 2)', '2')
  .option('--pitch', 'Pitch mode: relaxed thresholds for short documents')
  .action(async (scriptFile, opts) => {
    const { runAudit } = await import('./audit/auditor.js');
    const scriptPath = resolve(scriptFile);
    const projectName = basename(scriptPath).replace(/\.[^.]+$/, '').replace(/\s+/g, '-');
    const outputDir = resolve(opts.output, projectName);

    // Load clean text — try .clean.txt first, fall back to raw
    let scriptText: string;
    const cleanPath = resolve(outputDir, `${projectName}.clean.txt`);
    try {
      scriptText = readFileSync(cleanPath, 'utf-8');
      console.log(`Using clean script: ${cleanPath}`);
    } catch {
      scriptText = readFileSync(scriptPath, 'utf-8');
      console.log(`Using raw script: ${scriptPath} (no clean version found)`);
    }

    // Load roster
    let roster: Array<{ name: string; mentionCount: number; confidence: number; type: string; evidence: string }>;
    const rosterPath = opts.roster
      ? resolve(opts.roster)
      : resolve(outputDir, `${projectName}.roster.json`);
    try {
      const rosterData = JSON.parse(readFileSync(rosterPath, 'utf-8'));
      roster = rosterData.roster ?? rosterData;
      console.log(`Loaded roster: ${rosterPath} (${roster.length} candidates)`);
    } catch (e) {
      console.error(`Failed to load roster from ${rosterPath}`);
      console.error(`Run 'wash' first to generate the roster.`);
      process.exit(1);
    }

    // Load verification blocklist if available
    let blocklist: Array<{ termA: string; termB: string }> = [];
    const verifyPath = resolve(outputDir, `${projectName}.verification.json`);
    try {
      const verifyData = JSON.parse(readFileSync(verifyPath, 'utf-8'));
      blocklist = verifyData.blockList ?? [];
      console.log(`Loaded blocklist: ${blocklist.length} blocked pairs`);
    } catch {
      console.log(`No verification data found (skipping blocklist)`);
    }

    // Load graph data if DB provided
    let graphEdges = new Map<string, Set<string>>();
    let communities = new Map<string, string>();

    if (opts.db) {
      const Database = (await import('better-sqlite3')).default;
      const db = Database(resolve(opts.db));

      // Load co-occurrences as graph edges
      try {
        const coOccurrences = db.prepare(
          'SELECT entity_a, entity_b FROM entity_co_occurrences'
        ).all() as Array<{ entity_a: string; entity_b: string }>;

        for (const row of coOccurrences) {
          if (!graphEdges.has(row.entity_a)) graphEdges.set(row.entity_a, new Set());
          if (!graphEdges.has(row.entity_b)) graphEdges.set(row.entity_b, new Set());
          graphEdges.get(row.entity_a)!.add(row.entity_b);
          graphEdges.get(row.entity_b)!.add(row.entity_a);
        }
        console.log(`Loaded graph: ${coOccurrences.length} edges`);
      } catch {
        console.log(`No graph edges in DB`);
      }

      // Load community assignments
      try {
        const signals = db.prepare(
          'SELECT entity_name, community_id FROM graph_signals'
        ).all() as Array<{ entity_name: string; community_id: string }>;

        for (const row of signals) {
          communities.set(row.entity_name, row.community_id);
        }
        console.log(`Loaded communities: ${signals.length} assignments`);
      } catch {
        console.log(`No community data in DB`);
      }

      db.close();
    }

    // Pitch mode: relaxed thresholds for short documents
    const isPitch = opts.pitch ?? false;
    if (isPitch) {
      console.log(`\n  PITCH MODE: relaxed thresholds (confirm: 0.4, minMentions: 1)`);
    }

    // Run audit
    const result = runAudit(roster as any, scriptText, {
      minMentions: isPitch ? 1 : parseInt(opts.minMentions),
      confirmThreshold: isPitch ? 0.4 : 0.7,
      graphEdges,
      communities,
      blocklist,
      pitchMode: isPitch,
    });

    // Save audit results
    mkdirSync(outputDir, { recursive: true });
    const auditPath = resolve(outputDir, `${projectName}.audit.json`);
    writeFileSync(auditPath, JSON.stringify({
      confirmed: result.confirmed.map(e => ({
        name: e.name, mentionCount: e.mentionCount,
        type: e.deducedType, confidence: e.confidence, reasoning: e.reasoning,
        scores: e.scores,
      })),
      ambiguous: result.ambiguous.map(e => ({
        name: e.name, mentionCount: e.mentionCount,
        type: e.deducedType, confidence: e.confidence, reasoning: e.reasoning,
        scores: e.scores,
      })),
      noise: result.noise.map(e => ({ name: e.name, reasoning: e.reasoning })),
      partials: result.partials.map(e => ({ name: e.name, reasoning: e.reasoning })),
      confirmedAliases: result.confirmedAliases,
      aliasCandidates: result.aliaseCandidates,
      scenes: {
        method: result.scenes.method,
        stats: result.scenes.stats,
        scenes: result.scenes.scenes.map(s => ({
          index: s.index, title: s.title, source: s.source,
          startOffset: s.startOffset, endOffset: s.endOffset,
          entityCount: s.entities.length,
          topEntities: s.entities.slice(0, 10),
        })),
      },
      batches: result.batches.map(b => ({
        id: b.id, reason: b.reason,
        entities: b.entities,
        neighborContext: b.neighborContext,
      })),
      stats: result.stats,
    }, null, 2));

    console.log(`\nAudit saved: ${auditPath}`);
  });

program
  .command('polish <scriptFile>')
  .description('Polish entity roster: LLM type verification, alias confirmation, key field extraction')
  .option('-o, --output <path>', 'Output directory', './output')
  .option('--audit <path>', 'Path to audit JSON (auto-detected from output dir if not set)')
  .option('--roster <path>', 'Path to wash roster JSON (auto-detected from output dir if not set)')
  .option('--concurrency <n>', 'Max parallel LLM calls (default 3)', '3')
  .option('--pitch', 'Pitch mode: relaxed thresholds for short documents')
  .option('--type-only', 'Only verify types, skip field extraction')
  .option('--skip-aliases', 'Skip alias verification')
  .option('--temperature <n>', 'LLM temperature (default 0.2)', '0.2')
  .action(async (scriptFile, opts) => {
    const { runAudit } = await import('./audit/auditor.js');
    const { runPolish } = await import('./polish/polisher.js');

    const scriptPath = resolve(scriptFile);
    const projectName = basename(scriptPath).replace(/\.[^.]+$/, '').replace(/\s+/g, '-');
    const outputDir = resolve(opts.output, projectName);
    const isPitch = opts.pitch ?? false;

    // Load clean text
    let scriptText: string;
    const cleanPath = resolve(outputDir, `${projectName}.clean.txt`);
    try {
      scriptText = readFileSync(cleanPath, 'utf-8');
      console.log(`Using clean script: ${cleanPath}`);
    } catch {
      scriptText = readFileSync(scriptPath, 'utf-8');
      console.log(`Using raw script: ${scriptPath} (no clean version found)`);
    }

    // Load roster
    let roster: Array<{ name: string; mentionCount: number; confidence: number; type: string; evidence: string }>;
    const rosterPath = opts.roster
      ? resolve(opts.roster)
      : resolve(outputDir, `${projectName}.roster.json`);
    try {
      const rosterData = JSON.parse(readFileSync(rosterPath, 'utf-8'));
      roster = rosterData.roster ?? rosterData;
      console.log(`Loaded roster: ${rosterPath} (${roster.length} candidates)`);
    } catch (e) {
      console.error(`Failed to load roster from ${rosterPath}`);
      console.error(`Run 'wash' first to generate the roster.`);
      process.exit(1);
    }

    // Load verification blocklist if available
    let blocklist: Array<{ termA: string; termB: string }> = [];
    const verifyPath = resolve(outputDir, `${projectName}.verification.json`);
    try {
      const verifyData = JSON.parse(readFileSync(verifyPath, 'utf-8'));
      blocklist = verifyData.blockList ?? [];
      console.log(`Loaded blocklist: ${blocklist.length} blocked pairs`);
    } catch {
      // no blocklist available
    }

    // Try to load existing audit result, or run audit first
    let auditResult: any;
    const auditPath = opts.audit
      ? resolve(opts.audit)
      : resolve(outputDir, `${projectName}.audit.json`);
    try {
      // Try loading pre-computed audit — but we need the full AuditResult object
      // Re-run audit since we need the in-memory objects (Maps, full entities)
      throw new Error('re-run');
    } catch {
      console.log(`\nRunning audit first (needed for batch data)...`);
      auditResult = runAudit(roster as any, scriptText, {
        minMentions: isPitch ? 1 : 2,
        confirmThreshold: isPitch ? 0.4 : 0.7,
        blocklist,
        pitchMode: isPitch,
      });
    }

    // Run polish
    const polishResult = await runPolish(auditResult, scriptText, {
      concurrency: parseInt(opts.concurrency),
      pitchMode: isPitch,
      temperature: parseFloat(opts.temperature),
      typeVerifyOnly: opts.typeOnly ?? false,
      skipAliases: opts.skipAliases ?? false,
    });

    // Save polish results
    mkdirSync(outputDir, { recursive: true });
    const polishPath = resolve(outputDir, `${projectName}.polish.json`);
    writeFileSync(polishPath, JSON.stringify({
      entities: polishResult.entities.map(e => ({
        name: e.name,
        confirmedType: e.confirmedType,
        typeCorrection: e.typeCorrection,
        confidence: e.confidence,
        mentionCount: e.mentionCount,
        fields: e.fields,
        aliases: e.aliases,
        relationships: e.relationships,
      })),
      aliasVerdicts: polishResult.aliasVerdicts,
      typeCorrections: polishResult.typeCorrections,
      stats: polishResult.stats,
    }, null, 2));

    console.log(`Polish saved: ${polishPath}`);
  });

program
  .command('test [dir]')
  .description('Run wash → audit on all scripts in a directory (default: testscripts/)')
  .option('-o, --output <path>', 'Output directory', './output')
  .option('--skip-verify', 'Skip LLM verification in wash (free-only mode)')
  .option('--concurrency <n>', 'Max parallel API calls (default 5)', '5')
  .action(async (dir, opts) => {
    const { readdirSync, existsSync } = await import('fs');
    const { runWashPipeline } = await import('./wash/wash-pipeline.js');
    const { runAudit } = await import('./audit/auditor.js');

    const testDir = resolve(dir ?? 'testscripts');
    if (!existsSync(testDir)) {
      console.error(`Test directory not found: ${testDir}`);
      console.error(`Create it and add script files (.txt, .md, .pdf)`);
      process.exit(1);
    }

    const files = readdirSync(testDir)
      .filter(f => /\.(txt|md|pdf)$/i.test(f))
      .sort();

    if (files.length === 0) {
      console.error(`No script files found in ${testDir}`);
      process.exit(1);
    }

    console.log(`\n${'█'.repeat(60)}`);
    console.log(`BATCH TEST: ${files.length} scripts in ${testDir}`);
    console.log(`${'█'.repeat(60)}\n`);

    const results: Array<{
      file: string;
      washTime: number;
      auditTime: number;
      roster: number;
      confirmed: number;
      noise: number;
      aliases: number;
      scenes: number;
      cost: number;
    }> = [];

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      const scriptPath = resolve(testDir, file);
      const projectName = basename(file).replace(/\.[^.]+$/, '').replace(/\s+/g, '-');
      const outputDir = resolve(opts.output, projectName);

      console.log(`\n${'▓'.repeat(60)}`);
      console.log(`[${i + 1}/${files.length}] ${file}`);
      console.log(`${'▓'.repeat(60)}`);

      // ── WASH ──
      const washStart = Date.now();
      const washResult = await runWashPipeline(scriptPath, outputDir, {
        concurrency: parseInt(opts.concurrency),
        skipVerify: opts.skipVerify,
      });
      const washTime = Date.now() - washStart;

      // ── AUDIT ──
      const auditStart = Date.now();

      // Load clean text
      const cleanPath = resolve(outputDir, `${projectName}.clean.txt`);
      let scriptText: string;
      try {
        scriptText = readFileSync(cleanPath, 'utf-8');
      } catch {
        scriptText = readFileSync(scriptPath, 'utf-8');
      }

      const auditResult = runAudit(washResult.roster, scriptText, {
        blocklist: washResult.blockList,
      });
      const auditTime = Date.now() - auditStart;

      // Save audit
      mkdirSync(outputDir, { recursive: true });
      const auditPath = resolve(outputDir, `${projectName}.audit.json`);
      writeFileSync(auditPath, JSON.stringify({
        confirmed: auditResult.confirmed.map(e => ({
          name: e.name, type: e.deducedType, confidence: e.confidence,
          mentionCount: e.mentionCount, reasoning: e.reasoning,
        })),
        ambiguous: auditResult.ambiguous.map(e => ({
          name: e.name, type: e.deducedType, confidence: e.confidence,
          mentionCount: e.mentionCount, reasoning: e.reasoning,
        })),
        noise: auditResult.noise.map(e => ({ name: e.name, reasoning: e.reasoning })),
        confirmedAliases: auditResult.confirmedAliases,
        scenes: {
          method: auditResult.scenes.method,
          stats: auditResult.scenes.stats,
        },
        stats: auditResult.stats,
      }, null, 2));

      results.push({
        file,
        washTime,
        auditTime,
        roster: washResult.roster.length,
        confirmed: auditResult.stats.confirmed,
        noise: auditResult.stats.noise,
        aliases: auditResult.stats.confirmedAliases,
        scenes: auditResult.stats.scenes,
        cost: washResult.estimatedCost,
      });
    }

    // ── Summary Table ──
    console.log(`\n${'█'.repeat(60)}`);
    console.log(`BATCH TEST COMPLETE — ${files.length} scripts`);
    console.log(`${'█'.repeat(60)}\n`);

    console.log('  Script'.padEnd(35) + 'Roster'.padStart(8) + 'Conf'.padStart(8) +
      'Noise'.padStart(8) + 'Alias'.padStart(8) + 'Scenes'.padStart(8) +
      'Wash'.padStart(8) + 'Audit'.padStart(8) + 'Cost'.padStart(10));
    console.log('  ' + '-'.repeat(95));

    let totalCost = 0;
    for (const r of results) {
      totalCost += r.cost;
      console.log(
        `  ${r.file.padEnd(33)}` +
        `${r.roster.toString().padStart(8)}` +
        `${r.confirmed.toString().padStart(8)}` +
        `${r.noise.toString().padStart(8)}` +
        `${r.aliases.toString().padStart(8)}` +
        `${r.scenes.toString().padStart(8)}` +
        `${(r.washTime / 1000).toFixed(1).padStart(7)}s` +
        `${(r.auditTime / 1000).toFixed(1).padStart(7)}s` +
        `$${r.cost.toFixed(4).padStart(9)}`
      );
    }
    console.log('  ' + '-'.repeat(95));
    console.log(`  ${'TOTAL'.padEnd(33)}${''.padStart(48)}${'$' + totalCost.toFixed(4).padStart(9)}`);
    console.log();
  });

program
  .command('api-test')
  .description('Test Grok API connection')
  .action(async () => {
    const { testConnection } = await import('./api/grok.js');
    await testConnection();
  });

program.parse();
