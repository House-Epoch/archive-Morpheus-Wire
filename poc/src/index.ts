#!/usr/bin/env node
import 'dotenv/config';
import { Command } from 'commander';
import { resolve, basename, dirname } from 'path';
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
  .description('Run story graph analysis — PageRank, centrality, communities, temporal, dialogue')
  .option('--mode <mode>', 'Graph mode: source (bootstrap) or canon (authored project)', 'source')
  .action(async (dbFile, scriptFile, opts) => {
    const Database = (await import('better-sqlite3')).default;
    const { runGraphEngine } = await import('./graph/graph-engine.js');
    const { migrateSchema } = await import('./context/db.js');

    const mode = opts.mode as 'source' | 'canon';
    if (mode !== 'source' && mode !== 'canon') {
      console.error(`Invalid mode: ${mode}. Use 'source' or 'canon'.`);
      process.exit(1);
    }

    const dbPath = resolve(dbFile);
    const db = new Database(dbPath);
    migrateSchema(db);

    const scriptText = readFileSync(resolve(scriptFile), 'utf-8');

    await runGraphEngine(db, scriptText, mode);

    db.close();
  });

program
  .command('lint <scriptFile>')
  .description('Run script linter — evolving spellcheck that learns your script\'s vocabulary')
  .option('--fix', 'Apply auto-fixable corrections')
  .option('--db <dbFile>', 'Use known entities from an existing database for enhanced checking')
  .option('--threshold <n>', 'Variant detection threshold (0.0-1.0, default 0.75)', '0.75')
  .action(async (scriptFile, opts) => {
    const { lintScript, formatLintReport, applyAutoFixes } = await import('./discover/script-linter.js');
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
  .command('discover <scriptFile>')
  .description('Discover pipeline: lint → verify → fix → roster. Produces clean script + entity roster')
  .option('-o, --output <path>', 'Output directory', './output')
  .option('--skip-verify', 'Skip LLM verification (free-only mode)')
  .option('--concurrency <n>', 'Max parallel API calls (default 5)', '5')
  .option('--min-mentions <n>', 'Minimum mentions to be roster candidate (default 2)', '2')
  .action(async (scriptFile, opts) => {
    const { runDiscoverPipeline } = await import('./discover/discover-pipeline.js');
    const scriptPath = resolve(scriptFile);
    const projectName = basename(scriptPath, '.txt').replace(/\.[^.]+$/, '').replace(/\s+/g, '-');
    const outputDir = resolve(opts.output, projectName);

    await runDiscoverPipeline(scriptPath, outputDir, {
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
    const { lintScript } = await import('./discover/script-linter.js');
    const { verifyLintSuggestions, formatVerificationReport } = await import('./discover/lint-verifier.js');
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
  .command('resolve <scriptFile>')
  .description('Resolve pipeline: audit (free) → polish (LLM). Type scoring, alias detection, scene detection, LLM verification')
  .option('-o, --output <path>', 'Output directory', './output')
  .option('--roster <path>', 'Path to discover roster JSON (auto-detected from output dir if not set)')
  .option('--db <dbFile>', 'Use existing DB for graph context')
  .option('--min-mentions <n>', 'Minimum mentions to include (default 2)', '2')
  .option('--pitch', 'Pitch mode: relaxed thresholds for short documents')
  .option('--skip-polish', 'Skip LLM polish step (audit-only)')
  .option('--skip-aliases', 'Skip alias verification in polish')
  .option('--concurrency <n>', 'Max parallel LLM calls (default 3)', '3')
  .option('--temperature <n>', 'LLM temperature (default 0.2)', '0.2')
  .action(async (scriptFile, opts) => {
    const { runResolve } = await import('./resolve/resolve-pipeline.js');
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
      console.error(`Run 'discover' first to generate the roster.`);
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

    const isPitch = opts.pitch ?? false;

    // Run resolve (audit → polish)
    const result = await runResolve(roster as any, scriptText, {
      minMentions: isPitch ? 1 : parseInt(opts.minMentions),
      confirmThreshold: isPitch ? 0.4 : 0.7,
      graphEdges,
      communities,
      blocklist,
      pitchMode: isPitch,
      skipPolish: opts.skipPolish ?? false,
      skipAliases: opts.skipAliases ?? false,
      concurrency: parseInt(opts.concurrency),
      temperature: parseFloat(opts.temperature),
    });

    // Save resolve results
    mkdirSync(outputDir, { recursive: true });
    const resolvePath = resolve(outputDir, `${projectName}.resolve.json`);
    writeFileSync(resolvePath, JSON.stringify({
      audit: {
        confirmed: result.audit.confirmed.map(e => ({
          name: e.name, mentionCount: e.mentionCount,
          type: e.deducedType, confidence: e.confidence, reasoning: e.reasoning,
        })),
        noise: result.audit.noise.length,
        partials: result.audit.partials.length,
        confirmedAliases: result.audit.confirmedAliases,
        scenes: result.audit.scenes.stats,
      },
      polish: result.polish ? {
        entities: result.polish.entities.map(e => ({
          name: e.name,
          confirmedType: e.confirmedType,
          typeCorrection: e.typeCorrection,
          confidence: e.confidence,
          aliases: e.aliases,
          relationships: e.relationships,
        })),
        typeCorrections: result.polish.typeCorrections,
      } : null,
      stats: result.stats,
    }, null, 2));

    console.log(`\nResolve saved: ${resolvePath}`);
  });

program
  .command('test [dir]')
  .description('Run discover → resolve on all scripts in a directory (default: testscripts/)')
  .option('-o, --output <path>', 'Output directory', './output')
  .option('--skip-verify', 'Skip LLM verification in discover (free-only mode)')
  .option('--skip-polish', 'Skip LLM polish step in resolve (audit-only)')
  .option('--concurrency <n>', 'Max parallel API calls (default 5)', '5')
  .action(async (dir, opts) => {
    const { readdirSync, existsSync } = await import('fs');
    const { runDiscoverPipeline } = await import('./discover/discover-pipeline.js');
    const { runResolve } = await import('./resolve/resolve-pipeline.js');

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
      discoverTime: number;
      resolveTime: number;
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

      // ── DISCOVER ──
      const discoverStart = Date.now();
      const discoverResult = await runDiscoverPipeline(scriptPath, outputDir, {
        concurrency: parseInt(opts.concurrency),
        skipVerify: opts.skipVerify,
      });
      const discoverTime = Date.now() - discoverStart;

      // ── RESOLVE ──
      const resolveStart = Date.now();

      // Load clean text
      const cleanPath = resolve(outputDir, `${projectName}.clean.txt`);
      let scriptText: string;
      try {
        scriptText = readFileSync(cleanPath, 'utf-8');
      } catch {
        scriptText = readFileSync(scriptPath, 'utf-8');
      }

      const resolveResult = await runResolve(discoverResult.roster, scriptText, {
        blocklist: discoverResult.blockList,
        skipPolish: opts.skipPolish ?? true,  // Default skip polish in batch test
      });
      const resolveTime = Date.now() - resolveStart;

      // Save resolve
      mkdirSync(outputDir, { recursive: true });
      const resolvePath = resolve(outputDir, `${projectName}.resolve.json`);
      writeFileSync(resolvePath, JSON.stringify({
        audit: {
          confirmed: resolveResult.audit.confirmed.map(e => ({
            name: e.name, type: e.deducedType, confidence: e.confidence,
            mentionCount: e.mentionCount, reasoning: e.reasoning,
          })),
          noise: resolveResult.audit.noise.length,
          scenes: resolveResult.audit.scenes.stats,
        },
        stats: resolveResult.stats,
      }, null, 2));

      results.push({
        file,
        discoverTime,
        resolveTime,
        roster: discoverResult.roster.length,
        confirmed: resolveResult.stats.confirmedEntities,
        noise: resolveResult.stats.noiseRemoved,
        aliases: resolveResult.stats.aliasesMerged,
        scenes: resolveResult.stats.scenes,
        cost: discoverResult.estimatedCost + resolveResult.stats.estimatedCost,
      });
    }

    // ── Summary Table ──
    console.log(`\n${'█'.repeat(60)}`);
    console.log(`BATCH TEST COMPLETE — ${files.length} scripts`);
    console.log(`${'█'.repeat(60)}\n`);

    console.log('  Script'.padEnd(35) + 'Roster'.padStart(8) + 'Conf'.padStart(8) +
      'Noise'.padStart(8) + 'Alias'.padStart(8) + 'Scenes'.padStart(8) +
      'Disc'.padStart(8) + 'Rslv'.padStart(8) + 'Cost'.padStart(10));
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
        `${(r.discoverTime / 1000).toFixed(1).padStart(7)}s` +
        `${(r.resolveTime / 1000).toFixed(1).padStart(7)}s` +
        `$${r.cost.toFixed(4).padStart(9)}`
      );
    }
    console.log('  ' + '-'.repeat(95));
    console.log(`  ${'TOTAL'.padEnd(33)}${''.padStart(48)}${'$' + totalCost.toFixed(4).padStart(9)}`);
    console.log();
  });

program
  .command('local-test')
  .description('Test local Qwen 0.5B ONNX model — download, load, and generate text')
  .option('--cache <path>', 'Model cache directory')
  .option('--clear-cache', 'Clear model cache and re-download')
  .action(async (opts) => {
    const { warmUp, tearDown, clearCache } = await import('./inference/model-manager.js');
    const { localChat, localClassify, getModelInfo } = await import('./inference/local-llm.js');

    console.log(`\n${'═'.repeat(60)}`);
    console.log('LOCAL MODEL TEST — Qwen 0.5B ONNX');
    console.log(`${'═'.repeat(60)}\n`);

    // Clear cache if requested
    if (opts.clearCache) {
      await clearCache(opts.cache);
    }

    // Warm up model
    console.log('[1/4] Loading model (first run downloads ~500MB)...');
    const warmResult = await warmUp({ cacheDir: opts.cache });
    console.log(`  Load time: ${(warmResult.loadTimeMs / 1000).toFixed(1)}s`);

    const info = getModelInfo();
    console.log(`  Model: ${info.modelId}`);
    console.log(`  Quantization: ${info.dtype}`);
    console.log(`  Cache: ${info.cachePath}`);
    console.log(`  Status: ${info.status}`);
    console.log();

    // Test basic chat
    console.log('[2/4] Testing chat generation...');
    const chatResponse = await localChat(
      [
        { role: 'system', content: 'You are a helpful assistant. Be very brief.' },
        { role: 'user', content: 'In one sentence, what makes a great story character?' },
      ],
      { maxNewTokens: 64, temperature: 0.3 }
    );
    console.log(`  Response: ${chatResponse.content}`);
    console.log(`  Tokens: ~${chatResponse.tokensGenerated}`);
    console.log(`  Duration: ${chatResponse.durationMs}ms`);
    console.log(`  Speed: ~${(chatResponse.tokensGenerated / (chatResponse.durationMs / 1000)).toFixed(1)} tok/s`);
    console.log();

    // Test classification
    console.log('[3/4] Testing classification...');
    const classifyResult = await localClassify(
      '"Get away from me!" she screamed, backing into the corner.',
      ['hostile', 'warm', 'neutral', 'tense', 'playful', 'fearful', 'reverent']
    );
    console.log(`  Input: "Get away from me!" she screamed...`);
    console.log(`  Label: ${classifyResult.label} (confidence: ${(classifyResult.confidence * 100).toFixed(0)}%)`);
    console.log(`  Duration: ${classifyResult.durationMs}ms`);
    console.log();

    // Test longer generation (story analysis)
    console.log('[4/4] Testing story analysis...');
    const analysisResponse = await localChat(
      [
        { role: 'system', content: 'You are a story analyst. Be concise.' },
        { role: 'user', content: 'A character named Bruce Wayne witnessed his parents\' murder as a child. He trained with a secret organization and returned to fight crime as Batman. Based on this, describe his psychology in 2-3 sentences.' },
      ],
      { maxNewTokens: 128, temperature: 0.3 }
    );
    console.log(`  Response: ${analysisResponse.content}`);
    console.log(`  Tokens: ~${analysisResponse.tokensGenerated}`);
    console.log(`  Duration: ${analysisResponse.durationMs}ms`);
    console.log();

    // Tear down
    await tearDown();

    console.log(`${'═'.repeat(60)}`);
    console.log('LOCAL MODEL TEST COMPLETE');
    console.log(`${'═'.repeat(60)}\n`);
  });

// ─── Profile Command ──────────────────────────────────────
program
  .command('profile <dbFile> <scriptFile>')
  .description('Enrich entity profiles: ≤100 char labels via Grok 4-1-Fast (world+graph+story context)')
  .option('--resolve <path>', 'Path to resolve JSON (auto-detected from output dir if omitted)')
  .option('--types <types>', 'Entity types to profile (comma-separated)', 'character,location,faction,prop')
  .option('--entities <names>', 'Specific entity names (comma-separated)')
  .option('--max-tokens <n>', 'Max tokens per field (default: field-specific)', '')
  .option('--concurrency <n>', 'Max concurrent API requests (default 50)', '50')
  .option('--temperature <n>', 'Generation temperature (default 0.2)', '0.2')
  .option('--no-skip', 'Re-generate fields that already have profiles')
  .action(async (dbFile, scriptFile, opts) => {
    const Database = (await import('better-sqlite3')).default;
    const { runProfile } = await import('./profile/profiler.js');
    const { existsSync } = await import('fs');
    const { dirname } = await import('path');

    const dbPath = resolve(dbFile);
    const scriptPath = resolve(scriptFile);

    // Read script text
    let scriptText: string;
    const ext = scriptPath.split('.').pop()?.toLowerCase();
    if (ext === 'pdf') {
      const pdfParse = (await import('pdf-parse')).default;
      const { readFileSync: readFile } = await import('fs');
      const buffer = readFile(scriptPath);
      const data = await pdfParse(buffer);
      scriptText = data.text;
    } else {
      const { readFileSync: readFile } = await import('fs');
      scriptText = readFile(scriptPath, 'utf-8');
    }

    // Open DB
    const db = new Database(dbPath);

    // Find resolve JSON
    let resolvePath = opts.resolve;
    if (!resolvePath) {
      // Auto-detect: look for *.resolve.json in same directory as DB
      const dbDir = dirname(dbPath);
      const dbName = basename(dbPath, '.db');
      // Try resolve.json first, fall back to polish.json for backward compat
      const resolveAutoPath = resolve(dbDir, `${dbName}.resolve.json`);
      const polishAutoPath = resolve(dbDir, `${dbName}.polish.json`);
      if (existsSync(resolveAutoPath)) {
        resolvePath = resolveAutoPath;
        console.log(`  Auto-detected resolve file: ${resolveAutoPath}`);
      } else if (existsSync(polishAutoPath)) {
        resolvePath = polishAutoPath;
        console.log(`  Auto-detected polish file (legacy): ${polishAutoPath}`);
      } else {
        console.error(`Error: No resolve file found. Use --resolve <path> or run 'resolve' first.`);
        process.exit(1);
      }
    }

    // Load resolved entities (supports resolve.json, legacy polish.json, and audit-only resolve)
    const resolveData = JSON.parse(readFileSync(resolve(resolvePath), 'utf-8'));
    // Try: polish.entities (resolve with polish) → entities (legacy polish) → audit.confirmed (audit-only)
    let polishedEntities = resolveData.polish?.entities ?? resolveData.entities ?? null;

    // If polish is null/empty but audit.confirmed exists, convert audit format → profile format
    if ((!polishedEntities || polishedEntities.length === 0) && resolveData.audit?.confirmed) {
      polishedEntities = resolveData.audit.confirmed.map((e: any) => ({
        name: e.name,
        confirmedType: e.type,
        confidence: e.confidence,
        mentionCount: e.mentionCount,
        fields: {},
        aliases: [],
        relationships: [],
      }));
      console.log(`  Converted ${polishedEntities.length} audit entities to profile format (no polish data)`);
    }

    // Last resort: raw array
    if (!polishedEntities) polishedEntities = resolveData;

    if (!Array.isArray(polishedEntities) || polishedEntities.length === 0) {
      console.error('Error: resolve file contains no entities.');
      process.exit(1);
    }

    console.log(`\nLoaded ${polishedEntities.length} resolved entities from ${resolvePath}`);

    // Parse options
    const typeFilter = opts.types?.split(',').map((t: string) => t.trim()).filter(Boolean);
    const entityFilter = opts.entities?.split(',').map((n: string) => n.trim()).filter(Boolean);

    // Run profile pipeline
    // ─── Entity Template Init (registers entities + creates empty schema fields) ───
    try {
      const { initEntityTemplates } = await import('./profile/entity-templates.js');
      initEntityTemplates(db, polishedEntities);
    } catch (err) {
      console.log(`  Template init skipped: ${err instanceof Error ? err.message : 'error'}`);
    }

    // ─── World Synthesis (feeds context into entity profiles) ───
    try {
      const { runWorldSynthesis } = await import('./profile/world-synthesis.js');
      console.log('\n  Running world synthesis before entity profiles...');
      await runWorldSynthesis(db, scriptText, { temperature: parseFloat(opts.temperature) });
    } catch (err) {
      console.log(`  World synthesis skipped: ${err instanceof Error ? err.message : 'no graph data'}`);
    }

    // ─── Entity Profiles (enriched by world synthesis) ────────────────
    const maxTok = opts.maxTokens ? parseInt(opts.maxTokens, 10) : undefined;
    const result = await runProfile(db, scriptText, polishedEntities, {
      types: typeFilter,
      entities: entityFilter,
      maxTokensPerField: maxTok || undefined,
      skipExisting: opts.skip !== false,
      temperature: parseFloat(opts.temperature),
      concurrency: parseInt(opts.concurrency ?? '50', 10),
    });

    // Save profile summary
    const dbDir = dirname(dbPath);
    const dbName = basename(dbPath, '.db');
    const summaryPath = resolve(dbDir, `${dbName}.profile-summary.json`);
    writeFileSync(summaryPath, JSON.stringify({
      entitiesProcessed: result.entitiesProcessed,
      fieldsGenerated: result.fieldsGenerated,
      fieldsSkipped: result.fieldsSkipped,
      totalTokens: result.totalTokens,
      promptTokens: result.promptTokens,
      completionTokens: result.completionTokens,
      totalDurationMs: result.totalDurationMs,
      errors: result.errors,
      model: 'grok-4-1-fast',
    }, null, 2));
    console.log(`Profile summary saved: ${summaryPath}`);

    db.close();
  });

// ─── World Synthesis Command ─────────────────────────────
program
  .command('world-synthesis <dbFile> <scriptFile>')
  .description('Populate world_params template from graph evidence + story text. Run AFTER source graph, BEFORE enrich.')
  .option('--temperature <n>', 'Generation temperature (default 0.2)', '0.2')
  .action(async (dbFile, scriptFile, opts) => {
    const Database = (await import('better-sqlite3')).default;
    const { runWorldSynthesis } = await import('./profile/world-synthesis.js');

    const dbPath = resolve(dbFile);
    const scriptPath = resolve(scriptFile);
    const scriptText = readFileSync(scriptPath, 'utf-8');
    const db = new Database(dbPath);

    const result = await runWorldSynthesis(db, scriptText, {
      temperature: parseFloat(opts.temperature),
    });

    // Save synthesis summary
    const { dirname } = await import('path');
    const dbDir = dirname(dbPath);
    const dbName = basename(dbPath, '.db');
    const summaryPath = resolve(dbDir, `${dbName}.world-synthesis.json`);
    writeFileSync(summaryPath, JSON.stringify(result, null, 2));
    console.log(`World synthesis saved: ${summaryPath}`);

    db.close();
  });

// ─── Template Init Command ─────────────────────────────
program
  .command('template-init <dbFile>')
  .description('Register resolved entities and create empty schema template fields')
  .option('--resolve <path>', 'Path to resolve JSON (auto-detected from output dir if omitted)')
  .action(async (dbFile, opts) => {
    const Database = (await import('better-sqlite3')).default;
    const { initEntityTemplates } = await import('./profile/entity-templates.js');
    const { existsSync } = await import('fs');
    const { dirname } = await import('path');

    const dbPath = resolve(dbFile);
    const db = new Database(dbPath);

    // Find resolve JSON
    let resolvePath = opts.resolve;
    if (!resolvePath) {
      const dbDir = dirname(dbPath);
      const dbName = basename(dbPath, '.db');
      const resolveAutoPath = resolve(dbDir, `${dbName}.resolve.json`);
      const polishAutoPath = resolve(dbDir, `${dbName}.polish.json`);
      if (existsSync(resolveAutoPath)) {
        resolvePath = resolveAutoPath;
        console.log(`  Auto-detected resolve file: ${resolveAutoPath}`);
      } else if (existsSync(polishAutoPath)) {
        resolvePath = polishAutoPath;
        console.log(`  Auto-detected polish file (legacy): ${polishAutoPath}`);
      } else {
        console.error(`Error: No resolve file found. Use --resolve <path> or run 'resolve' first.`);
        process.exit(1);
      }
    }

    // Load resolved entities
    const resolveData = JSON.parse(readFileSync(resolve(resolvePath), 'utf-8'));
    const polishedEntities = resolveData.polish?.entities ?? resolveData.entities ?? resolveData;

    if (!Array.isArray(polishedEntities) || polishedEntities.length === 0) {
      console.error('Error: resolve file contains no entities.');
      process.exit(1);
    }

    console.log(`\nLoaded ${polishedEntities.length} resolved entities from ${resolvePath}`);

    const result = initEntityTemplates(db, polishedEntities);

    // Save template summary
    const dbDir = dirname(dbPath);
    const dbName = basename(dbPath, '.db');
    const summaryPath = resolve(dbDir, `${dbName}.template-init.json`);
    writeFileSync(summaryPath, JSON.stringify(result, null, 2));
    console.log(`Template init summary saved: ${summaryPath}`);

    db.close();
  });

program
  .command('narrative <dbFile> <scriptFile>')
  .description('Run narrative intelligence engine — tension curves, arcs, themes, swimlane')
  .action(async (dbFile, scriptFile) => {
    const Database = (await import('better-sqlite3')).default;
    const { migrateSchema } = await import('./context/db.js');
    const { runNarrativeEngine } = await import('./narrative/narrative-engine.js');

    const dbPath = resolve(dbFile);
    const scriptPath = resolve(scriptFile);
    const scriptText = readFileSync(scriptPath, 'utf-8');

    const db = new Database(dbPath);
    db.pragma('journal_mode = WAL');
    migrateSchema(db);

    const result = await runNarrativeEngine(db, scriptText);

    // Save result summary
    const dbDir = dirname(dbPath);
    const dbName = basename(dbPath, '.db');
    const summaryPath = resolve(dbDir, `${dbName}.narrative.json`);
    writeFileSync(summaryPath, JSON.stringify(result, null, 2));
    console.log(`Narrative summary saved: ${summaryPath}`);

    db.close();
  });

program
  .command('react <dbFile> <scriptFile>')
  .description('Detect changes and selectively recompute only affected engines')
  .option('--full', 'Force full recomputation regardless of dirty state')
  .option('--snapshot-only', 'Just snapshot current state without recomputing')
  .action(async (dbFile, scriptFile, opts) => {
    const Database = (await import('better-sqlite3')).default;
    const { migrateSchema } = await import('./context/db.js');
    const { detectChanges, reactToChanges, snapshotComputationState } = await import('./react/change-detector.js');

    const dbPath = resolve(dbFile);
    const scriptPath = resolve(scriptFile);
    const scriptText = readFileSync(scriptPath, 'utf-8');

    const db = new Database(dbPath);
    db.pragma('journal_mode = WAL');
    migrateSchema(db);

    if (opts.snapshotOnly) {
      snapshotComputationState(db, scriptText);
      console.log('\nComputation state snapshot saved. Future `react` runs will diff against this baseline.\n');
      db.close();
      return;
    }

    // Detect changes
    console.log('\nCHANGE DETECTION');
    console.log(`${'─'.repeat(50)}`);
    const detection = detectChanges(db, scriptText);

    if (opts.full) {
      // Force full recomputation
      detection.dirty.graph = true;
      detection.dirty.temporal = true;
      detection.dirty.narrative = true;
      detection.dirty.narrativeLLM = true;
      detection.changes.push({ category: 0, type: 'forced', description: 'Full recomputation forced via --full flag' });
    }

    if (detection.changes.length === 0) {
      console.log('  No changes detected. Everything is up-to-date.\n');
      db.close();
      return;
    }

    for (const change of detection.changes) {
      const cat = change.category === 0 ? 'INIT' : `CAT${change.category}`;
      console.log(`  [${cat}] ${change.description}`);
    }
    console.log();

    // Show recomputation plan
    console.log('RECOMPUTATION PLAN');
    console.log(`${'─'.repeat(50)}`);
    const { dirty } = detection;
    console.log(`  ${dirty.graph ? '[RUN]' : '[SKIP]'}  Graph engine (canon)`);
    console.log(`  ${dirty.temporal ? '[RUN]' : '[SKIP]'}  Temporal positions`);
    if (dirty.narrative) {
      console.log(`  [RUN]   Narrative engine (full)`);
    } else if (dirty.narrativeLLM) {
      console.log(`  [RUN]   Narrative engine (LLM-only)`);
    } else {
      console.log(`  [SKIP]  Narrative engine`);
    }
    console.log();

    // Execute
    const reactResult = await reactToChanges(db, scriptText, detection);

    // Summary
    console.log(`\nREACTIVITY SUMMARY`);
    console.log(`${'─'.repeat(50)}`);
    if (reactResult.skipped.length > 0) {
      console.log(`  Skipped: ${reactResult.skipped.join(', ')}`);
    }
    if (reactResult.ran.length > 0) {
      console.log(`  Ran: ${reactResult.ran.join(', ')}`);
    }
    console.log(`  Duration: ${(reactResult.durationMs / 1000).toFixed(1)}s`);

    // Save result summary
    const dbDir = dirname(dbPath);
    const dbName = basename(dbPath, '.db');
    const summaryPath = resolve(dbDir, `${dbName}.react.json`);
    writeFileSync(summaryPath, JSON.stringify({
      changes: detection.changes,
      dirty: detection.dirty,
      ran: reactResult.ran,
      skipped: reactResult.skipped,
      durationMs: reactResult.durationMs,
    }, null, 2));
    console.log(`\nReact summary saved: ${summaryPath}\n`);

    db.close();
  });

// ─── Pipeline Command ─────────────────────────────────
program
  .command('pipeline <scriptFile>')
  .description('Run full end-to-end pipeline: discover → resolve → graph → profile → narrative')
  .option('-o, --output <path>', 'Output directory', './output')
  .option('--skip-llm', 'Skip all LLM calls (free mode: no verify, no polish, no profile)')
  .option('--skip-profile', 'Skip profile enrichment (graph + narrative only)')
  .option('--concurrency <n>', 'Max parallel API calls', '50')
  .option('--temperature <n>', 'LLM temperature', '0.2')
  .action(async (scriptFile, opts) => {
    const pipelineStart = Date.now();
    const skipLLM = opts.skipLlm ?? false;
    const skipProfile = opts.skipProfile ?? false;
    const concurrency = parseInt(opts.concurrency ?? '50', 10);
    const temperature = parseFloat(opts.temperature ?? '0.2');

    // ─── Derive paths ─────────────────────────────────
    const scriptPath = resolve(scriptFile);
    const projectName = basename(scriptPath).replace(/\.[^.]+$/, '').replace(/\s+/g, '-');
    const outputDir = resolve(opts.output, projectName);
    mkdirSync(outputDir, { recursive: true });

    const dbPath = resolve(outputDir, `${projectName}.db`);
    const rosterPath = resolve(outputDir, `${projectName}.roster.json`);
    const resolvePath = resolve(outputDir, `${projectName}.resolve.json`);

    console.log(`\n${'█'.repeat(60)}`);
    console.log(`  LUCIDLINES PIPELINE — ${projectName}`);
    console.log(`  Mode: ${skipLLM ? 'FREE (no LLM)' : skipProfile ? 'GRAPH+NARRATIVE (no profile)' : 'FULL'}`);
    console.log(`${'█'.repeat(60)}\n`);

    // Read script text
    const scriptText = readFileSync(scriptPath, 'utf-8');
    console.log(`Script: ${scriptPath} (${(scriptText.length / 1024).toFixed(1)} KB)\n`);

    // ─── STEP 1: DISCOVER ──────────────────────────────
    console.log(`${'─'.repeat(50)}`);
    console.log(`STEP 1/7: DISCOVER (entity candidates + clean script)`);
    console.log(`${'─'.repeat(50)}`);
    const discoverStart = Date.now();

    const { runDiscoverPipeline } = await import('./discover/discover-pipeline.js');
    const discoverResult = await runDiscoverPipeline(scriptPath, opts.output, {
      skipVerify: skipLLM,
      concurrency: skipLLM ? 1 : 5,
      minMentions: 2,
    });

    const discoverMs = Date.now() - discoverStart;
    console.log(`  ✓ Discover: ${discoverResult.roster.length} candidates (${(discoverMs / 1000).toFixed(1)}s)\n`);

    // ─── STEP 2: RESOLVE ──────────────────────────────
    console.log(`${'─'.repeat(50)}`);
    console.log(`STEP 2/7: RESOLVE (type scoring + alias detection)`);
    console.log(`${'─'.repeat(50)}`);
    const resolveStart = Date.now();

    const { runResolve } = await import('./resolve/resolve-pipeline.js');

    // Load clean script for resolve
    const cleanPath = resolve(outputDir, `${projectName}.clean.txt`);
    let cleanText: string;
    try {
      cleanText = readFileSync(cleanPath, 'utf-8');
    } catch {
      cleanText = scriptText;
    }

    // Load blocklist if available
    let blocklist: Array<{ termA: string; termB: string }> = [];
    const verifyPath = resolve(outputDir, `${projectName}.verification.json`);
    try {
      const verifyData = JSON.parse(readFileSync(verifyPath, 'utf-8'));
      blocklist = verifyData.blockList ?? [];
    } catch { /* no verification data */ }

    const resolveResult = await runResolve(discoverResult.roster as any, cleanText, {
      minMentions: 2,
      confirmThreshold: 0.7,
      graphEdges: new Map(),
      communities: new Map(),
      blocklist,
      pitchMode: false,
      skipPolish: skipLLM,
      skipAliases: skipLLM,
      concurrency: skipLLM ? 1 : 3,
      temperature,
    });

    // Save resolve JSON
    writeFileSync(resolvePath, JSON.stringify({
      audit: {
        confirmed: resolveResult.audit.confirmed.map((e: any) => ({
          name: e.name, mentionCount: e.mentionCount,
          type: e.deducedType, confidence: e.confidence, reasoning: e.reasoning,
        })),
        noise: resolveResult.audit.noise.length,
        partials: resolveResult.audit.partials.length,
        confirmedAliases: resolveResult.audit.confirmedAliases,
        scenes: resolveResult.audit.scenes.stats,
      },
      polish: resolveResult.polish ? {
        entities: resolveResult.polish.entities.map((e: any) => ({
          name: e.name, confirmedType: e.confirmedType,
          typeCorrection: e.typeCorrection, confidence: e.confidence,
          aliases: e.aliases, relationships: e.relationships,
        })),
        typeCorrections: resolveResult.polish.typeCorrections,
      } : null,
      stats: resolveResult.stats,
    }, null, 2));

    const confirmedCount = resolveResult.audit.confirmed.length;
    const resolveMs = Date.now() - resolveStart;
    console.log(`  ✓ Resolve: ${confirmedCount} confirmed entities (${(resolveMs / 1000).toFixed(1)}s)\n`);

    // ─── STEP 3: TEMPLATE INIT ──────────────────────────
    console.log(`${'─'.repeat(50)}`);
    console.log(`STEP 3/7: TEMPLATE INIT (register entities in DB)`);
    console.log(`${'─'.repeat(50)}`);
    const templateStart = Date.now();

    const { initDatabase } = await import('./context/db.js');
    const { initEntityTemplates } = await import('./profile/entity-templates.js');

    const db = initDatabase(dbPath);

    // Load resolve data for template init
    const resolveData = JSON.parse(readFileSync(resolvePath, 'utf-8'));
    let polishedEntities = resolveData.polish?.entities ?? null;
    if ((!polishedEntities || polishedEntities.length === 0) && resolveData.audit?.confirmed) {
      polishedEntities = resolveData.audit.confirmed.map((e: any) => ({
        name: e.name, confirmedType: e.type, confidence: e.confidence,
        mentionCount: e.mentionCount, fields: {}, aliases: [], relationships: [],
      }));
    }
    if (!polishedEntities) polishedEntities = resolveData;

    const templateResult = initEntityTemplates(db, polishedEntities);
    const templateMs = Date.now() - templateStart;
    console.log(`  ✓ Template init: ${templateResult.entitiesRegistered} entities, ${templateResult.fieldsCreated} fields (${(templateMs / 1000).toFixed(1)}s)\n`);

    // ─── STEP 4: GRAPH ENGINE ──────────────────────────
    console.log(`${'─'.repeat(50)}`);
    console.log(`STEP 4/7: GRAPH ENGINE (co-occurrences, PageRank, communities)`);
    console.log(`${'─'.repeat(50)}`);
    const graphStart = Date.now();

    const { runGraphEngine } = await import('./graph/graph-engine.js');
    const graphResult = await runGraphEngine(db, scriptText, 'canon');
    const graphMs = Date.now() - graphStart;
    console.log(`  ✓ Graph: ${graphResult.edgeCount} edges, ${graphResult.nodeCount} nodes (${(graphMs / 1000).toFixed(1)}s)\n`);

    // ─── STEP 5: PROFILE (optional) ──────────────────────
    let profileMs = 0;
    if (!skipProfile && !skipLLM) {
      console.log(`${'─'.repeat(50)}`);
      console.log(`STEP 5/7: PROFILE (world synthesis + entity enrichment)`);
      console.log(`${'─'.repeat(50)}`);
      const profileStart = Date.now();

      // World synthesis
      try {
        const { runWorldSynthesis } = await import('./profile/world-synthesis.js');
        await runWorldSynthesis(db, scriptText, { temperature });
      } catch (err) {
        console.log(`  World synthesis skipped: ${err instanceof Error ? err.message : 'error'}`);
      }

      // Profile enrichment
      const { runProfile } = await import('./profile/profiler.js');
      const profileResult = await runProfile(db, scriptText, polishedEntities, {
        skipExisting: true, temperature, concurrency,
      });

      profileMs = Date.now() - profileStart;
      console.log(`  ✓ Profile: ${profileResult.entitiesProcessed} entities, ${profileResult.fieldsGenerated} fields (${(profileMs / 1000).toFixed(1)}s)\n`);
    } else {
      console.log(`\nSTEP 5/7: PROFILE — SKIPPED (${skipLLM ? '--skip-llm' : '--skip-profile'})\n`);
    }

    // ─── STEP 6: NARRATIVE ENGINE ──────────────────────
    console.log(`${'─'.repeat(50)}`);
    console.log(`STEP 6/7: NARRATIVE ENGINE (tension, arcs, roles, emotions)`);
    console.log(`${'─'.repeat(50)}`);
    const narrativeStart = Date.now();

    const { runNarrativeEngine } = await import('./narrative/narrative-engine.js');
    const narrativeResult = await runNarrativeEngine(db, scriptText);
    const narrativeMs = Date.now() - narrativeStart;
    console.log(`  ✓ Narrative: ${narrativeResult.anchors} anchors, ${narrativeResult.characterArcs} arcs, ${narrativeResult.conflictPairs} conflicts (${(narrativeMs / 1000).toFixed(1)}s)\n`);

    // ─── STEP 7: SNAPSHOT STATE ──────────────────────
    console.log(`${'─'.repeat(50)}`);
    console.log(`STEP 7/7: SNAPSHOT (baseline for future react runs)`);
    console.log(`${'─'.repeat(50)}`);

    const { snapshotComputationState } = await import('./react/change-detector.js');
    snapshotComputationState(db, scriptText);
    console.log(`  ✓ Computation state snapshot saved\n`);

    // ─── Save pipeline summary ──────────────────────
    const totalMs = Date.now() - pipelineStart;
    const summary = {
      project: projectName,
      script: scriptPath,
      mode: skipLLM ? 'free' : skipProfile ? 'graph+narrative' : 'full',
      steps: {
        discover: { roster: discoverResult.roster.length, durationMs: discoverMs },
        resolve: { confirmed: confirmedCount, durationMs: resolveMs },
        templateInit: { registered: templateResult.entitiesRegistered, fields: templateResult.fieldsCreated, durationMs: templateMs },
        graph: { nodes: graphResult.nodeCount, edges: graphResult.edgeCount, durationMs: graphMs },
        profile: skipProfile || skipLLM ? 'skipped' : { durationMs: profileMs },
        narrative: {
          anchors: narrativeResult.anchors, arcs: narrativeResult.characterArcs,
          conflicts: narrativeResult.conflictPairs, durationMs: narrativeMs,
        },
      },
      totalDurationMs: totalMs,
    };

    const summaryPath = resolve(outputDir, `${projectName}.pipeline.json`);
    writeFileSync(summaryPath, JSON.stringify(summary, null, 2));

    console.log(`${'█'.repeat(60)}`);
    console.log(`  PIPELINE COMPLETE — ${projectName}`);
    console.log(`  Total: ${(totalMs / 1000).toFixed(1)}s`);
    console.log(`  Output: ${outputDir}`);
    console.log(`  DB: ${dbPath}`);
    console.log(`  Summary: ${summaryPath}`);
    console.log(`${'█'.repeat(60)}\n`);

    db.close();
  });

program
  .command('api-test')
  .description('Test Grok API connection')
  .action(async () => {
    const { testConnection } = await import('./api/grok.js');
    await testConnection();
  });

program.parse();
