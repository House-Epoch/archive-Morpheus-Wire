/**
 * DB Manager — singleton managing the active project database lifecycle.
 * Only one project DB is open at a time.
 */
import Database from 'better-sqlite3';
import { join } from 'path';
import { app } from 'electron';
import { existsSync, mkdirSync, writeFileSync, readFileSync } from 'fs';

let activeDb: Database.Database | null = null;
let activeProjectId: string | null = null;
let activeProjectDir: string | null = null;

const DB_FILENAME = 'project.db';
const META_FILENAME = 'meta.json';

export function getProjectsDir(): string {
  const dir = join(app.getPath('userData'), 'projects');
  if (!existsSync(dir)) mkdirSync(dir, { recursive: true });
  return dir;
}

export function getProjectDir(projectId: string): string {
  return join(getProjectsDir(), projectId);
}

export function getDbPath(projectId: string): string {
  return join(getProjectDir(projectId), DB_FILENAME);
}

/**
 * Open a project's database. Closes any previously open DB.
 */
export function openProject(projectId: string): Database.Database {
  closeProject();

  const projectDir = getProjectDir(projectId);
  if (!existsSync(projectDir)) {
    throw new Error(`Project directory not found: ${projectDir}`);
  }

  const dbPath = join(projectDir, DB_FILENAME);
  const db = new Database(dbPath);
  db.pragma('journal_mode = WAL');
  db.pragma('foreign_keys = ON');

  activeDb = db;
  activeProjectId = projectId;
  activeProjectDir = projectDir;

  return db;
}

/**
 * Create a new project directory, DB, and metadata file.
 */
export function createProject(
  projectId: string,
  name: string,
  scope: string,
  initDbFn: (dbPath: string) => Database.Database,
  migrateFn: (db: Database.Database) => void,
  insertProjectFn: (db: Database.Database, name: string, sourceFile: string | null, scope: string, mediaType: string | null) => void,
): Database.Database {
  const projectDir = getProjectDir(projectId);
  if (!existsSync(projectDir)) mkdirSync(projectDir, { recursive: true });

  // Write metadata JSON
  const meta = {
    id: projectId,
    name,
    scope,
    createdAt: new Date().toISOString(),
  };
  writeFileSync(join(projectDir, META_FILENAME), JSON.stringify(meta, null, 2));

  // Initialize DB with engine's initDatabase + migrateSchema
  const dbPath = join(projectDir, DB_FILENAME);
  const db = initDbFn(dbPath);
  migrateFn(db);

  // Insert project row
  insertProjectFn(db, name, null, scope, null);

  // Set as active
  activeDb = db;
  activeProjectId = projectId;
  activeProjectDir = projectDir;

  return db;
}

/**
 * Close the active project database.
 */
export function closeProject(): void {
  if (activeDb) {
    try {
      activeDb.close();
    } catch {
      // DB may already be closed
    }
  }
  activeDb = null;
  activeProjectId = null;
  activeProjectDir = null;
}

/**
 * Get the active database. Throws if no project is open.
 */
export function getActiveDb(): Database.Database {
  if (!activeDb) {
    throw new Error('No project database is open');
  }
  return activeDb;
}

/**
 * Get the active database or null (for handlers that should gracefully return empty).
 */
export function getActiveDbOrNull(): Database.Database | null {
  return activeDb;
}

export function getActiveProjectId(): string | null {
  return activeProjectId;
}

export function getActiveProjectDir(): string | null {
  return activeProjectDir;
}

/**
 * Read project metadata from the meta.json file.
 */
export function readProjectMeta(projectId: string): {
  id: string;
  name: string;
  scope?: string;
  createdAt?: string;
} | null {
  const metaPath = join(getProjectDir(projectId), META_FILENAME);
  if (!existsSync(metaPath)) return null;
  try {
    return JSON.parse(readFileSync(metaPath, 'utf-8'));
  } catch {
    return null;
  }
}
