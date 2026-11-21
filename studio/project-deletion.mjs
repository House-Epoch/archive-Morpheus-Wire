// agent: Roxy. Each service erases only its own project data.
const check = r => { if(r.error) throw Object.assign(Error('project_cleanup_failed'),{status:502}); return r.data; };
const fail = message => { throw Object.assign(Error(message),{status:409}); };
const unwrap = r => {
  if(r?.isError) {
    const code = r?.structuredContent?.code || '';
    const msg = r.content?.filter(c=>c.type==='text').map(c=>c.text).join('\n') || code || 'project_delete_failed';
    const status = code === 'NO_SUCH_PROJECT' || /not[_\s]found/i.test(msg) ? 404 : 409;
    throw Object.assign(Error(msg), { status, code });
  }
  return r.structuredContent??r;
};
async function rows(db, table, user, project) {
  const out=[];
  for(let start=0;;start+=500) {
    const page=check(await db.from(table).select('*').eq('user_id',user).eq('project_id',project).range(start,start+499));
    out.push(...page); if(page.length<500)return out;
  }
}
export async function deleteStudioProject({db,person,project,confirmation,sa,media,dryRun=false}) {
  if(!db) fail('project_delete_requires_cloud_store');
  if(confirmation!==project) fail('project_delete_confirmation_required');
  unwrap(await sa('story_atom_projects',{action:'delete_preview',project_id:project,confirm_project_id:project}));
  const user=person.id;
  const tables=['studio_chat_entries','studio_sources','studio_attachments','studio_comic_orders',
    'studio_held_notes','studio_graph_plans','studio_editor_media','studio_editor_renders','studio_editor_timelines',
    'studio_image_jobs','studio_explore_usage','studio_investigator_log',
    'studio_media_cache','studio_pregraph_runs','studio_skill_state'];
  // Resolve every local dependency before the first irreversible operation.
  const snapshots=Object.fromEntries(await Promise.all(tables.map(async table=>[table,await rows(db,table,user,project)])));
  const conversationProbe=await db.from('studio_conversations').select('id').eq('user_id',user).eq('project_id',project).limit(1);
  if(!conversationProbe.error)tables.unshift('studio_conversations');
  else if(!['42P01','PGRST205'].includes(conversationProbe.error.code))check(conversationProbe);
  for(const [table,terminal] of [
    ['studio_pregraph_runs',['done','failed','cancelled','satisfied','partial','rejected','graph_missing','graph_unverified','expired','declined']],
    ['studio_image_jobs',['ready','done','failed','cancelled','declined','rejected','pending_approval']]
  ]) if(snapshots[table].some(r=>!terminal.includes(r.status)))fail('project_has_active_studio_work');
  if(snapshots.studio_editor_renders.some(r=>['queued','running','rendering'].includes(r.render?.status)))fail('project_has_active_render');
  unwrap(await media('delete_project_media',{project_id:project,confirm_project_id:project,dry_run:true}));
  if(dryRun)return {project_id:project,ready:true,permanent:true};
  unwrap(await sa('story_atom_projects',{action:'delete_begin',project_id:project,confirm_project_id:project}));
  try {
    // Database lifecycle guards now exclude new writes across all three services.
    unwrap(await sa('story_atom_projects',{action:'delete_preview',project_id:project,confirm_project_id:project}));
    for(const [table,terminal] of [
      ['studio_pregraph_runs',['done','failed','cancelled','satisfied','partial','rejected','graph_missing','graph_unverified','expired','declined']],
      ['studio_image_jobs',['ready','done','failed','cancelled','declined','rejected','pending_approval']]
    ])if((await rows(db,table,user,project)).some(r=>!terminal.includes(r.status)))fail('project_has_active_studio_work');
    unwrap(await media('delete_project_media',{project_id:project,confirm_project_id:project,dry_run:true}));
  } catch(error) {
    await sa('story_atom_projects',{action:'delete_abort',project_id:project,confirm_project_id:project}).catch(()=>{});
    throw error;
  }
  unwrap(await sa('story_atom_projects',{action:'delete_commit',project_id:project,confirm_project_id:project}));
  // Keep the canonical project until every cleanup succeeds so interrupted work can be retried.
  unwrap(await media('delete_project_media',{project_id:project,confirm_project_id:project,dry_run:false}));
  const removeFile=async(bucket,path)=>{check(await db.storage.from(bucket).remove([path]));};
  for(const row of await rows(db,'studio_attachments',user,project))await removeFile('studio-attachments',user+'/'+project+'/'+row.id);
  for(const row of await rows(db,'studio_media_cache',user,project))if(row.storage_path)await removeFile('studio-cache',row.storage_path);
  for(const row of await rows(db,'studio_editor_media',user,project))await removeFile('studio-attachments',user+'/editor/media/'+row.id+'.'+row.ext);
  for(const row of await rows(db,'studio_editor_renders',user,project))await removeFile('studio-attachments',user+'/editor/renders/'+row.id+'.mp4');
  for(const [source,files] of [['studio_image_jobs','studio_image_files'],['studio_explore_usage','studio_explore_images']]) {
    for(const row of await rows(db,source,user,project))check(await db.from(files).delete().eq('user_id',user).eq('image_id',row.image_id));
  }
  for(const table of tables)
    check(await db.from(table).delete().eq('user_id',user).eq('project_id',project));
  const result=unwrap(await sa('story_atom_projects',{action:'delete',project_id:project,confirm_project_id:project}));
  check(await db.from('studio_projects').delete().eq('user_id',user).eq('project_id',project));
  return {...result,scope:'project_story_chats_media',note:'Permanent deletion complete. Account, wallet and operational audit records are retained.'};
}
