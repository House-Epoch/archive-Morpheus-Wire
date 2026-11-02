// agent: Roxy. Lifecycle cleanup; Story Atom retains project authority.
const TABLES = ['mwcp_outbox', 'mwcp_review_decisions', 'mwcp_storyboard_approvals',
  'mwcp_rebase_choices', 'mwcp_workspace_audio', 'mwcp_selections', 'mwcp_node_media',
  'mwcp_execution_jobs', 'mwcp_waves', 'mwcp_presses', 'mwcp_assemblies', 'mwcp_media'];
// Legacy project settings use the homepage UUID, not the media owner id.
// Their existing FK to sa_projects cascades when Story Atom removes its owned project.
const check = ({data,error}) => { if(error) throw Object.assign(Error('project_cleanup_failed'),{status:502}); return data; };
export async function purgeMediaProject(db, owner, project, {dry_run=false}={}) {
  const owned=check(await db.from('sa_projects').select('owner_id').eq('id',project).eq('owner_id',owner).limit(1));
  if(!owned.length)throw Object.assign(Error('not_found'),{status:404});
  const jobs = check(await db.from('mwcp_execution_jobs').select('state').eq('project_id',project).eq('owner_user_id',owner).not('state','in','(prepared,approved,needs_reconciliation,ingested,provider_failed,cancelled)').limit(1));
  if(jobs.length)
    throw Object.assign(Error('project_has_active_media_jobs'),{status:409});
  const assemblies=check(await db.from('mwcp_assemblies').select('state').eq('project_id',project).eq('owner_user_id',owner).in('state',['queued','running','submitting']).limit(1));
  if(assemblies.length)throw Object.assign(Error('project_has_active_assembly'),{status:409});
  for(const table of TABLES)check(await db.from(table).select('project_id').eq('project_id',project).eq('owner_user_id',owner).limit(1));
  if(dry_run) return {ready:true};
  const bucket=db.storage.from('mwcp-media'),paths=[];
  async function walk(prefix) {
    for(let offset=0;;offset+=100) {
      const rows=check(await bucket.list(prefix,{limit:100,offset,sortBy:{column:'name',order:'asc'}}));
      for(const row of rows) {
        if(!row.name || row.name==='.' || row.name==='..' || row.name.includes('/')) throw Error('invalid_storage_path');
        const path=prefix+'/'+row.name;
        if(row.id) paths.push(path); else await walk(path);
      }
      if(rows.length<100) break;
    }
  }
  await walk(project);
  for(let i=0;i<paths.length;i+=100) check(await bucket.remove(paths.slice(i,i+100)));
  check(await db.from('mwcp_media_receipts').delete().eq('owner_user_id',owner).contains('payload',{project_id:project}));
  // Child job records cascade; delete self-referencing job/media families in one statement.
  for(const table of TABLES) check(await db.from(table).delete().eq('project_id',project).eq('owner_user_id',owner));
  return {deleted:true,permanent:true,storage_objects:paths.length};
}
