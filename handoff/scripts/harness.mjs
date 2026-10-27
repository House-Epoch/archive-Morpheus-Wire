#!/usr/bin/env node
// Unified One-CLI Guided Testing & Every-Turn Dual Inspection Harness (PLAN-005 / PLAN-007 / TASK-216 / EXP-018)
// Usage:
//   node --env-file=.env handoff/scripts/harness.mjs status
//   node --env-file=.env handoff/scripts/harness.mjs setup ["Project Name"] [path/to/treatment.txt] [--no-wait]
//   node --env-file=.env handoff/scripts/harness.mjs inspect <project_id> [turns=4]
//   node --env-file=.env handoff/scripts/harness.mjs score <project_id>
//   node --env-file=.env handoff/scripts/harness.mjs restart

import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { API, api, chat, signIn } from './_studio.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const UI_ORIGIN = (process.env.STUDIO_UI || 'http://localhost:5911').replace(/\/+$/, '');

function candidateDataDirs() {
  const baseDirs = [];
  if (process.env.FILE_DIR) baseDirs.push(path.resolve(process.env.FILE_DIR));
  baseDirs.push(
    path.join(REPO_ROOT, '.data-loop'),
    path.join(REPO_ROOT, '.data'),
    path.resolve(REPO_ROOT, '..', 'worktree-chat-tune', '.data-loop'),
    path.resolve(REPO_ROOT, '..', 'worktree-chat-tune', '.data')
  );
  const dirs = [];
  for (const b of baseDirs) {
    dirs.push(b);
    dirs.push(path.join(b, 'chats'));
  }
  return [...new Set(dirs)].filter(d => existsSync(d));
}

function candidateExploreDirs() {
  const dirs = [];
  for (const d of candidateDataDirs()) {
    dirs.push(path.join(d, 'explore'));
  }
  dirs.push(path.join(REPO_ROOT, '.data', 'explore'));
  return [...new Set(dirs)].filter(d => existsSync(d));
}

function findLocalExplorePng(id) {
  for (const dir of candidateExploreDirs()) {
    try {
      for (const entry of readdirSync(dir, { withFileTypes: true })) {
        if (!entry.isDirectory()) continue;
        const p = path.join(dir, entry.name, `${id}.png`);
        if (existsSync(p)) return p;
      }
    } catch {}
  }
  return null;
}

function readExploreCostLogRows() {
  const byId = new Map();
  for (const dir of candidateExploreDirs()) {
    const logPath = path.join(dir, 'cost.log');
    if (!existsSync(logPath)) continue;
    try {
      const lines = readFileSync(logPath, 'utf8').split('\n');
      for (const l of lines) {
        if (!l.trim()) continue;
        try {
          const row = JSON.parse(l);
          if (row?.id) byId.set(row.id, row);
        } catch {}
      }
    } catch {}
  }
  return byId;
}

function findLocalChatJsonl(projectId) {
  let best = null;
  let bestMtime = -1;
  for (const dir of candidateDataDirs()) {
    try {
      for (const entry of readdirSync(dir, { withFileTypes: true })) {
        if (!entry.isDirectory()) continue;
        for (const name of [`${projectId}.jsonl`, `${projectId}_chat.jsonl`]) {
          const p = path.join(dir, entry.name, name);
          if (existsSync(p)) {
            const m = statSync(p).mtimeMs;
            if (m > bestMtime) {
              best = p;
              bestMtime = m;
            }
          }
        }
      }
    } catch {}
  }
  return best;
}

function listLocalChatProjects() {
  const found = new Map();
  for (const dir of candidateDataDirs()) {
    try {
      for (const entry of readdirSync(dir, { withFileTypes: true })) {
        if (!entry.isDirectory()) continue;
        const sub = path.join(dir, entry.name);
        for (const f of readdirSync(sub)) {
          if (!f.endsWith('.jsonl') || !f.startsWith('project_')) continue;
          const projId = f.endsWith('_chat.jsonl') ? f.slice(0, -'_chat.jsonl'.length) : f.slice(0, -'.jsonl'.length);
          const full = path.join(sub, f);
          const mtime = statSync(full).mtimeMs;
          if (!found.has(projId) || found.get(projId).mtime < mtime) {
            found.set(projId, { project_id: projId, path: full, mtime });
          }
        }
      }
    } catch {}
  }
  return [...found.values()].sort((a, b) => b.mtime - a.mtime);
}

function foldRawJsonlEntries(rows) {
  const folded = [];
  let pendingTools = [];
  const callArgsById = new Map();
  for (const row of rows) {
    if (row.role === 'assistant' && Array.isArray(row.tool_calls) && row.tool_calls.length > 0 && !String(row.content || '').trim()) {
      for (const tc of row.tool_calls) {
        let parsedArgs = {};
        try {
          parsedArgs = typeof tc.function?.arguments === 'string' ? JSON.parse(tc.function.arguments) : (tc.function?.arguments || {});
        } catch {}
        if (tc.id) callArgsById.set(tc.id, { name: tc.function?.name, args: parsedArgs });
      }
      continue;
    }
    if (row.role === 'tool') {
      const callMeta = callArgsById.get(row.tool_call_id) || {};
      let result = row.structured;
      if (!result && typeof row.content === 'string') {
        const m = row.content.match(/<tool_output>\s*([\s\S]*?)\s*<\/tool_output>/);
        if (m) {
          try { result = JSON.parse(m[1]); } catch {}
        }
      }
      pendingTools.push({
        name: row.name || callMeta.name || 'unknown',
        args: callMeta.args || {},
        ok: row.ok !== false,
        result: result || {},
      });
      continue;
    }
    if (row.role === 'assistant') {
      folded.push({
        ...row,
        tools: [...(row.tools || []), ...pendingTools],
      });
      pendingTools = [];
      continue;
    }
    folded.push(row);
  }
  return folded;
}

function readLocalMessages(projectId) {
  const file = findLocalChatJsonl(projectId);
  if (!file) return { file: null, messages: [] };
  const raw = readFileSync(file, 'utf8').trim();
  if (!raw) return { file, messages: [] };
  const rows = [];
  for (const line of raw.split('\n')) {
    if (!line.trim()) continue;
    try {
      rows.push(JSON.parse(line));
    } catch {}
  }
  return { file, messages: foldRawJsonlEntries(rows) };
}

async function fetchProjectMessages(token, projectId) {
  const local = readLocalMessages(projectId);
  if (token) {
    try {
      const remote = await api(token, '/chat?project=' + encodeURIComponent(projectId));
      const apiMsgs = remote?.messages ?? [];
      // The API's per-turn messages (text plus the turn's tools) are the shape every check reads; the raw store is the fallback.
      if (apiMsgs.length) return { source: 'api', messages: apiMsgs };
    } catch {}
  }
  return { source: local.file || 'none', messages: local.messages };
}

async function fetchStoryContextAndGraph(token, projectId) {
  const snapshot = {
    reachable: false,
    storyContext: null,
    graphNoteStatus: null,
    overview: null,
    characters: [],
    locations: [],
    props: [],
    styles: [],
    nodeDetails: [],
    error: null,
  };
  if (!token) {
    snapshot.error = 'No auth token available';
    return snapshot;
  }
  try {
    snapshot.storyContext = await api(token, '/story-context/' + encodeURIComponent(projectId)).catch(() => null);
    snapshot.graphNoteStatus = await api(token, '/graph-note/' + encodeURIComponent(projectId)).catch(() => null);

    const ovRes = await api(token, '/call', {
      method: 'POST',
      body: { service: 'sa', name: 'story_atom_projects', args: { action: 'open', project_id: projectId } },
    }).catch(() => null);
    if (ovRes) snapshot.overview = ovRes?.structuredContent ?? ovRes;

    for (const [kind, propName] of [['characters', 'characters'], ['locations', 'locations'], ['props', 'props'], ['media_style', 'styles']]) {
      const r = await api(token, '/call', {
        method: 'POST',
        body: { service: 'sa', name: 'story_atom_find', args: { project_id: projectId, query: '', kind } },
      }).catch(() => null);
      const data = r?.structuredContent ?? r;
      const nodes = Array.isArray(data?.nodes) ? data.nodes : [];
      snapshot[propName] = nodes;
      if (r) snapshot.reachable = true;
    }

    const inspectCandidates = [
      ...snapshot.characters.slice(0, 4).map(n => ({ kind: 'character', id: n.node ?? n.id ?? n.name, name: n.name ?? n.node })),
      ...snapshot.locations.slice(0, 3).map(n => ({ kind: 'location', id: n.node ?? n.id ?? n.name, name: n.name ?? n.node })),
      ...snapshot.styles.slice(0, 2).map(n => ({ kind: 'media_style', id: n.node ?? n.id ?? n.name, name: n.name ?? n.node })),
    ];
    for (const item of inspectCandidates) {
      if (!item.id) continue;
      const detailRes = await api(token, '/call', {
        method: 'POST',
        body: { service: 'sa', name: 'story_atom_node', args: { project_id: projectId, node: String(item.id) } },
      }).catch(() => null);
      const d = detailRes?.structuredContent ?? detailRes;
      if (d) {
        const nodeObj = d.node ?? d;
        const fields = nodeObj.fields ?? {};
        const populatedFields = Object.entries(fields)
          .filter(([, v]) => v !== null && v !== undefined && String(v).trim() !== '')
          .map(([k, v]) => `${k}: ${String(v).slice(0, 70)}`);
        const mediaLinks = d.media ?? nodeObj.media ?? nodeObj.references ?? [];
        snapshot.nodeDetails.push({
          kind: item.kind,
          id: item.id,
          name: nodeObj.name ?? item.name,
          description: String(nodeObj.description ?? '').slice(0, 100),
          populatedFields,
          mediaCount: Array.isArray(mediaLinks) ? mediaLinks.length : 0,
        });
      }
    }
  } catch (err) {
    snapshot.error = err.message;
  }
  return snapshot;
}

function parseJsonSafe(val) {
  if (!val) return null;
  if (typeof val === 'object') return val;
  if (typeof val === 'string') {
    try {
      return JSON.parse(val);
    } catch {
      return null;
    }
  }
  return null;
}

function normalizeToolCall(t) {
  const args = parseJsonSafe(t?.args) ?? t?.args ?? {};
  const out = parseJsonSafe(t?.out) ?? parseJsonSafe(t?.structured) ?? parseJsonSafe(t?.result) ?? {};
  const ok = t?.ok !== undefined ? Boolean(t.ok) : out?.ok !== undefined ? Boolean(out.ok) : !out?.error;
  return {
    name: t?.name ?? 'unknown',
    args,
    out,
    ok,
  };
}

function collectExploreIds(messages) {
  const costRows = readExploreCostLogRows();
  const ids = new Map();
  for (let i = 0; i < messages.length; i++) {
    const m = messages[i];
    const raw = JSON.stringify(m);
    const matches = raw.match(/\bex_[a-f0-9]{8,24}\b/g) || [];
    for (const id of matches) {
      const costRow = costRows.get(id);
      if (!ids.has(id)) {
        ids.set(id, {
          id,
          turnIndex: i,
          label: costRow?.label ?? null,
          prompt: costRow?.prompt ?? null,
          node: null,
        });
      }
    }
    for (const rawTool of m.tools ?? []) {
      const t = normalizeToolCall(rawTool);
      const opts = t.out?.explore ?? t.out?.options ?? [];
      const argOpts = Array.isArray(t.args?.options) ? t.args.options : [];
      for (let k = 0; k < opts.length; k++) {
        const opt = opts[k];
        const mUrl = String(opt?.image_url ?? opt?.url ?? opt?.id ?? '').match(/\b(ex_[a-f0-9]{8,24})\b/);
        if (mUrl) {
          const id = mUrl[1];
          const costRow = costRows.get(id);
          const argOpt = argOpts[k] ?? argOpts.find(ao => ao?.label === opt?.label);
          ids.set(id, {
            id,
            turnIndex: i,
            label: opt.label ?? costRow?.label ?? argOpt?.label ?? null,
            prompt: opt.prompt ?? costRow?.prompt ?? argOpt?.prompt ?? null,
            node: t.out?.node_name ?? t.out?.node ?? t.out?.node_id ?? t.args?.node ?? null,
          });
        }
      }
    }
  }
  return [...ids.values()];
}

async function auditExploreImages(token, exploreItems) {
  const results = [];
  for (const item of exploreItems) {
    let status = 0;
    let contentType = '';
    let bytes = 0;
    let presentedAck = false;
    const localPath = findLocalExplorePng(item.id);
    if (token) {
      try {
        const res = await fetch(`${API}/explore/${encodeURIComponent(item.id)}`, {
          headers: { Authorization: 'Bearer ' + token },
        });
        status = res.status;
        contentType = res.headers.get('content-type') || '';
        const buf = Buffer.from(await res.arrayBuffer());
        bytes = buf.length;
        if (res.ok) {
          const pres = await fetch(`${API}/explore/${encodeURIComponent(item.id)}/presented`, {
            method: 'POST',
            headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
            body: '{}',
          }).catch(() => null);
          presentedAck = Boolean(pres?.ok);
        }
      } catch (err) {
        contentType = `error: ${err.message}`;
      }
    }
    const promptStr = String(item.prompt ?? '');
    const hasEraOrSettingContext =
      !promptStr ||
      /\b(Story world|Era\/Period|Story settings|Ming|Qing|pavilion|canal|traditional|period-accurate|The story says:)\b/i.test(promptStr);
    results.push({
      ...item,
      status,
      contentType,
      bytes,
      presentedAck,
      localPath,
      hasEraOrSettingContext,
      ok: status === 200 && contentType.includes('image/png') && bytes > 1024,
    });
  }
  return results;
}

function readServerLogTail(limit = 25) {
  const logPaths = [
    ...candidateDataDirs().map(d => path.join(d, 'studio.err.log')),
    ...candidateDataDirs().map(d => path.join(d, 'server-3911.err.log')),
    path.join(REPO_ROOT, '.data', 'server-3911.err.log'),
  ];
  for (const p of logPaths) {
    if (!existsSync(p)) continue;
    try {
      const lines = readFileSync(p, 'utf8')
        .split('\n')
        .map(l => l.trim())
        .filter(l => l && /(turn_start|model_call|tool_call|reply_guard|turn_end|explore|error|listening)/i.test(l));
      if (lines.length) {
        return { path: p, lines: lines.slice(-limit) };
      }
    } catch {}
  }
  return { path: null, lines: [] };
}

async function cmdStatus() {
  console.log('=== MORPHEUS WIRE STUDIO: ONE-CLI HARNESS STATUS ===');
  let health = null;
  try {
    const r = await fetch(`${API}/health`);
    health = await r.json();
    console.log(`[API]    ${API}/health -> HTTP ${r.status} | model=${health.model} | effort=${health.effort} | openai=${health.openai}`);
  } catch (err) {
    console.log(`[API]    ${API}/health -> UNREACHABLE (${err.message})`);
  }

  try {
    const r = await fetch(UI_ORIGIN);
    console.log(`[UI]     ${UI_ORIGIN} -> HTTP ${r.status} (Studio frontend reachable)`);
  } catch (err) {
    console.log(`[UI]     ${UI_ORIGIN} -> UNREACHABLE (${err.message})`);
  }

  let token = null;
  try {
    token = await signIn();
    const p = await api(token, '/projects');
    const list = (p.projects ?? p ?? []).slice(0, 8);
    console.log(`[AUTH]   Signed in as dev test account | Remote projects (${list.length} shown):`);
    for (const proj of list) {
      console.log(`  - ${proj.project_id}  "${proj.name ?? ''}"  -> ${UI_ORIGIN}/#/studio/${proj.project_id}`);
    }
  } catch (err) {
    console.log(`[AUTH]   Remote project list skipped (${err.message})`);
  }

  const localProjs = listLocalChatProjects().slice(0, 8);
  console.log(`[LOCAL]  Recent local chat logs (${localProjs.length}):`);
  for (const lp of localProjs) {
    console.log(`  - ${lp.project_id}  (${path.basename(path.dirname(lp.path))}/${path.basename(lp.path)}) -> ${UI_ORIGIN}/#/studio/${lp.project_id}`);
  }
}

async function cmdSetup(args) {
  const noWait = args.includes('--no-wait');
  const cleanArgs = args.filter(a => a !== '--no-wait');
  const name = cleanArgs[0] || `Guided Loop - Orchid Gambit - ${new Date().toISOString().slice(0, 16).replace('T', ' ')}`;
  const file = cleanArgs[1] || path.join(HERE, '..', 'sample', 'orchids-gambit-treatment.txt');
  const text = await readFile(file, 'utf8');
  const token = await signIn();

  console.log(`=== STARTING STUDIO PROJECT SETUP ===`);
  console.log(`Name:   ${name}`);
  console.log(`Source: ${file} (${text.split(/\s+/).filter(Boolean).length} words)`);
  const started = await api(token, '/pregraph', { method: 'POST', body: { name, text } });
  console.log(`Build ID:    ${started.id}`);
  console.log(`Project ID:  ${started.project}`);
  console.log(`Browser URL: ${UI_ORIGIN}/#/studio/${started.project}`);

  if (noWait) {
    console.log(`(--no-wait specified; monitor build ticker live in browser at ${UI_ORIGIN}/#/studio/${started.project})`);
    return;
  }

  const t0 = Date.now();
  let last = '';
  for (;;) {
    await new Promise(r => setTimeout(r, 8000));
    const view = await api(token, '/pregraph/' + encodeURIComponent(started.id)).catch(e => ({ status: 'poll_error: ' + e.message }));
    const line = `${view.status}${view.step ? ' / ' + view.step : ''}${view.done !== undefined ? ' ' + view.done + '/' + (view.total ?? '?') : ''}`;
    if (line !== last) {
      console.log(`  [${Math.round((Date.now() - t0) / 1000)}s] ${line}`);
      last = line;
    }
    if (/^(done|failed|declined|expired|blocked)/.test(String(view.status))) break;
    if (Date.now() - t0 > 45 * 60 * 1000) {
      console.log('Still running after 45 min; check the Studio page.');
      break;
    }
  }
  console.log(`PROJECT_READY=${started.project}`);
  console.log(`BROWSER_URL=${UI_ORIGIN}/#/studio/${started.project}`);
}

async function gatherDiagnostics(projectId, turns = 4) {
  let token = null;
  // Local dev mode (start-studio.ps1 -Dev): the Studio takes no sign-in, so no cloud sign-in is made here either.
  if (process.env.STUDIO_DEV_NO_AUTH === '1') token = 'dev-no-auth';
  else try {
    token = await signIn();
  } catch {}
  const chatData = await fetchProjectMessages(token, projectId);
  const graph = await fetchStoryContextAndGraph(token, projectId);
  const exploreItems = collectExploreIds(chatData.messages);
  const exploreAudit = await auditExploreImages(token, exploreItems);
  const logTail = readServerLogTail(25);
  return { token, projectId, turns, chatData, graph, exploreAudit, logTail };
}

async function cmdInspect(projectId, turnsArg = '4') {
  if (!projectId) {
    console.error('Usage: node --env-file=.env handoff/scripts/harness.mjs inspect <project_id> [turns=4]');
    process.exit(1);
  }
  const turns = Math.max(1, Number(turnsArg) || 4);
  const diag = await gatherDiagnostics(projectId, turns);
  const msgs = diag.chatData.messages;

  console.log(`================================================================================`);
  console.log(`EVERY-TURN DUAL INSPECTION REPORT (RESULTS + MEDIA + STORY CACHE): ${projectId}`);
  console.log(`Browser URL: ${UI_ORIGIN}/#/studio/${projectId}`);
  console.log(`Chat Source: ${diag.chatData.source} (${msgs.length} total messages, showing last ${Math.min(turns, msgs.length)})`);
  console.log(`================================================================================\n`);

  console.log(`[1] TURN & TOOL EXECUTION AUDIT (SOCRATIC & SKILL COMPLIANCE)`);
  const recent = msgs.slice(-turns);
  if (!recent.length) {
    console.log(`  (No messages recorded yet)`);
  }
  for (let i = 0; i < recent.length; i++) {
    const m = recent[i];
    const idx = msgs.length - recent.length + i + 1;
    const wordCount = String(m.content ?? '').trim().split(/\s+/).filter(Boolean).length;
    const qCount = (String(m.content ?? '').match(/\?/g) || []).length;
    console.log(`  --- Turn #${idx} [${m.role.toUpperCase()}]${m.open ? ' (OPENING)' : ''} (words=${wordCount}, questions=${qCount}) ---`);
    if (Array.isArray(m.files) && m.files.length) {
      for (const f of m.files) {
        console.log(`    [Attachment] name="${f.name}" type=${f.type} size=${f.size} media_id=${f.media_id ?? 'NONE'} media_error=${f.media_error ?? 'none'}`);
      }
    }
    if (Array.isArray(m.tools) && m.tools.length) {
      for (const rawTool of m.tools) {
        const t = normalizeToolCall(rawTool);
        const st = t.out ?? {};
        const summaryParts = [];
        if (st.mode) summaryParts.push(`mode=${st.mode}`);
        if (st.node_name || st.node || st.node_id) summaryParts.push(`node="${st.node_name ?? st.node ?? st.node_id}"`);
        if (st.note_id) summaryParts.push(`note_id=${st.note_id}`);
        if (Array.isArray(st.explore)) summaryParts.push(`explore_ids=[${st.explore.map(e => e.id).join(',')}]`);
        if (Array.isArray(st.options)) summaryParts.push(`options=${st.options.length}`);
        if (st.workspace_id) summaryParts.push(`workspace_id=${st.workspace_id}`);
        if (st.error) summaryParts.push(`error=${st.error}`);
        console.log(`    [Tool] ${t.name}(${JSON.stringify(t.args)}) -> ok=${t.ok} ${summaryParts.join(' ')}`);
      }
    }
    if (Array.isArray(m.tell) && m.tell.length) {
      console.log(`    [Tell] ${m.tell.join(' | ')}`);
    }
    console.log(`    ${String(m.content ?? '').replace(/\n/g, '\n    ')}\n`);
  }

  console.log(`[2] STORY KNOWLEDGE, CACHING & RECACHING AUDIT (L1-L6 + SOURCE + INBOX)`);
  const g = diag.graph;
  const sc = g.storyContext;
  if (sc) {
    console.log(`  Story Cache State: cachedAt=${sc.cachedAt} | recacheCount=${sc.recacheCount} | hasSource=${sc.hasSource} (${sc.sourceWords ?? 0} words)`);
    console.log(`  World/Era/Setting Context: ${sc.worldSummary || '(none extracted yet)'}`);
    console.log(`  Media Style (L6): ${sc.styleLine || '(not set yet)'}`);
  } else {
    console.log(`  Story Cache Endpoint (/studio-api/story-context/${projectId}): not loaded yet (restart API if updated)`);
  }
  if (g.graphNoteStatus) {
    console.log(`  Graph Note Inbox Loop: running=${Boolean(g.graphNoteStatus.running)} | settled=${Boolean(g.graphNoteStatus.settled)} | queue=${g.graphNoteStatus.queue ?? 0}`);
  }
  const charNames = g.characters.map(n => n.name ?? n.node).filter(Boolean);
  const locNames = g.locations.map(n => n.name ?? n.node).filter(Boolean);
  const propNames = g.props.map(n => n.name ?? n.node).filter(Boolean);
  const styleNames = g.styles.map(n => n.name ?? n.node).filter(Boolean);
  console.log(`  Characters (${g.characters.length}): ${charNames.join(', ') || '-'}`);
  console.log(`  Locations  (${g.locations.length}): ${locNames.join(', ') || '-'}`);
  console.log(`  Props      (${g.props.length}): ${propNames.join(', ') || '-'}`);
  console.log(`  Styles L6  (${g.styles.length}): ${styleNames.join(', ') || '-'}`);
  if (g.overview) {
    const tpCount = g.overview.time_points?.length ?? g.overview.time_points ?? g.overview.time_point_count ?? 'n/a';
    const wsCount = g.overview.workspaces?.length ?? g.overview.workspace_count ?? 'n/a';
    console.log(`  Overview: time_points=${tpCount} | workspaces=${wsCount}`);
  }
  if (g.nodeDetails.length) {
    console.log(`  Sampled Node Fields & Linked Media:`);
    for (const nd of g.nodeDetails) {
      console.log(`    - [${nd.kind}] ${nd.name} (${nd.id}): desc="${nd.description}" fields=[${nd.populatedFields.join('; ') || 'none'}] media_links=${nd.mediaCount}`);
    }
  }
  console.log('');

  console.log(`[3] VISUAL MEDIA INSPECTION MANIFEST (EXPLORATIVE SKETCHES + PROMPTS + FILE PATHS)`);
  if (!diag.exploreAudit.length) {
    console.log(`  (No ex_* sketch images referenced in this conversation yet)`);
  } else {
    for (const ex of diag.exploreAudit) {
      console.log(`  - ${ex.id} [turn #${ex.turnIndex + 1}] node="${ex.node ?? '-'}" label="${ex.label ?? '-'}"`);
      console.log(`      HTTP: ${ex.status} (${ex.contentType}, ${ex.bytes} bytes) | /presented ack=${ex.presentedAck} | [${ex.ok ? 'OK' : 'FAIL'}]`);
      console.log(`      File Path (open/read to inspect visual content): ${ex.localPath ?? 'not found on local disk'}`);
      console.log(`      OpenAI Prompt: ${ex.prompt ? `"${ex.prompt}"` : '(prompt recorded prior to cost.log prompt tracking)'}`);
      console.log(`      Era/Setting Grounded Check: ${ex.hasEraOrSettingContext ? 'PASS (grounded in story context)' : 'WARN (prompt lacks explicit story/era grounding)'}`);
    }
  }
  console.log('');

  console.log(`[4] MEDIA, INBOX & WORKSPACE TASKS AUDIT`);
  const allTools = msgs.flatMap((m, idx) => (m.tools ?? []).map(raw => ({ ...normalizeToolCall(raw), turn: idx + 1 })));
  const allFiles = msgs.flatMap((m, idx) => (m.files ?? []).map(f => ({ ...f, turn: idx + 1 })));
  const inboxWrites = allTools.filter(t => (t.name === 'fill_fields' && t.args?.action === 'write') || t.name === 'graph_note');
  const workspaceCalls = allTools.filter(t => t.name === 'workspace' || t.args?.scope === 'workspace');
  const mediaCalls = allTools.filter(t => /image|media|video|storyboard|shot|build|wave|cover/i.test(t.name));
  console.log(`  Uploaded Attachments (${allFiles.length}): ${allFiles.map(f => `${f.name} (media_id=${f.media_id ?? 'NONE'}, err=${f.media_error ?? 'none'})`).join('; ') || 'none'}`);
  console.log(`  Graph / Inbox Write Calls (${inboxWrites.length}): ${inboxWrites.map(w => `turn #${w.turn} ${w.name}(${w.args?.node ?? w.args?.kind ?? ''}) ok=${w.ok} note_id=${w.out?.note_id ?? w.out?.id ?? '-'}`).join('; ') || 'none'}`);
  console.log(`  Workspace Tool Calls (${workspaceCalls.length}): ${workspaceCalls.map(w => `turn #${w.turn} ok=${w.ok}`).join(', ') || 'none'}`);
  console.log(`  Media/Build Tool Calls (${mediaCalls.length}): ${mediaCalls.map(m => `turn #${m.turn} ${m.name} ok=${m.ok}`).join(', ') || 'none'}`);
  console.log('');

  console.log(`[5] RECENT SERVER LOG TAIL (${diag.logTail.path ?? 'no log file found'})`);
  if (!diag.logTail.lines.length) {
    console.log(`  (No matching log lines found)`);
  } else {
    for (const line of diag.logTail.lines.slice(-15)) {
      console.log(`  ${line}`);
    }
  }
}

export function evaluateProjectScorecard(diag) {
  const msgs = diag.chatData.messages;
  const assistantMsgs = msgs.filter(m => m.role === 'assistant');
  // Checks 1 and 2 read replies with words; a turn's tool-only entry is not a reply.
  const replies = assistantMsgs.filter(m => String(m.content ?? '').trim());
  const checks = [];

  // 1. ui_clean_language
  const leakedTokens = [];
  for (let i = 0; i < replies.length; i++) {
    const text = String(replies[i].content ?? '');
    const idMatch = text.match(/\b(project_[a-z0-9_]+|ex_[a-z0-9_]+|media_[a-z0-9_]+|inbox_[a-z0-9_]+|node_[a-z0-9_]+|fill_fields|story_atom_[a-z_]+|graph_note|request_image)\b/i);
    if (idMatch) leakedTokens.push(`msg#${i + 1}: "${idMatch[0]}"`);
    const jargonMatch = text.match(/\b(graphs?|nodes?|pipeline|director|boards?)\b/i);
    if (jargonMatch) leakedTokens.push(`msg#${i + 1} jargon: "${jargonMatch[0]}"`);
  }
  checks.push({
    id: 'ui_clean_language',
    status: assistantMsgs.length === 0 ? 'WARN' : leakedTokens.length === 0 ? 'PASS' : 'FAIL',
    detail:
      assistantMsgs.length === 0
        ? 'No assistant messages yet'
        : leakedTokens.length === 0
        ? `Clean UI language across ${assistantMsgs.length} assistant replies (0 leaked IDs/tool names/jargon)`
        : `Leaked internal tokens: ${leakedTokens.join(', ')}`,
  });

  // 2. guided_momentum
  const deadEndTurns = [];
  for (let i = 0; i < replies.length; i++) {
    const text = String(replies[i].content ?? '').trim();
    const hasQuestionOrInvite = /\?|\b(tell me|let me know|share|upload|pick|choose|which|what|how|shall we|want to|would you like)\b/i.test(text);
    if (!hasQuestionOrInvite) deadEndTurns.push(`assistant#${i + 1}`);
  }
  checks.push({
    id: 'guided_momentum',
    status: assistantMsgs.length === 0 ? 'WARN' : deadEndTurns.length === 0 ? 'PASS' : 'FAIL',
    detail:
      assistantMsgs.length === 0
        ? 'No assistant messages yet'
        : deadEndTurns.length === 0
        ? `All ${assistantMsgs.length} assistant turns proactively guide the user with a question or next step`
        : `Turns lacking a guiding question/invitation: ${deadEndTurns.join(', ')}`,
  });

  // 3. story_knowledge_and_cache
  const g = diag.graph;
  const sc = g.storyContext;
  const hasGraphNodes = g.characters.length > 0 || g.locations.length > 0;
  const hasWorldContext = Boolean(sc?.worldSummary || sc?.hasSource || hasGraphNodes);
  checks.push({
    id: 'story_knowledge_and_cache',
    status: hasWorldContext ? 'PASS' : 'WARN',
    detail: hasWorldContext
      ? `Story context active (chars=${g.characters.length}, locs=${g.locations.length}, props=${g.props.length}, recaches=${sc?.recacheCount ?? 0}, world="${(sc?.worldSummary || 'from graph').slice(0, 80)}")`
      : 'No story source or graph nodes cached yet',
  });

  // 4. graph_skill_execution
  const unbackedSaveClaims = [];
  const writeCalls = [];
  for (let i = 0; i < assistantMsgs.length; i++) {
    const m = assistantMsgs[i];
    const text = String(m.content ?? '');
    const tools = (m.tools ?? []).map(normalizeToolCall);
    for (const t of tools) {
      if (
        (t.name === 'fill_fields' && t.args?.action === 'write' && t.ok) ||
        (t.name === 'graph_note' && t.ok) ||
        (t.name === 'patch' && t.ok)
      ) {
        writeCalls.push(`${t.name}(${t.args?.node ?? t.args?.target ?? ''})`);
      }
    }
    const strippedNegations = text.replace(/\b(?:haven['’]t|have\s+not|hasn['’]t|did\s+not|didn['’]t|not\s+yet|never|no)\s+(?:\w+\s+){0,3}(?:saved|added|recorded)\b/gi, '');
    if (/\b(?:I(?:'ve|\s+have)\s+(?:saved|added|recorded)|saved\s+(?:that|this|it|your|to\s+the\s+story)|added\s+to\s+the\s+story|recorded\s+in\s+the\s+story)\b/i.test(strippedNegations)) {
      const hasWrite = tools.some(t => t.ok && (t.name === 'fill_fields' || t.name === 'graph_note' || t.name === 'patch'));
      if (!hasWrite) unbackedSaveClaims.push(`assistant#${i + 1}`);
    }
  }
  checks.push({
    id: 'graph_skill_execution',
    status: unbackedSaveClaims.length > 0 ? 'FAIL' : hasGraphNodes ? 'PASS' : 'WARN',
    detail:
      unbackedSaveClaims.length > 0
        ? `Unbacked save claims without write tool execution in ${unbackedSaveClaims.join(', ')}`
        : `Graph has ${g.characters.length} characters, ${g.locations.length} locations, ${g.props.length} props | verified write calls: ${writeCalls.length} (${writeCalls.join(', ') || 'none yet'})`,
  });

  // 5. explorative_images_health
  const exAudit = diag.exploreAudit;
  const brokenEx = exAudit.filter(x => !x.ok);
  const failedExploreTools = assistantMsgs
    .flatMap(m => (m.tools ?? []).map(normalizeToolCall))
    .filter(t => t.name === 'fill_fields' && t.args?.action === 'explore' && !t.ok);
  checks.push({
    id: 'explorative_images_health',
    status:
      brokenEx.length > 0 || failedExploreTools.length > 0
        ? 'FAIL'
        : exAudit.length > 0
        ? 'PASS'
        : 'WARN',
    detail:
      brokenEx.length > 0
        ? `${brokenEx.length}/${exAudit.length} explore images failed HTTP 200 image/png check: ${brokenEx.map(b => `${b.id}(HTTP ${b.status})`).join(', ')}`
        : failedExploreTools.length > 0
        ? `fill_fields(explore) tool call failed (${failedExploreTools.map(f => f.out?.error ?? 'error').join(', ')})`
        : exAudit.length > 0
        ? `All ${exAudit.length} explorative sketch images return HTTP 200 image/png & /presented ack (${exAudit.map(e => `${e.id}:${Math.round(e.bytes / 1024)}KB`).join(', ')})`
        : 'No explore sketch cards generated in this conversation yet (run Stage G3)',
  });

  // 6. workspace_and_media_tasks
  const allFiles = msgs.flatMap(m => m.files ?? []);
  // Only images go to Morpheus Wire; a PDF or a text script stays a Studio attachment by design.
  const failedUploads = allFiles.filter(f => /^image\//.test(String(f.type ?? '')) && (!f.media_id || f.media_error));
  const allTools = assistantMsgs.flatMap(m => (m.tools ?? []).map(normalizeToolCall));
  const wsTools = allTools.filter(t => t.name === 'workspace' || t.args?.scope === 'workspace');
  const mediaTools = allTools.filter(t => /request_image|generate_image|media|storyboard|shot|build|wave|cover/i.test(t.name));
  checks.push({
    id: 'workspace_and_media_tasks',
    status:
      failedUploads.length > 0
        ? 'FAIL'
        : wsTools.length > 0 || mediaTools.length > 0 || allFiles.some(f => f.media_id)
        ? 'PASS'
        : 'WARN',
    detail:
      failedUploads.length > 0
        ? `Attachment upload failed media reservation: ${failedUploads.map(f => `${f.name}(${f.media_error ?? 'no_media_id'})`).join(', ')}`
        : `Attachments with media_id: ${allFiles.filter(f => f.media_id).length} | Workspace calls: ${wsTools.length} | Media task calls: ${mediaTools.length}`,
  });

  // 7. turn_latency_and_guards
  const timeoutReplies = [];
  for (let i = 0; i < assistantMsgs.length; i++) {
    const text = String(assistantMsgs[i].content ?? '');
    if (/ran out of time/i.test(text)) timeoutReplies.push(`assistant#${i + 1}`);
  }
  checks.push({
    id: 'turn_latency_and_guards',
    status: timeoutReplies.length > 0 ? 'FAIL' : assistantMsgs.length > 0 ? 'PASS' : 'WARN',
    detail:
      timeoutReplies.length > 0
        ? `Timeout fallback text appeared in ${timeoutReplies.join(', ')}`
        : `Zero timeout fallback replies across ${assistantMsgs.length} assistant turns`,
  });

  return checks;
}

async function cmdScore(projectId) {
  if (!projectId) {
    console.error('Usage: node --env-file=.env handoff/scripts/harness.mjs score <project_id>');
    process.exit(1);
  }
  const diag = await gatherDiagnostics(projectId, 20);
  const checks = evaluateProjectScorecard(diag);
  console.log(`================================================================================`);
  console.log(`7-AXIS GUIDED HARNESS SCORECARD: ${projectId}`);
  console.log(`Browser URL: ${UI_ORIGIN}/#/studio/${projectId}`);
  console.log(`================================================================================`);
  let fails = 0;
  let warns = 0;
  for (const c of checks) {
    if (c.status === 'FAIL') fails++;
    if (c.status === 'WARN') warns++;
    console.log(`[${c.status.padEnd(4)}] ${c.id.padEnd(28)} | ${c.detail}`);
  }
  console.log(`--------------------------------------------------------------------------------`);
  console.log(`SUMMARY: ${checks.length - fails - warns} PASS, ${warns} WARN, ${fails} FAIL`);
  if (fails > 0) process.exitCode = 1;
}

async function cmdRestart() {
  console.log('=== RESTARTING STUDIO API SERVER (PORT 3911) ===');
  if (process.platform === 'win32') {
    const ps1 = path.join(HERE, 'start-studio.ps1');
    const r = spawnSync('powershell', ['-ExecutionPolicy', 'Bypass', '-File', ps1, 'api'], {
      cwd: REPO_ROOT,
      stdio: 'inherit',
    });
    if (r.status !== 0) console.warn(`start-studio.ps1 exited with status ${r.status}`);
  } else {
    const sh = path.join(HERE, 'start-studio.sh');
    const r = spawnSync('bash', [sh, 'api'], {
      cwd: REPO_ROOT,
      stdio: 'inherit',
    });
    if (r.status !== 0) console.warn(`start-studio.sh exited with status ${r.status}`);
  }

  for (let i = 0; i < 15; i++) {
    try {
      const res = await fetch(`${API}/health`);
      if (res.ok) {
        const h = await res.json();
        console.log(`[READY] ${API}/health -> model=${h.model} effort=${h.effort} openai=${h.openai}`);
        return;
      }
    } catch {}
    await new Promise(r => setTimeout(r, 1000));
  }
  console.error('[ERROR] Studio API did not respond healthy within 15s.');
  process.exit(1);
}

async function cmdChat(args) {
  const projectId = args[0] || latestProjectId();
  if (!projectId) {
    console.error('Usage: node --env-file=.env handoff/scripts/harness.mjs chat <project_id> "<text>" [--source "<text>"] [--upload <path>]');
    process.exit(1);
  }
  let text = '';
  let sourceText = null;
  let uploadPath = null;
  for (let i = 1; i < args.length; i++) {
    if (args[i] === '--source' && args[i + 1]) {
      sourceText = args[++i];
    } else if (args[i] === '--upload' && args[i + 1]) {
      uploadPath = args[++i];
    } else if (!text) {
      text = args[i];
    } else {
      text += ' ' + args[i];
    }
  }
  const token = await signIn();
  const files = [];
  if (uploadPath) {
    const abs = path.resolve(uploadPath);
    const bytes = readFileSync(abs);
    const ext = path.extname(abs).toLowerCase();
    const mime = ext === '.jpg' || ext === '.jpeg' ? 'image/jpeg' : ext === '.webp' ? 'image/webp' : 'image/png';
    const upRes = await fetch(`${API}/attachments?project=${encodeURIComponent(projectId)}&name=${encodeURIComponent(path.basename(abs))}`, {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': mime },
      body: bytes,
    });
    const upJson = await upRes.json();
    if (!upRes.ok || !upJson.id) throw new Error(`Attachment upload failed: ${JSON.stringify(upJson)}`);
    console.log(`[UPLOAD] id=${upJson.id} media_id=${upJson.media_id || 'none'} name=${upJson.name}`);
    files.push(upJson.id);
  }
  const body = { project: projectId, text };
  if (files.length) body.files = files;
  if (sourceText) body.source = { name: 'story-seed.txt', text: sourceText };
  console.log(`[CHAT -> ${projectId}] ${text}`);
  const res = await chat(token, body);
  console.log(`[REPLY (${res.ms}ms, HTTP ${res.status})]:\n${res.reply}\n`);
  const exIds = [...new Set([...String(res.reply || '').matchAll(/\bex_[a-zA-Z0-9]+\b/g)].map(m => m[0]))];
  if (exIds.length > 0) {
    await api(token, `/explore-image/${encodeURIComponent(projectId)}/presented`, {
      method: 'POST',
      body: { ids: exIds },
    }).catch(() => {});
    console.log(`[PRESENTED ACK] Marked ${exIds.length} explore sketch(es) presented: ${exIds.join(', ')}\n`);
  }
  await cmdInspect(projectId, 2);
}

const [sub, ...rest] = process.argv.slice(2);
switch (sub) {
  case 'status':
    await cmdStatus();
    break;
  case 'setup':
    await cmdSetup(rest);
    break;
  case 'chat':
    await cmdChat(rest);
    break;
  case 'inspect':
    await cmdInspect(rest[0], rest[1]);
    break;
  case 'score':
    await cmdScore(rest[0]);
    break;
  case 'restart':
    await cmdRestart();
    break;
  default:
    console.log(`Usage: node --env-file=.env handoff/scripts/harness.mjs <subcommand>
Subcommands:
  status                         Check API (3911), UI (5911), model/effort, and list recent projects
  setup [name] [file] [--no-wait] Create/build a project from a treatment and print its Browser URL
  chat <project_id> "<text>" [--source "<text>"] [--upload <path>] Send a live chat turn + run Every-Turn Dual Inspection
  inspect <project_id> [turns=4] Every-Turn Dual Inspection: chat turns, tool payloads, story cache, explore PNGs + prompts
  score <project_id>             Run the 7-axis automated verification scorecard (PASS/WARN/FAIL)
  restart                        Restart the Studio API server and wait for /studio-api/health`);
    if (sub) process.exit(1);
}
