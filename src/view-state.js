// Presentation state only: persisted project/doc/media authority remains in gateway responses.
export const initialView=()=>({project:null,tab:'Documents',projects:[],docs:[],text:'',media:[],previews:{},selection:null,selectionRevision:0,sessionId:'default',preview:null,generation:0});
export function navigateView(state,project,tab='Documents'){
 const changed=state.project?.id!==project?.id||state.tab!==tab;
 return changed?{...initialView(),projects:state.projects,project,tab,generation:state.generation+1}:{...state,project};
}
export const viewTicket=state=>({generation:state.generation,projectId:state.project?.id??null});
export const acceptsTicket=(state,ticket)=>!ticket||(state.generation===ticket.generation&&(state.project?.id??null)===ticket.projectId);
export function viewIntent(result,tool){
 const d=result.structuredContent||{},hint=result._meta?.view;
 tool=hint?.tool||tool||(d.projects?'list_projects':undefined);
 const project=hint?.project||(d.manifest&&d.id?d:null);
 const tab=/graph/.test(tool||'')?'Graph':/media/.test(tool||'')?'Media':'Documents';
 return {tool,project,tab};
}
export function applyToolResult(state,result,{tool,source='request',ticket}={}){
 if(result.isError||!acceptsTicket(state,ticket))return state;
 const d=result.structuredContent||{},meta=result._meta||{},intent=viewIntent(result,tool);
 if(intent.project&&state.project&&intent.project.id===state.project.id&&intent.project.revision<state.project.revision)return state;
 let next=state;
 if(source==='host'&&intent.tool==='list_projects')next=navigateView(state,null);
 else if(intent.project)next=navigateView(state,intent.project,intent.tab);
 else if(source==='request'&&ticket?.projectId&&d.project_id&&d.project_id!==ticket.projectId)return state;
 if(d.session_id&&d.session_id!==next.sessionId)next={...next,sessionId:d.session_id,selection:null,selectionRevision:0,preview:null,previewIntent:false,generation:next.generation+1};
 if(d.projects)next={...next,projects:d.projects};
 if(d.documents)next={...next,docs:d.documents};
 if(typeof d.content==='string')next={...next,text:d.content};
 if(d.nodes||d.edges)next={...next,text:JSON.stringify(d,null,2)};
 if(d.media){
  const session=d.session_id||'default',sameSession=next.sessionId===session;
  const fresh=!sameSession||(d.selection_revision??0)>=next.selectionRevision;
  next={...next,media:d.media,previews:{...next.previews,...meta.previews}};
  if(fresh){
   const changed=next.selection!==d.selection;
   next={...next,selection:d.selection,selectionRevision:d.selection_revision??0,sessionId:session};
   const asset=d.media.find(a=>a.asset_id===d.selection),url=meta.previews?.[d.selection];
   if(asset&&url&&(!next.preview||(!next.previewIntent&&changed)||next.preview.asset.asset_id===asset.asset_id))next={...next,preview:{asset,url,mime:asset.mime_type}};
   else if(changed&&!next.previewIntent)next={...next,preview:null};
  }
 }
 if(intent.tool==='select_media'&&(d.selection_revision??0)>=next.selectionRevision){
  const asset=next.media.find(a=>a.asset_id===d.asset_id),url=next.previews[d.asset_id];
  next={...next,selection:d.asset_id,selectionRevision:d.selection_revision,sessionId:d.session_id||'default',
   previewIntent:false,preview:asset&&url?{asset,url,mime:asset.mime_type}:null};
 }
 if(meta.previewUrl&&d.asset_id){
  const asset=next.media.find(a=>a.asset_id===d.asset_id)||{asset_id:d.asset_id,mime_type:d.mime_type,metadata:{}};
  next={...next,previews:{...next.previews,[d.asset_id]:meta.previewUrl},previewIntent:true,preview:{asset,url:meta.previewUrl,mime:d.mime_type}};
 }
 return next;
}
export function grantedDisplayMode(current,response){
 return response?.mode==='fullscreen'?true:response?.mode==='inline'?false:current;
}
