// Transaction evaluator. Python holds the project writer lock, supplies canonical
// rows, and commits the returned rows plus graph projections in one file replace.
// The upstream memory store is a transaction working set, never durable storage.
import {readFileSync} from 'node:fs';
import {createMemoryStore} from './service/sa/store/memory.mjs';
import {TABLES} from './service/sa/store/tables.mjs';
import * as projects from './service/sa/projects.mjs';
import * as pass from './service/sa/pass.mjs';
import * as reads from './service/sa/reads.mjs';
import * as workspaces from './service/sa/workspaces.mjs';
import * as flags from './service/sa/flags.mjs';
import {startIngest, settled, readRun, listRuns} from './service/sa/runs.mjs';
import {withContinuation, withRejectedChange} from './service/sa/continuation.mjs';
import {rebaseForm, requiredMedia, linkMedia, frameFlag} from './service/sa/media.mjs';
import {staleSet} from './service/sa/stale.mjs';
import {buildForm} from './service/sa/forms.mjs';
import {loadGraph} from './service/sa/validator.mjs';

export async function evaluate(input) {
  const store = createMemoryStore();
  for (const [table, rows] of Object.entries(input.tables || {})) {
    if (!Object.hasOwn(TABLES, table)) throw new Error('UNKNOWN_TABLE');
    for (const row of rows) await store.insert(table, row);
  }
  const a = input.arguments, name = input.operation;
  const user = 'local-project-owner';
  const owned = () => projects.ownedProject(store, user, a.project_id);
  let result;
  if (name === 'list_projects') {
    const rows=(await projects.listProjects(store,user)).map(p=>({project_id:p.id,name:p.name,cover_media_id:p.cover_media_id??null}));
    const offset=Math.max(0,a.offset||0), limit=Math.min(100,Math.max(1,a.limit||50));
    result={projects:rows.slice(offset,offset+limit)};
  } else if (name === 'get_skill') {
    const text=readFileSync(new URL('./skill/SKILL.md',import.meta.url),'utf8').trim();
    const offset=Math.max(0,a.offset||0),limit=Math.min(24000,Math.max(1,a.limit||24000));
    result={skill:'story-atom',text:text.slice(offset,offset+limit),total:text.length};
  } else if (name === 'story_atom_projects') {
    if (a.action === 'create') {
      if ((await store.list('sa_projects')).length) throw new Error('PROJECT_FOLDER_ALREADY_BOUND');
      const p = await projects.createProject(store, {owner_id:user, name:a.name || 'Untitled'});
      result = await reads.overview(store, p.id);
    } else if (a.action === 'list') {
      result = {projects:(await projects.listProjects(store,user)).map(p=>({project_id:p.id,name:p.name,cover_media_id:p.cover_media_id??null}))};
    } else {await owned(); result={...await reads.overview(store,a.project_id),job:(await pass.currentJob(store,a.project_id)).job};}
  } else if (name === 'story_atom_start' || name === 'story_atom_add_source') {
    let p;
    if (a.project_id) p=await owned();
    else {
      if ((await store.list('sa_projects')).length) throw new Error('PROJECT_FOLDER_ALREADY_BOUND');
      p=await projects.createProject(store,{owner_id:user,name:a.name||'Untitled'});
    }
    const run=await startIngest(store,{project_id:p.id,text:a.text,created_by:user});
    // Local ingestion is bounded and committed synchronously. An interrupted
    // evaluator leaves no partial source/run. Stage agent execution is Phase 3.
    await settled(run.run);
    const ingestion=await readRun(store,run.run);
    if (ingestion.result?.source_id && input.sourceInfo) {
      await store.update('sa_sources',{project_id:p.id,id:ingestion.result.source_id},input.sourceInfo);
      ingestion.result.format=input.sourceInfo.format;
      await store.update('sa_runs',{id:run.run},{result:ingestion.result});
    }
    result=withContinuation({project_id:p.id,run:run.run,ingestion,next:await pass.issueJob(store,p.id)});
  } else if (name === 'story_atom_run') {
    result=await readRun(store,a.run);
    await projects.ownedProject(store,user,result.project_id);
  } else if (name === 'story_atom_skill') {
    result={content:readFileSync(new URL('./skill/SKILL.md',import.meta.url),'utf8').trim()};
  } else {
    await owned();
    switch(name) {
      case '__chat_forms': result={form:buildForm(a.kind,await loadGraph(store,a.project_id))};break;
      case '__media_required': result={items:await requiredMedia(store,a.project_id,a.workspace_id)};break;
      case '__media_stale': result={items:await staleSet(store,a.project_id,a.workspace_id)};break;
      case '__media_link': result=await linkMedia(store,a);break;
      case '__media_unlink': {
        // Retain link history while retiring every native copy, including the
        // original time-point snap-back and workspace/project pointers.
        for (const table of ['sa_nodes','sa_time_points']) {
          for (const row of await store.list(table,{project_id:a.project_id})) {
            if ((row.media||[]).some(l=>l.link_id===a.link_id))
              await store.update(table,{project_id:a.project_id,id:row.id},{media:row.media.map(l=>l.link_id===a.link_id?{...l,superseded:true,retired:true}:l)});
          }
        }
        if (a.workspace_id) {
          const ws=await store.get('sa_workspaces',{project_id:a.project_id,id:a.workspace_id});
          const pointer=[a.node,a.slot||a.role,a.time_point].filter(Boolean).join(':');
          if (ws?.media?.[pointer]===a.media_id) {
            const media={...ws.media};delete media[pointer];
            await store.update('sa_workspaces',{project_id:a.project_id,id:a.workspace_id},{media});
          }
        }
        if (a.role==='cover' && a.node===a.project_id) {
          const p=await owned();
          if(p.cover_media_id===a.media_id)await store.update('sa_projects',{id:a.project_id},{cover_media_id:null});
        }
        result={ok:true,link_id:a.link_id,retired:true};break;
      }
      case '__media_frame': result=await frameFlag(store,a);break;
      case '__media_flag': result=await flags.raiseFlag(store,flags.FLAG_KINDS.includes(a.kind)?a:{...a,kind:'other',message:`[${a.kind}] ${a.message}`});break;
      case 'open_project': case 'get_project_state':
        result={...await reads.overview(store,a.project_id),workflow:await pass.currentJob(store,a.project_id),backend:'local_story_atom',source_commit:'7daa83ce17c476923e1b1dbf39bd0765e1af859b'}; break;
      case 'list_documents':
        result={project_id:a.project_id,documents:(await store.list('sa_sources',{project_id:a.project_id},{order:'created_at.asc'})).map(s=>({id:s.id,name:s.file_name,format:s.format,word_count:s.word_count,created_at:s.created_at}))}; break;
      case 'story_atom_next': {
        const runs=await listRuns(store,a.project_id);
        const latest=runs.find(r=>r.kind==='ingest_source');
        result=latest?.status==='failed'
          ?withContinuation({project_id:a.project_id,done:false,stage:'ingest_failed',job:null,run:latest.run,error:latest.error,recovery:latest.recovery})
          :await pass.issueJob(store,a.project_id);
        break;
      }
      case 'story_atom_submit': result=await pass.submitJob(store,{project_id:a.project_id,job:a.job,forms:a.forms,written_by:user}); break;
      case 'story_atom_change': result=withRejectedChange({project_id:a.project_id,...await pass.changeGraph(store,{project_id:a.project_id,forms:a.forms,written_by:user})}); break;
      case 'story_atom_find': result=await reads.find(store,a.project_id,a); break;
      case 'story_atom_node': result=await reads.readNode(store,a.project_id,a.node); break;
      case 'story_atom_window': result=await reads.readWindow(store,a.project_id,a.from,a.to); break;
      case 'story_atom_source': result=await reads.readSource(store,a.project_id,a.time_points); break;
      case 'story_atom_workspace': {
        switch(a.action) {
          case 'list': result={workspaces:await workspaces.listWorkspaces(store,a.project_id)}; break;
          case 'read': result=await workspaces.getWorkspace(store,a.project_id,a.workspace_id); break;
          case 'form': result=workspaces.buildWorkspaceForm({timePoints:(await store.list('sa_time_points',{project_id:a.project_id},{order:'order.asc'})).map(t=>t.id),mediaStyles:(await store.list('sa_nodes',{project_id:a.project_id,kind:'media_style'})).map(n=>n.id)}); break;
          case 'create': result=await workspaces.createWorkspace(store,a); break;
          case 'select': result=await workspaces.selectWorkspace(store,a); break;
          case 'reorder': result=await workspaces.reorderTimePoints(store,a); break;
          case 'style': result=await workspaces.setWorkspaceStyle(store,a); break;
          case 'delete': result=await workspaces.deleteWorkspace(store,a); break;
          default: throw new Error('UNKNOWN_ACTION');
        }
        break;
      }
      case 'story_atom_flags': {
        const answered=a.entries?await flags.submitFlagForm(store,{project_id:a.project_id,entries:a.entries}):null;
        result={project_id:a.project_id,...(answered?{form:answered}:{}),open:(await flags.openFlags(store,a.project_id)).map(f=>({flag:f.id,kind:f.kind,node:f.node,message:f.message,source:f.source})),flag_form:flags.FLAG_FORM};
        break;
      }
      case 'story_atom_rebase': {
        const ws=await workspaces.getWorkspace(store,a.project_id,a.workspace_id);
        const form=await rebaseForm(store,a.project_id,ws.id);
        let recorded;
        if (a.rebase) {
          if (!a.rebase.length||a.rebase.length>100||!a.rebase.every(r=>r&&typeof r.node==='string'&&form.choices.includes(r.choice))) throw new Error('INVALID_REBASE_CHOICES');
          recorded=[...new Map(a.rebase.map(r=>[r.node,r.choice]))].sort(([x],[y])=>x<y?-1:1).map(([node,choice])=>({node,choice}));
          await store.update('sa_workspaces',{project_id:a.project_id,id:ws.id},{press_drafts:{...ws.press_drafts,rebase:{choices:recorded,at:new Date().toISOString()}}});
        }
        result={...form,project_id:a.project_id,...(recorded?{recorded}:{}),execution:'not_authorized',next:'Draft only. Paid rebase confirmation and execution are Phase 4.'};
        break;
      }
      default: throw new Error('UNKNOWN_LOCAL_CORE_OPERATION');
    }
  }
  const tables={};
  for (const table of Object.keys(TABLES)) {
    const rows=await store.list(table,{}, {includeRetired:true});
    if (rows.length) tables[table]=rows;
  }
  return {result,tables};
}

if (process.argv[1] && import.meta.url === (await import('node:url')).pathToFileURL(process.argv[1]).href) {
  try {process.stdout.write(JSON.stringify(await evaluate(JSON.parse(readFileSync(0,'utf8')))));}
  catch (error) {process.stdout.write(JSON.stringify({error:error.message,problems:error.problems}));process.exitCode=1;}
}
