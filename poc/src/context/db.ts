import Database from 'better-sqlite3';
import { mkdirSync } from 'fs';
import { dirname } from 'path';

/**
 * Initialize a project database with all entity tables.
 * Every field is TEXT — no JSON blobs, fully queryable.
 */
export function initDatabase(dbPath: string): Database.Database {
  mkdirSync(dirname(dbPath), { recursive: true });
  const db = new Database(dbPath);
  db.pragma('journal_mode = WAL');
  db.pragma('foreign_keys = ON');

  db.exec(`
    -- Project metadata
    CREATE TABLE IF NOT EXISTS project (
      id INTEGER PRIMARY KEY DEFAULT 1,
      name TEXT NOT NULL,
      source_file TEXT,
      scope TEXT,
      media_type TEXT,
      created_at TEXT DEFAULT (datetime('now')),
      updated_at TEXT DEFAULT (datetime('now'))
    );

    -- World Parameters (single row per project)
    CREATE TABLE IF NOT EXISTS world_params (
      id INTEGER PRIMARY KEY DEFAULT 1,
      principles TEXT,
      tech_level TEXT,
      tech_notable TEXT,
      clothing TEXT,
      traditions TEXT,
      social_norms TEXT,
      governance TEXT,
      laws TEXT,
      social_structure TEXT,
      geography TEXT,
      regions TEXT,
      climate TEXT,
      calendar_system TEXT,
      current_period TEXT,
      central_conflict TEXT,
      conflict_factions TEXT,
      conflict_stakes TEXT,
      genre TEXT,
      tone TEXT,
      themes TEXT,
      species TEXT,
      species_traits TEXT,
      aging_rules TEXT,
      lifespans TEXT,
      historical_events TEXT
    );

    -- Characters
    CREATE TABLE IF NOT EXISTS characters (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      aliases TEXT,
      role TEXT,
      species TEXT,
      age TEXT,
      gender TEXT,
      appearance TEXT,
      distinguishing_features TEXT,
      clothing TEXT,
      personality TEXT,
      motivations TEXT,
      fears TEXT,
      flaws TEXT,
      habits TEXT,
      skills TEXT,
      weaknesses TEXT,
      speech_pattern TEXT,
      vocabulary TEXT,
      catchphrases TEXT,
      arc_start TEXT,
      arc_end TEXT,
      arc_transformations TEXT,
      notes TEXT
    );

    -- Character relationships (junction table)
    CREATE TABLE IF NOT EXISTS character_relationships (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      character_id TEXT NOT NULL,
      target_name TEXT NOT NULL,
      relationship_type TEXT NOT NULL,
      description TEXT,
      FOREIGN KEY (character_id) REFERENCES characters(id)
    );

    -- Locations
    CREATE TABLE IF NOT EXISTS locations (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      type TEXT,
      visual TEXT,
      auditory TEXT,
      atmosphere TEXT,
      significance TEXT,
      inhabitants TEXT,
      rules TEXT,
      state_changes TEXT
    );

    -- Factions
    CREATE TABLE IF NOT EXISTS factions (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      type TEXT,
      goal_public TEXT,
      goal_hidden TEXT,
      structure TEXT,
      leader TEXT,
      members TEXT,
      territories TEXT,
      resources TEXT,
      theme TEXT
    );

    -- Faction relationships (junction table)
    CREATE TABLE IF NOT EXISTS faction_relationships (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      faction_id TEXT NOT NULL,
      target_name TEXT NOT NULL,
      relationship_type TEXT NOT NULL,
      description TEXT,
      FOREIGN KEY (faction_id) REFERENCES factions(id)
    );

    -- Props
    CREATE TABLE IF NOT EXISTS props (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      type TEXT,
      description TEXT,
      significance TEXT,
      history TEXT,
      states TEXT
    );

    -- Narratives
    CREATE TABLE IF NOT EXISTS narratives (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      description TEXT,
      type TEXT,
      status TEXT
    );

    -- Plot points (child of narratives)
    CREATE TABLE IF NOT EXISTS plot_points (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      narrative_id TEXT NOT NULL,
      idx INTEGER NOT NULL,
      summary TEXT NOT NULL,
      characters TEXT,
      locations TEXT,
      FOREIGN KEY (narrative_id) REFERENCES narratives(id)
    );

    -- Structure nodes
    CREATE TABLE IF NOT EXISTS structure (
      id TEXT PRIMARY KEY,
      type TEXT NOT NULL,
      title TEXT NOT NULL,
      idx INTEGER NOT NULL,
      parent_id TEXT,
      summary TEXT,
      narratives TEXT,
      characters TEXT,
      locations TEXT
    );

    -- Entity mentions (graph data from context grabs)
    CREATE TABLE IF NOT EXISTS entity_mentions (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_id TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      entity_name TEXT NOT NULL,
      mention_count INTEGER DEFAULT 0,
      grab_count INTEGER DEFAULT 0,
      estimated_tokens INTEGER DEFAULT 0,
      importance_score REAL DEFAULT 0
    );

    -- Entity co-occurrences (who appears near whom)
    CREATE TABLE IF NOT EXISTS entity_co_occurrences (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_a TEXT NOT NULL,
      entity_a_type TEXT NOT NULL,
      entity_b TEXT NOT NULL,
      entity_b_type TEXT NOT NULL,
      co_occurrence_count INTEGER DEFAULT 1,
      sample_context TEXT
    );

    -- Graph computed signals (PageRank, centrality, communities)
    -- graph_mode: 'source' (bootstrap from raw text) or 'canon' (authored project body)
    CREATE TABLE IF NOT EXISTS graph_signals (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_id TEXT NOT NULL,
      entity_name TEXT NOT NULL,
      pagerank REAL DEFAULT 0,
      betweenness REAL DEFAULT 0,
      degree_centrality REAL DEFAULT 0,
      community_id TEXT,
      importance_composite REAL DEFAULT 0,
      graph_mode TEXT NOT NULL DEFAULT 'source'
    );

    -- Temporal positions (when entities appear in the story)
    CREATE TABLE IF NOT EXISTS temporal_positions (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_id TEXT NOT NULL,
      entity_name TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      first_offset INTEGER,
      last_offset INTEGER,
      peak_offset INTEGER,
      presence_ratio REAL DEFAULT 0,
      first_segment TEXT,
      peak_segment TEXT,
      last_segment TEXT
    );

    -- Scene co-presence (which entities share which scenes)
    CREATE TABLE IF NOT EXISTS scene_copresence (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      structure_id TEXT NOT NULL,
      structure_title TEXT,
      entity_id TEXT NOT NULL,
      entity_name TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      mention_count INTEGER DEFAULT 0
    );

    -- Dialogue stats (speaking patterns per character)
    CREATE TABLE IF NOT EXISTS dialogue_stats (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL,
      line_count INTEGER DEFAULT 0,
      word_count INTEGER DEFAULT 0,
      unique_addressees INTEGER DEFAULT 0,
      addressee_list TEXT
    );

    -- Dialogue edges (who talks to whom)
    CREATE TABLE IF NOT EXISTS dialogue_edges (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      speaker TEXT NOT NULL,
      addressee TEXT NOT NULL,
      exchange_count INTEGER DEFAULT 1,
      sample_context TEXT
    );

    -- Entity registry (confirmed entities from polish)
    CREATE TABLE IF NOT EXISTS entity_registry (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL UNIQUE,
      entity_type TEXT NOT NULL,
      confidence REAL DEFAULT 0,
      mention_count INTEGER DEFAULT 0,
      aliases TEXT,
      source_phase TEXT DEFAULT 'polish',
      registered_at TEXT DEFAULT (datetime('now')),
      updated_at TEXT DEFAULT (datetime('now'))
    );

    -- Entity profiles (field-by-field values with knowledge state tracking)
    CREATE TABLE IF NOT EXISTS entity_profiles (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      field_name TEXT NOT NULL,
      field_value TEXT,
      knowledge_state TEXT DEFAULT 'empty',
      graph_phase TEXT,
      source TEXT DEFAULT 'local',
      model TEXT,
      generated_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_name, field_name)
    );

    -- Emotion-tagged dialogue edges
    CREATE TABLE IF NOT EXISTS emotion_edges (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      speaker TEXT NOT NULL,
      addressee TEXT NOT NULL,
      emotion TEXT NOT NULL,
      confidence REAL DEFAULT 0,
      sample_context TEXT
    );

    -- Entity action triples (subject-verb-object)
    CREATE TABLE IF NOT EXISTS entity_actions (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL,
      verb TEXT NOT NULL,
      object TEXT,
      context TEXT,
      offset INTEGER
    );

    -- Reference resolution chains (pronoun → entity)
    CREATE TABLE IF NOT EXISTS reference_chains (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      pronoun TEXT NOT NULL,
      resolved_entity TEXT NOT NULL,
      offset INTEGER NOT NULL,
      confidence REAL DEFAULT 0,
      context TEXT
    );

    -- ═══════════════════════════════════════════════════════════
    -- NARRATIVE INTELLIGENCE TABLES
    -- ═══════════════════════════════════════════════════════════

    -- Narrative anchors — key story moments (turning points, climaxes, revelations)
    CREATE TABLE IF NOT EXISTS narrative_anchors (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      anchor_type TEXT NOT NULL,
      label TEXT NOT NULL,
      description TEXT,
      story_offset INTEGER,
      story_pct REAL,
      segment_name TEXT,
      characters_involved TEXT,
      tension_before REAL,
      tension_after REAL,
      computed_at TEXT DEFAULT (datetime('now'))
    );

    -- Character arcs — trajectory per character with milestone tracking
    CREATE TABLE IF NOT EXISTS character_arcs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL,
      arc_type TEXT,
      start_state TEXT,
      midpoint_state TEXT,
      end_state TEXT,
      trajectory REAL,
      intensity REAL,
      agency_score REAL,
      turning_point_offset INTEGER,
      turning_point_label TEXT,
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_name)
    );

    -- Story roles — functional narrative role per entity
    CREATE TABLE IF NOT EXISTS story_roles (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL,
      role_type TEXT NOT NULL,
      confidence REAL DEFAULT 0,
      evidence TEXT,
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_name, role_type)
    );

    -- Scene beats — what each scene does narratively
    CREATE TABLE IF NOT EXISTS scene_beats (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      scene_index INTEGER NOT NULL,
      scene_label TEXT,
      beat_type TEXT,
      tension_level REAL,
      dominant_emotion TEXT,
      entity_count INTEGER,
      dialogue_density REAL,
      computed_at TEXT DEFAULT (datetime('now'))
    );

    -- Thematic threads — themes mapped to characters and story positions
    CREATE TABLE IF NOT EXISTS thematic_threads (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      theme_name TEXT NOT NULL,
      description TEXT,
      characters_embodying TEXT,
      first_appearance_pct REAL,
      peak_pct REAL,
      progression TEXT,
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(theme_name)
    );

    -- Conflict pairs — tracked conflicts between entities
    CREATE TABLE IF NOT EXISTS conflict_pairs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_a TEXT NOT NULL,
      entity_b TEXT NOT NULL,
      conflict_type TEXT,
      intensity REAL,
      hostile_exchanges INTEGER DEFAULT 0,
      tense_exchanges INTEGER DEFAULT 0,
      resolution_type TEXT,
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_a, entity_b)
    );

    -- Tension curve — story-wide tension mapped by position
    CREATE TABLE IF NOT EXISTS tension_curve (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      position_pct REAL NOT NULL,
      tension_value REAL NOT NULL,
      segment_label TEXT,
      contributing_factors TEXT,
      computed_at TEXT DEFAULT (datetime('now'))
    );

    -- Narrative profile — dynamic story-level fields (mirrors entity_profiles pattern)
    CREATE TABLE IF NOT EXISTS narrative_profile (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      field_name TEXT NOT NULL,
      field_label TEXT,
      field_value TEXT,
      field_index INTEGER DEFAULT 0,
      story_pct_start REAL,
      story_pct_end REAL,
      characters_involved TEXT,
      tension_level REAL,
      beat_type TEXT,
      knowledge_state TEXT DEFAULT 'empty',
      source TEXT DEFAULT 'engine',
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(field_name)
    );

    -- Emotional throughline — dominant emotion per story slice
    CREATE TABLE IF NOT EXISTS emotional_throughline (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      position_pct REAL NOT NULL,
      hostile REAL DEFAULT 0,
      warm REAL DEFAULT 0,
      tense REAL DEFAULT 0,
      fearful REAL DEFAULT 0,
      playful REAL DEFAULT 0,
      reverent REAL DEFAULT 0,
      neutral REAL DEFAULT 0,
      dominant_emotion TEXT,
      segment_label TEXT,
      computed_at TEXT DEFAULT (datetime('now'))
    );

    -- Pacing rhythm — narrative density per story slice
    CREATE TABLE IF NOT EXISTS pacing_rhythm (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      position_pct REAL NOT NULL,
      entity_density REAL DEFAULT 0,
      dialogue_ratio REAL DEFAULT 0,
      action_density REAL DEFAULT 0,
      pace_score REAL DEFAULT 0,
      pace_label TEXT,
      segment_label TEXT,
      computed_at TEXT DEFAULT (datetime('now'))
    );

    -- Extraction log
    CREATE TABLE IF NOT EXISTS extraction_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      phase TEXT NOT NULL,
      entity_count INTEGER,
      tokens_used INTEGER,
      duration_ms INTEGER,
      extracted_at TEXT DEFAULT (datetime('now'))
    );

    -- ═══════════════════════════════════════════════════════════
    -- REACTIVITY TABLES — Dirty tracking & incremental recomputation
    -- ═══════════════════════════════════════════════════════════

    -- Change ledger — tracks mutations to detect what changed
    CREATE TABLE IF NOT EXISTS change_ledger (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      change_type TEXT NOT NULL,
      table_name TEXT,
      entity_name TEXT,
      field_name TEXT,
      old_value TEXT,
      new_value TEXT,
      impact_category INTEGER NOT NULL,
      processed INTEGER DEFAULT 0,
      created_at TEXT DEFAULT (datetime('now'))
    );

    -- Computation state — tracks hashes/counts of what was last computed against
    CREATE TABLE IF NOT EXISTS computation_state (
      key TEXT PRIMARY KEY,
      value TEXT,
      updated_at TEXT DEFAULT (datetime('now'))
    );
  `);

  return db;
}

/**
 * Migrate existing databases to include new schema columns.
 * Idempotent — safe to call multiple times on any DB.
 */
export function migrateSchema(db: Database.Database): void {
  // Migrate graph tables to new schema (M6 rework — modal graph engine)
  // Old tables had different column sets; drop and let graph-engine recreate
  try {
    const temporalCols = db.prepare('PRAGMA table_info(temporal_positions)').all() as Array<{ name: string }>;
    if (temporalCols.length > 0 && !temporalCols.some((c) => c.name === 'entity_id')) {
      db.exec('DROP TABLE IF EXISTS temporal_positions');
      db.exec('DROP TABLE IF EXISTS scene_copresence');
      db.exec('DROP TABLE IF EXISTS dialogue_stats');
      db.exec('DROP TABLE IF EXISTS dialogue_edges');
    }
  } catch { /* tables may not exist */ }

  try {
    const gsCols = db.prepare('PRAGMA table_info(graph_signals)').all() as Array<{ name: string }>;
    if (gsCols.length > 0 && !gsCols.some((c) => c.name === 'entity_id')) {
      db.exec('DROP TABLE IF EXISTS graph_signals');
    }
  } catch { /* table may not exist */ }

  // Add entity_registry table if missing
  db.exec(`
    CREATE TABLE IF NOT EXISTS entity_registry (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL UNIQUE,
      entity_type TEXT NOT NULL,
      confidence REAL DEFAULT 0,
      mention_count INTEGER DEFAULT 0,
      aliases TEXT,
      source_phase TEXT DEFAULT 'polish',
      registered_at TEXT DEFAULT (datetime('now')),
      updated_at TEXT DEFAULT (datetime('now'))
    );
  `);

  // Ensure entity_profiles table exists (may not exist in older DBs)
  db.exec(`
    CREATE TABLE IF NOT EXISTS entity_profiles (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      field_name TEXT NOT NULL,
      field_value TEXT,
      source TEXT DEFAULT 'template',
      model TEXT,
      knowledge_state TEXT DEFAULT 'empty',
      graph_phase TEXT,
      generated_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_name, field_name)
    );
  `);

  // entity_profiles migrations
  const hasEntityProfiles = db.prepare(
    "SELECT name FROM sqlite_master WHERE type='table' AND name='entity_profiles'"
  ).get();

  if (hasEntityProfiles) {
    // Add knowledge_state column if missing
    try {
      db.prepare('SELECT knowledge_state FROM entity_profiles LIMIT 0').run();
    } catch {
      db.exec(`ALTER TABLE entity_profiles ADD COLUMN knowledge_state TEXT DEFAULT 'empty'`);
    }

    // Add graph_phase column if missing
    try {
      db.prepare('SELECT graph_phase FROM entity_profiles LIMIT 0').run();
    } catch {
      db.exec(`ALTER TABLE entity_profiles ADD COLUMN graph_phase TEXT`);
    }

    // Fix legacy rows: API-generated fields → potential/source
    db.prepare(
      `UPDATE entity_profiles
       SET knowledge_state = 'potential', graph_phase = 'source'
       WHERE source = 'api' AND knowledge_state = 'empty' AND field_value IS NOT NULL`
    ).run();

    // Migrate graph_phase 'fuzzy' → 'source' (D3 rename)
    db.prepare(
      `UPDATE entity_profiles SET graph_phase = 'source' WHERE graph_phase = 'fuzzy'`
    ).run();
  }

  // Add graph_mode column to graph_signals if the table still exists (wasn't dropped above)
  try {
    db.prepare('SELECT graph_mode FROM graph_signals LIMIT 0').run();
  } catch {
    try {
      db.exec(`ALTER TABLE graph_signals ADD COLUMN graph_mode TEXT DEFAULT 'source'`);
    } catch { /* table was dropped and will be recreated by graph-engine */ }
  }

  // ─── Narrative intelligence tables ───────────────────────
  db.exec(`
    CREATE TABLE IF NOT EXISTS narrative_anchors (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      anchor_type TEXT NOT NULL, label TEXT NOT NULL, description TEXT,
      story_offset INTEGER, story_pct REAL, segment_name TEXT,
      characters_involved TEXT, tension_before REAL, tension_after REAL,
      computed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS character_arcs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL, arc_type TEXT,
      start_state TEXT, midpoint_state TEXT, end_state TEXT,
      trajectory REAL, intensity REAL, agency_score REAL,
      turning_point_offset INTEGER, turning_point_label TEXT,
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_name)
    );
    CREATE TABLE IF NOT EXISTS story_roles (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL, role_type TEXT NOT NULL,
      confidence REAL DEFAULT 0, evidence TEXT,
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_name, role_type)
    );
    CREATE TABLE IF NOT EXISTS scene_beats (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      scene_index INTEGER NOT NULL, scene_label TEXT,
      beat_type TEXT, tension_level REAL, dominant_emotion TEXT,
      entity_count INTEGER, dialogue_density REAL,
      computed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS thematic_threads (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      theme_name TEXT NOT NULL, description TEXT,
      characters_embodying TEXT, first_appearance_pct REAL, peak_pct REAL,
      progression TEXT, computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(theme_name)
    );
    CREATE TABLE IF NOT EXISTS conflict_pairs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_a TEXT NOT NULL, entity_b TEXT NOT NULL,
      conflict_type TEXT, intensity REAL,
      hostile_exchanges INTEGER DEFAULT 0, tense_exchanges INTEGER DEFAULT 0,
      resolution_type TEXT, computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_a, entity_b)
    );
    CREATE TABLE IF NOT EXISTS tension_curve (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      position_pct REAL NOT NULL, tension_value REAL NOT NULL,
      segment_label TEXT, contributing_factors TEXT,
      computed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS narrative_profile (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      field_name TEXT NOT NULL, field_label TEXT, field_value TEXT,
      field_index INTEGER DEFAULT 0, story_pct_start REAL, story_pct_end REAL,
      characters_involved TEXT, tension_level REAL, beat_type TEXT,
      knowledge_state TEXT DEFAULT 'empty', source TEXT DEFAULT 'engine',
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(field_name)
    );
    CREATE TABLE IF NOT EXISTS emotional_throughline (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      position_pct REAL NOT NULL,
      hostile REAL DEFAULT 0, warm REAL DEFAULT 0, tense REAL DEFAULT 0,
      fearful REAL DEFAULT 0, playful REAL DEFAULT 0, reverent REAL DEFAULT 0, neutral REAL DEFAULT 0,
      dominant_emotion TEXT, segment_label TEXT,
      computed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS pacing_rhythm (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      position_pct REAL NOT NULL,
      entity_density REAL DEFAULT 0, dialogue_ratio REAL DEFAULT 0,
      action_density REAL DEFAULT 0, pace_score REAL DEFAULT 0,
      pace_label TEXT, segment_label TEXT,
      computed_at TEXT DEFAULT (datetime('now'))
    );

    -- Reactivity tables
    CREATE TABLE IF NOT EXISTS change_ledger (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      change_type TEXT NOT NULL, table_name TEXT, entity_name TEXT,
      field_name TEXT, old_value TEXT, new_value TEXT,
      impact_category INTEGER NOT NULL, processed INTEGER DEFAULT 0,
      created_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS computation_state (
      key TEXT PRIMARY KEY, value TEXT,
      updated_at TEXT DEFAULT (datetime('now'))
    );
  `);
}

// ─── Insert helpers ────────────────────────────────────────────────

export function insertProject(db: Database.Database, name: string, sourceFile: string, scope?: string) {
  db.prepare(`INSERT OR REPLACE INTO project (id, name, source_file, scope) VALUES (1, ?, ?, ?)`)
    .run(name, sourceFile, scope ?? null);
}

export function insertWorldParams(db: Database.Database, params: Record<string, string | null>) {
  const cols = Object.keys(params);
  const placeholders = cols.map(() => '?').join(', ');
  const sql = `INSERT OR REPLACE INTO world_params (id, ${cols.join(', ')}) VALUES (1, ${placeholders})`;
  db.prepare(sql).run(...Object.values(params));
}

export function insertCharacter(db: Database.Database, char: Record<string, string | null>) {
  const cols = Object.keys(char);
  const placeholders = cols.map(() => '?').join(', ');
  db.prepare(`INSERT OR REPLACE INTO characters (${cols.join(', ')}) VALUES (${placeholders})`)
    .run(...Object.values(char));
}

export function insertCharacterRelationship(db: Database.Database, charId: string, target: string, type: string, desc?: string) {
  db.prepare(`INSERT INTO character_relationships (character_id, target_name, relationship_type, description) VALUES (?, ?, ?, ?)`)
    .run(charId, target, type, desc ?? null);
}

export function insertLocation(db: Database.Database, loc: Record<string, string | null>) {
  const cols = Object.keys(loc);
  const placeholders = cols.map(() => '?').join(', ');
  db.prepare(`INSERT OR REPLACE INTO locations (${cols.join(', ')}) VALUES (${placeholders})`)
    .run(...Object.values(loc));
}

export function insertFaction(db: Database.Database, fac: Record<string, string | null>) {
  const cols = Object.keys(fac);
  const placeholders = cols.map(() => '?').join(', ');
  db.prepare(`INSERT OR REPLACE INTO factions (${cols.join(', ')}) VALUES (${placeholders})`)
    .run(...Object.values(fac));
}

export function insertFactionRelationship(db: Database.Database, facId: string, target: string, type: string, desc?: string) {
  db.prepare(`INSERT INTO faction_relationships (faction_id, target_name, relationship_type, description) VALUES (?, ?, ?, ?)`)
    .run(facId, target, type, desc ?? null);
}

export function insertProp(db: Database.Database, prop: Record<string, string | null>) {
  const cols = Object.keys(prop);
  const placeholders = cols.map(() => '?').join(', ');
  db.prepare(`INSERT OR REPLACE INTO props (${cols.join(', ')}) VALUES (${placeholders})`)
    .run(...Object.values(prop));
}

export function insertNarrative(db: Database.Database, nar: Record<string, string | null>) {
  const cols = Object.keys(nar);
  const placeholders = cols.map(() => '?').join(', ');
  db.prepare(`INSERT OR REPLACE INTO narratives (${cols.join(', ')}) VALUES (${placeholders})`)
    .run(...Object.values(nar));
}

export function insertPlotPoint(db: Database.Database, narId: string, idx: number, summary: string, characters?: string, locations?: string) {
  db.prepare(`INSERT INTO plot_points (narrative_id, idx, summary, characters, locations) VALUES (?, ?, ?, ?, ?)`)
    .run(narId, idx, summary, characters ?? null, locations ?? null);
}

export function insertStructure(db: Database.Database, node: Record<string, string | number | null>) {
  const cols = Object.keys(node);
  const placeholders = cols.map(() => '?').join(', ');
  db.prepare(`INSERT OR REPLACE INTO structure (${cols.join(', ')}) VALUES (${placeholders})`)
    .run(...Object.values(node));
}

export function insertEntityMention(
  db: Database.Database,
  entityId: string, entityType: string, entityName: string,
  mentionCount: number, grabCount: number, estimatedTokens: number
) {
  db.prepare(
    `INSERT INTO entity_mentions (entity_id, entity_type, entity_name, mention_count, grab_count, estimated_tokens) VALUES (?, ?, ?, ?, ?, ?)`
  ).run(entityId, entityType, entityName, mentionCount, grabCount, estimatedTokens);
}

export function insertCoOccurrence(
  db: Database.Database,
  entityA: string, typeA: string,
  entityB: string, typeB: string,
  count: number, sampleContext?: string
) {
  db.prepare(
    `INSERT INTO entity_co_occurrences (entity_a, entity_a_type, entity_b, entity_b_type, co_occurrence_count, sample_context) VALUES (?, ?, ?, ?, ?, ?)`
  ).run(entityA, typeA, entityB, typeB, count, sampleContext ?? null);
}

export function updateImportanceScore(db: Database.Database, entityId: string, score: number) {
  db.prepare(`UPDATE entity_mentions SET importance_score = ? WHERE entity_id = ?`).run(score, entityId);
}

export function logExtraction(db: Database.Database, phase: string, entityCount: number, tokens: number, durationMs: number) {
  db.prepare(`INSERT INTO extraction_log (phase, entity_count, tokens_used, duration_ms) VALUES (?, ?, ?, ?)`)
    .run(phase, entityCount, tokens, durationMs);
}

// ─── Query helpers ─────────────────────────────────────────────────

export function getProject(db: Database.Database) {
  return db.prepare('SELECT * FROM project WHERE id = 1').get();
}

export function getWorldParams(db: Database.Database) {
  return db.prepare('SELECT * FROM world_params WHERE id = 1').get();
}

export function getAllCharacters(db: Database.Database) {
  return db.prepare('SELECT * FROM characters ORDER BY name').all();
}

export function getAllLocations(db: Database.Database) {
  return db.prepare('SELECT * FROM locations ORDER BY name').all();
}

export function getAllFactions(db: Database.Database) {
  return db.prepare('SELECT * FROM factions ORDER BY name').all();
}

export function getAllProps(db: Database.Database) {
  return db.prepare('SELECT * FROM props ORDER BY name').all();
}

export function getAllNarratives(db: Database.Database) {
  return db.prepare('SELECT * FROM narratives ORDER BY name').all();
}

export function getAllStructure(db: Database.Database) {
  return db.prepare('SELECT * FROM structure ORDER BY idx').all();
}

export function getExtractionLog(db: Database.Database) {
  return db.prepare('SELECT * FROM extraction_log ORDER BY extracted_at').all();
}

export function getCharacterRelationships(db: Database.Database, charId: string) {
  return db.prepare('SELECT * FROM character_relationships WHERE character_id = ?').all(charId);
}

export function getAllCharacterRelationships(db: Database.Database) {
  return db.prepare('SELECT * FROM character_relationships ORDER BY character_id').all();
}

export function getAllFactionRelationships(db: Database.Database) {
  return db.prepare('SELECT * FROM faction_relationships ORDER BY faction_id').all();
}

export function getEntityMentions(db: Database.Database) {
  return db.prepare('SELECT * FROM entity_mentions ORDER BY importance_score DESC').all();
}

export function getCoOccurrences(db: Database.Database) {
  return db.prepare('SELECT * FROM entity_co_occurrences ORDER BY co_occurrence_count DESC').all();
}

// ─── Graph insert helpers ─────────────────────────────────────────

export function insertGraphSignal(
  db: Database.Database,
  entityId: string, entityName: string,
  pagerank: number, betweenness: number, degreeCentrality: number,
  communityId: string, importanceComposite: number,
  graphMode: 'source' | 'canon' = 'source'
) {
  db.prepare(
    `INSERT INTO graph_signals (entity_id, entity_name, pagerank, betweenness, degree_centrality, community_id, importance_composite, graph_mode) VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
  ).run(entityId, entityName, pagerank, betweenness, degreeCentrality, communityId, importanceComposite, graphMode);
}

export function insertTemporalPosition(
  db: Database.Database,
  entityId: string, entityName: string, entityType: string,
  firstOffset: number, lastOffset: number, peakOffset: number,
  presenceRatio: number, firstSegment: string, peakSegment: string, lastSegment: string
) {
  db.prepare(
    `INSERT INTO temporal_positions (entity_id, entity_name, entity_type, first_offset, last_offset, peak_offset, presence_ratio, first_segment, peak_segment, last_segment) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  ).run(entityId, entityName, entityType, firstOffset, lastOffset, peakOffset, presenceRatio, firstSegment, peakSegment, lastSegment);
}

export function insertSceneCopresence(
  db: Database.Database,
  structureId: string, structureTitle: string,
  entityId: string, entityName: string, entityType: string,
  mentionCount: number
) {
  db.prepare(
    `INSERT INTO scene_copresence (structure_id, structure_title, entity_id, entity_name, entity_type, mention_count) VALUES (?, ?, ?, ?, ?, ?)`
  ).run(structureId, structureTitle, entityId, entityName, entityType, mentionCount);
}

export function insertDialogueStat(
  db: Database.Database,
  entityName: string, lineCount: number, wordCount: number,
  uniqueAddressees: number, addresseeList: string
) {
  db.prepare(
    `INSERT INTO dialogue_stats (entity_name, line_count, word_count, unique_addressees, addressee_list) VALUES (?, ?, ?, ?, ?)`
  ).run(entityName, lineCount, wordCount, uniqueAddressees, addresseeList);
}

export function insertDialogueEdge(
  db: Database.Database,
  speaker: string, addressee: string, exchangeCount: number, sampleContext: string
) {
  db.prepare(
    `INSERT INTO dialogue_edges (speaker, addressee, exchange_count, sample_context) VALUES (?, ?, ?, ?)`
  ).run(speaker, addressee, exchangeCount, sampleContext);
}

// ─── Graph query helpers ──────────────────────────────────────────

export function getGraphSignals(db: Database.Database) {
  return db.prepare('SELECT * FROM graph_signals ORDER BY importance_composite DESC').all();
}

export function getTemporalPositions(db: Database.Database) {
  return db.prepare('SELECT * FROM temporal_positions ORDER BY first_offset').all();
}

export function getSceneCopresence(db: Database.Database) {
  return db.prepare('SELECT * FROM scene_copresence ORDER BY structure_id, mention_count DESC').all();
}

export function getDialogueStats(db: Database.Database) {
  return db.prepare('SELECT * FROM dialogue_stats ORDER BY line_count DESC').all();
}

export function getDialogueEdges(db: Database.Database) {
  return db.prepare('SELECT * FROM dialogue_edges ORDER BY exchange_count DESC').all();
}

// ─── Profile/Enrichment insert helpers ──────────────────────────

export function insertEntityProfile(
  db: Database.Database,
  entityName: string, entityType: string, fieldName: string,
  fieldValue: string | null, source: string = 'local', model?: string,
  knowledgeState: string = 'potential', graphPhase?: string
) {
  db.prepare(
    `INSERT OR REPLACE INTO entity_profiles
     (entity_name, entity_type, field_name, field_value, knowledge_state, graph_phase, source, model, generated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))`
  ).run(entityName, entityType, fieldName, fieldValue, knowledgeState, graphPhase ?? null, source, model ?? null);
}

/**
 * Insert an empty template field for an entity.
 * Uses INSERT OR IGNORE — won't overwrite existing values.
 */
export function insertEntityTemplateField(
  db: Database.Database,
  entityName: string, entityType: string, fieldName: string
): void {
  db.prepare(
    `INSERT OR IGNORE INTO entity_profiles
     (entity_name, entity_type, field_name, field_value, knowledge_state, graph_phase, source, model)
     VALUES (?, ?, ?, NULL, 'empty', NULL, 'template', NULL)`
  ).run(entityName, entityType, fieldName);
}

export function insertEmotionEdge(
  db: Database.Database,
  speaker: string, addressee: string, emotion: string,
  confidence: number, sampleContext?: string
) {
  db.prepare(
    `INSERT INTO emotion_edges (speaker, addressee, emotion, confidence, sample_context) VALUES (?, ?, ?, ?, ?)`
  ).run(speaker, addressee, emotion, confidence, sampleContext ?? null);
}

export function insertEntityAction(
  db: Database.Database,
  entityName: string, verb: string, object: string | null,
  context?: string, offset?: number
) {
  db.prepare(
    `INSERT INTO entity_actions (entity_name, verb, object, context, offset) VALUES (?, ?, ?, ?, ?)`
  ).run(entityName, verb, object ?? null, context ?? null, offset ?? null);
}

export function insertReferenceChain(
  db: Database.Database,
  pronoun: string, resolvedEntity: string, offset: number,
  confidence: number, context?: string
) {
  db.prepare(
    `INSERT INTO reference_chains (pronoun, resolved_entity, offset, confidence, context) VALUES (?, ?, ?, ?, ?)`
  ).run(pronoun, resolvedEntity, offset, confidence, context ?? null);
}

// ─── Entity Registry helpers ────────────────────────────────────

export function insertEntityRegistration(
  db: Database.Database,
  entityName: string, entityType: string,
  confidence: number, mentionCount: number,
  aliases: string[], sourcePhase: string = 'polish'
): void {
  db.prepare(
    `INSERT OR REPLACE INTO entity_registry
     (entity_name, entity_type, confidence, mention_count, aliases, source_phase, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, datetime('now'))`
  ).run(entityName, entityType, confidence, mentionCount, aliases.join(','), sourcePhase);
}

export function getEntityRegistry(db: Database.Database) {
  return db.prepare('SELECT * FROM entity_registry ORDER BY entity_type, entity_name').all() as Array<{
    entity_name: string; entity_type: string; confidence: number;
    mention_count: number; aliases: string; source_phase: string;
  }>;
}

export function getRegisteredEntity(db: Database.Database, entityName: string) {
  return db.prepare('SELECT * FROM entity_registry WHERE entity_name = ?').get(entityName);
}

// ─── Profile/Enrichment query helpers ───────────────────────────

export function getEntityProfiles(db: Database.Database, entityName?: string) {
  if (entityName) {
    return db.prepare('SELECT * FROM entity_profiles WHERE entity_name = ? ORDER BY field_name').all(entityName);
  }
  return db.prepare('SELECT * FROM entity_profiles ORDER BY entity_name, field_name').all();
}

export function getEntityProfileField(db: Database.Database, entityName: string, fieldName: string) {
  return db.prepare('SELECT * FROM entity_profiles WHERE entity_name = ? AND field_name = ?').get(entityName, fieldName);
}

export function getEmotionEdges(db: Database.Database) {
  return db.prepare('SELECT * FROM emotion_edges ORDER BY confidence DESC').all();
}

export function getEntityActions(db: Database.Database, entityName?: string) {
  if (entityName) {
    return db.prepare('SELECT * FROM entity_actions WHERE entity_name = ? ORDER BY offset').all(entityName);
  }
  return db.prepare('SELECT * FROM entity_actions ORDER BY entity_name, offset').all();
}

export function getReferenceChains(db: Database.Database) {
  return db.prepare('SELECT * FROM reference_chains ORDER BY offset').all();
}

// ─── Bible summary ──────────────────────────────────────────────

// ─── Reactivity helpers ──────────────────────────────────────

export function insertChangeLedger(
  db: Database.Database,
  changeType: string, tableName: string | null,
  entityName: string | null, fieldName: string | null,
  oldValue: string | null, newValue: string | null,
  impactCategory: number
): void {
  db.prepare(
    `INSERT INTO change_ledger (change_type, table_name, entity_name, field_name, old_value, new_value, impact_category)
     VALUES (?, ?, ?, ?, ?, ?, ?)`
  ).run(changeType, tableName, entityName, fieldName, oldValue, newValue, impactCategory);
}

export function getUnprocessedChanges(db: Database.Database) {
  return db.prepare(
    'SELECT * FROM change_ledger WHERE processed = 0 ORDER BY created_at'
  ).all() as Array<{
    id: number; change_type: string; table_name: string | null;
    entity_name: string | null; field_name: string | null;
    old_value: string | null; new_value: string | null;
    impact_category: number; processed: number; created_at: string;
  }>;
}

export function markChangesProcessed(db: Database.Database, ids: number[]): void {
  if (ids.length === 0) return;
  const placeholders = ids.map(() => '?').join(',');
  db.prepare(`UPDATE change_ledger SET processed = 1 WHERE id IN (${placeholders})`).run(...ids);
}

export function setComputationState(db: Database.Database, key: string, value: string): void {
  db.prepare(
    `INSERT OR REPLACE INTO computation_state (key, value, updated_at) VALUES (?, ?, datetime('now'))`
  ).run(key, value);
}

export function getComputationState(db: Database.Database, key: string): string | null {
  const row = db.prepare('SELECT value FROM computation_state WHERE key = ?').get(key) as { value: string } | undefined;
  return row?.value ?? null;
}

export function getBibleSummary(db: Database.Database) {
  const chars = db.prepare('SELECT COUNT(*) as count FROM characters').get() as { count: number };
  const locs = db.prepare('SELECT COUNT(*) as count FROM locations').get() as { count: number };
  const facs = db.prepare('SELECT COUNT(*) as count FROM factions').get() as { count: number };
  const props = db.prepare('SELECT COUNT(*) as count FROM props').get() as { count: number };
  const nars = db.prepare('SELECT COUNT(*) as count FROM narratives').get() as { count: number };
  const structs = db.prepare('SELECT COUNT(*) as count FROM structure').get() as { count: number };
  const charRels = db.prepare('SELECT COUNT(*) as count FROM character_relationships').get() as { count: number };
  const facRels = db.prepare('SELECT COUNT(*) as count FROM faction_relationships').get() as { count: number };
  const coOccs = db.prepare('SELECT COUNT(*) as count FROM entity_co_occurrences').get() as { count: number };
  const log = db.prepare('SELECT SUM(tokens_used) as total_tokens, SUM(duration_ms) as total_ms FROM extraction_log').get() as { total_tokens: number; total_ms: number };

  return {
    characters: chars.count,
    locations: locs.count,
    factions: facs.count,
    props: props.count,
    narratives: nars.count,
    structure: structs.count,
    characterRelationships: charRels.count,
    factionRelationships: facRels.count,
    coOccurrences: coOccs.count,
    totalTokens: log.total_tokens ?? 0,
    totalDurationMs: log.total_ms ?? 0,
  };
}
