// Studio pipeline state on Supabase (service role only; tables and the studio-cache bucket: supabase/migrations/*_studio_runs.sql).
// Each factory keeps the call shape of its file twin, so the callers only pick one:
//   createRunJournal            -> createSupabaseRunJournal   (studio_pregraph_runs)
//   fileStateStore(dir, name)   -> createSupabaseStateStore   (studio_skill_state: graph note, mesh, investigator state)
//   Investigator JSONL log      -> createSupabaseLogSink      (studio_investigator_log)
//   cachedFile (comic pages)    -> cachedMediaFile            (studio_media_cache metadata + studio-cache bucket bytes)
// The client and the backend choice come from db/client.mjs (studioClient, studioBackend). Keys are never logged here.
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { RUN_ID_RE, assertRunId, checkpointView, reviveLoaded, storedCopy } from './run-journal.mjs';
import { EXT } from './media.mjs';

export const TABLES = { runs: 'studio_pregraph_runs', state: 'studio_skill_state', log: 'studio_investigator_log', media: 'studio_media_cache' };
export const CACHE_BUCKET = 'studio-cache';
const SAFE_ID = /^[A-Za-z0-9_.-]{1,160}$/;

const now = () => new Date().toISOString();
const plain = value => JSON.parse(JSON.stringify(value));
// The error keeps the operation name only: no row, key or URL goes into the message.
const dbError = op => Object.assign(new Error(`studio_db_${op}_failed`), { status: 502 });

/**
 * createSupabaseRunJournal({ client }) -> { save(state), load(), checkpointFor(state) }, the same contract as createRunJournal.
 * load() is async here (the file journal's load is synchronous): callers await it, which works for both.
 * save() copies the state at call time and writes in call order, so the last state wins.
 */
export function createSupabaseRunJournal({ client, table = TABLES.runs }) {
  let chain = Promise.resolve();
  const save = state => {
    assertRunId(state);
    const row = {
      id: state.id, user_id: String(state.user ?? ''), project_id: String(state.project ?? ''), status: String(state.status ?? ''),
      state: plain(storedCopy(state)), updated_at: now(),
    };
    const write = chain.then(async () => {
      const { error } = await client.from(table).upsert(row, { onConflict: 'id' });
      if (error) throw dbError('run_save');
    });
    chain = write.catch(() => {});
    return write;
  };
  const load = async () => {
    const { data, error } = await client.from(table).select('state').order('updated_at', { ascending: true });
    if (error) throw dbError('run_load');
    return (data ?? []).map(r => r.state).filter(s => s?.id).map(s => reviveLoaded(structuredClone(s)));
  };
  // One run by id, or null: a run the server swept from memory (finished over an hour ago) is still in the table.
  const get = async id => {
    if (!RUN_ID_RE.test(String(id))) return null;
    const { data, error } = await client.from(table).select('state').eq('id', id).maybeSingle();
    if (error) throw dbError('run_get');
    return data?.state?.id === id ? reviveLoaded(structuredClone(data.state)) : null;
  };
  // Whether this person ever ran a build on this project: the table outlives the sweep from memory.
  const triedBuild = async (user, project) => {
    const { data, error } = await client.from(table).select('id').eq('user_id', String(user)).eq('project_id', String(project));
    if (error) throw dbError('run_load');
    return (data ?? []).length > 0;
  };
  return { save, load, get, triedBuild, checkpointFor: state => checkpointView(state, save) };
}

/**
 * createSupabaseStateStore({ client, user, project, name }) -> { load(), save(state) }, the same contract as fileStateStore:
 * load() resolves null when nothing is stored; save() writes the whole state (saves run in call order).
 * name is the file-twin suffix: 'graph-note', 'graph-note.mesh' or 'investigator.state'.
 */
export function createSupabaseStateStore({ client, user, project, name, table = TABLES.state }) {
  let chain = Promise.resolve();
  return {
    async load() {
      const { data, error } = await client.from(table).select('state').eq('user_id', user).eq('project_id', project).eq('name', name).maybeSingle();
      if (error) throw dbError('state_load');
      return data?.state ?? null;
    },
    save(state) {
      const body = plain(state);   // copied now: later mutation of the live state does not change what is written
      const write = chain.then(async () => {
        const { error } = await client.from(table).upsert({ user_id: user, project_id: project, name, state: body, updated_at: now() }, { onConflict: 'user_id,project_id,name' });
        if (error) throw dbError('state_save');
      });
      chain = write.catch(() => {});
      return write;
    },
  };
}

/**
 * createSupabaseLogSink({ client, user, project }) -> sink(row). Replaces the Investigator's JSONL append: rows are inserted in
 * call order and never block the caller. A failed insert is counted in sink.errors (the file log never blocked either).
 */
export function createSupabaseLogSink({ client, user, project, table = TABLES.log }) {
  let chain = Promise.resolve();
  const sink = row => {
    const body = { user_id: user, project_id: project, at: row.at ?? now(), row: plain(row) };
    chain = chain.then(async () => {
      const { error } = await client.from(table).insert(body);
      if (error) throw dbError('log_write');
    }).catch(() => { sink.errors++; });
    return chain;
  };
  sink.errors = 0;
  return sink;
}

/**
 * cachedMediaFile({ client, user, project, media_id, mime_type, dir, download }) -> local file path, the cachedFile contract.
 * The bytes are kept in the studio-cache bucket at <user>/<project>/<media_id><ext>, the metadata in studio_media_cache. A miss
 * calls download(media_id) -> { bytes: Buffer, mime_type } (the caller does the delivery lookup and its retries), then stores it.
 * The returned file is a scratch copy written into dir (a temporary folder the caller creates and removes).
 */
export async function cachedMediaFile({ client, user, project, media_id, mime_type = null, dir, download, table = TABLES.media, bucket = CACHE_BUCKET }) {
  if (![user, project, media_id].every(v => typeof v === 'string' && SAFE_ID.test(v))) throw Object.assign(new Error('invalid_media'), { status: 400 });
  let stored;
  const { data: row, error } = await client.from(table).select('storage_path').eq('user_id', user).eq('project_id', project).eq('media_id', media_id).maybeSingle();
  if (error) throw dbError('media_lookup');
  if (row) stored = row;
  else {
    const got = await download(media_id);
    const type = got.mime_type || mime_type || '';
    const storage_path = `${user}/${project}/${media_id}${EXT[type] || EXT[mime_type] || ''}`;
    const { error: upError } = await client.storage.from(bucket).upload(storage_path, got.bytes, { contentType: type || 'application/octet-stream', upsert: true });
    if (upError) throw dbError('media_upload');
    const { error: saveError } = await client.from(table).upsert({
      user_id: user, project_id: project, media_id, storage_path, mime_type: type || null, byte_size: got.bytes.length, updated_at: now(),
    }, { onConflict: 'user_id,project_id,media_id' });
    if (saveError) throw dbError('media_save');
    stored = { storage_path };
  }
  const { data: blob, error: downError } = await client.storage.from(bucket).download(stored.storage_path);
  if (downError || !blob) throw dbError('media_download');
  await mkdir(dir, { recursive: true });
  const file = path.join(dir, path.basename(stored.storage_path));
  await writeFile(file, Buffer.from(await blob.arrayBuffer()));
  return file;
}
