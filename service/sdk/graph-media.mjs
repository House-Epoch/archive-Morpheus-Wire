// Presentation-only projection of Morpheus's owner-scoped clean media onto Story Atom's
// canonical nodes. This does not write graph truth or expose signed URLs in tool text.
// Only short-lived private WebP thumbnail URLs returned by Morpheus are accepted.
import {castIdentities} from '../sa/reads.mjs';
import {isLoopbackUrl} from '../sa/dev-local.mjs';
const IMAGE=/^image\/(?:webp|png|jpeg)$/;
const isId=v=>typeof v==='string'&&/^[a-z][a-z0-9_]*$/.test(v);
const number=v=>Number.isFinite(Number(v))?Number(v):null;
const isCurrent=l=>l.is_current!==false&&!l.stale&&!l.is_stale&&l.variant!=='tagged';
const asIds=value=>Array.isArray(value)?value.filter(isId):typeof value==='string'&&isId(value)?[value]:[];
const profileScore=m=>m.role==='icon'?0:m.slot?.includes('icon')?1:m.role==='reference'?2:m.role==='sheet'?3:4;
const frameScore=m=>m.role==='frame'?0:m.role==='comic_page'?1:4;
// An outfit's pictures in its details panel: its icon crop first, then its sheet, then the other crops.
const outfitScore=m=>m.slot==='state_icon'?0:['wardrobe','cast_state'].includes(m.slot)?1:2;
// A picture's caption in plain words, never a slot name: "Outfit", "Turnaround", a crop's part ("Torso"), "Top-down view".
const PART={face:'Face',torso:'Torso',full:'Full body',back:'Back',side:'Side',bust:'Bust',head:'Head',hands:'Hands'};
const ROLE={icon:'Icon',sheet:'Sheet',reference:'Reference',state:'Outfit',frame:'Frame',comic_page:'Comic page',board:'Board',clip:'Clip',style_ref:'Style reference'};
export function plainLabel({role,slot=''}={}){
 if(role==='style_ref')return 'Style reference';
 if(slot==='state_icon')return 'Outfit';
 if(slot==='wardrobe'||slot==='cast_state')return 'Outfit sheet';
 if(slot==='cast_turnaround')return 'Turnaround';
 if(slot==='location_topdown')return 'Top-down view';
 if(/(^|_)frame$/.test(slot))return 'Frame';
 const part=/_([a-z]+)$/.exec(slot)?.[1];
 if(PART[part])return PART[part];
 if(/_icon$/.test(slot))return 'Icon';
 if(/^location_/.test(slot))return 'Location';
 return ROLE[role]||'Picture';
}
const byPreference=(score)=>((a,b)=>score(a)-score(b)||(b.sequence||0)-(a.sequence||0));
const pushUnique=(list,seen,item)=>{
 const key=[item.media_id,item.source_node||'',item.time_point||''].join(':');
 if(!seen.has(key)){seen.add(key);list.push(item);}
};
const ratioOf=value=>{const [w,h]=String(value||'').split(':').map(Number);return w>0&&h>0?w/h:null;};

// A preview URL the graph may show: Morpheus's https thumbnail; in tokenless local dev also one the local Morpheus serves on this
// machine (http://localhost:<port>/...), so a linked picture shows on its node there too.
export const previewUrlOk=(url,{localPreviews=false}={})=>typeof url==='string'&&(url.startsWith('https://')||(localPreviews&&isLoopbackUrl(url)&&url.startsWith('http://')));
export function decorateGraphMedia(graph,{media=[],links=[],previews={}}={},workspaces=[],nodeRows=[],timeRows=[],{localPreviews=false}={}){
 const nodeById=new Map(graph.nodes.map(n=>[n.id,n]));
 const pointById=new Map(graph.timepoints.map(t=>[t.id,t]));
 const assets=new Map(media.filter(m=>m.status==='ready'&&m.variant!=='tagged'&&IMAGE.test(m.mime_type||'')).map(m=>[m.media_id,m]));
 const mediaByNode=new Map();
 const workspaceById=new Map(workspaces.map(w=>[w.id,w]));
 const nodesById=new Map(nodeRows.map(n=>[n.id,n]));
 const pointsById=new Map(timeRows.map(t=>[t.id,t]));
 for(const link of links){
   if(!isCurrent(link))continue;
   const asset=assets.get(link.media_id),url=previews[link.media_id];
   if(!asset||!previewUrlOk(url,{localPreviews}))continue;
   // The SDK only consumes Morpheus-signed image thumbnails, never arbitrary graph text.
   let target=link.time_point&&['frame','board','clip','comic_page'].includes(link.role)?link.time_point:link.node;
   if(link.role==='style_ref'&&workspaceById.has(target))target=workspaceById.get(target).media_style;
   if(!isId(target))continue;
   const img={media_id:asset.media_id,thumbnail_url:url,role:link.role||'reference',
     slot:link.slot||'',workspace_id:link.workspace_id||null,time_point:link.time_point||null,
     source_node:target,sequence:number(link.request_seq)||0,
     width:number(asset.width),height:number(asset.height),mime_type:'image/webp',
     label:plainLabel(link)};
   const list=mediaByNode.get(target)||[];list.push(img);mediaByNode.set(target,list);
 }
 const appearances=new Map();
 for(const row of nodeRows){
   if(!['wardrobe','state'].includes(row.kind))continue;
   const owners=[...asIds(row.fields?.worn_by),...asIds(row.fields?.of_node),...asIds(row.fields?.character)];
   for(const owner of owners){
     if(!nodesById.has(owner)||nodesById.get(owner).kind!=='characters')continue;
     const arr=appearances.get(owner)||[];
     arr.push(row);appearances.set(owner,arr);
   }
 }
 const eachPointCast=new Map();
 for(const row of timeRows){
   const cast=new Set([...asIds(row.cast),...asIds(row.characters)]);
   // Source-proven links cover graphs that don't duplicate cast on each point.
   for(const n of nodeRows)if(n.kind==='characters'&&asIds(n.time_points).includes(row.id))cast.add(n.id);
   eachPointCast.set(row.id,cast);
 }
 const knownPointOrder=new Map(graph.timepoints.map(t=>[t.id,t.index]));
 const collect=(id)=>{
   const items=[],seen=new Set();
   for(const item of mediaByNode.get(id)||[])pushUnique(items,seen,item);
   return {items,seen};
 };
 for(const n of graph.nodes){
   const {items,seen}=collect(n.id);
   const canonical=nodesById.get(n.id);
   if(canonical?.kind==='characters'){
     const memberships=new Set([...asIds(canonical.time_points)]);
     for(const [id,cast] of eachPointCast)if(cast.has(n.id))memberships.add(id);
     const chronological=[...memberships].sort((a,b)=>(knownPointOrder.get(a)??Infinity)-(knownPointOrder.get(b)??Infinity));
     for(const wardrobe of appearances.get(n.id)||[]){
       for(const asset of (mediaByNode.get(wardrobe.id)||[]).slice().sort(byPreference(outfitScore)))
         pushUnique(items,seen,{...asset,section:'appearance',source_node:wardrobe.id,
           label:wardrobe.name||asset.label});
     }
     for(const id of chronological){
       for(const asset of (mediaByNode.get(id)||[]).filter(m=>['frame','comic_page'].includes(m.role)).sort(byPreference(frameScore)))
         pushUnique(items,seen,{...asset,section:'storyboard',time_point:id,
           label:'Frame '+String((knownPointOrder.get(id)??0)+1)});
     }
     const direct=(mediaByNode.get(n.id)||[]).slice().sort(byPreference(profileScore));
     const profile=direct[0]||null;
     if(profile)for(const entry of items)if(entry.media_id===profile.media_id&&entry.source_node===n.id)entry.section='profile';
     items.sort((a,b)=>({profile:0,reference:1,appearance:2,storyboard:3}[a.section||'reference']??1)-({profile:0,reference:1,appearance:2,storyboard:3}[b.section||'reference']??1));
     n.media=items;n.thumbnail_url=profile?.thumbnail_url;n.thumbnail_ratio=profile?.width&&profile?.height?profile.width/profile.height:null;
   }else{
     // A wardrobe or state node's panel opens on its outfit picture. Its frame stays plain (decorateCastIdentities: no state link
     // is ever a frame picture), so the outfit shows in the panel only.
     if(['wardrobe','state'].includes(canonical?.kind)){
       items.sort(byPreference(outfitScore));
       if(items[0])items[0]={...items[0],section:'profile'};
     }
     n.media=items;
     const chosen=items.slice().sort(byPreference(profileScore))[0];
     n.thumbnail_url=chosen?.thumbnail_url;
     n.thumbnail_ratio=chosen?.width&&chosen?.height?chosen.width/chosen.height:null;
   }
 }
 for(const tp of graph.timepoints){
   const {items,seen}=collect(tp.id);
   const cast=eachPointCast.get(tp.id)||new Set();
   for(const person of cast){
     const target=nodeById.get(person);
     if(!target)continue;
     const ref=(mediaByNode.get(person)||[]).slice().sort(byPreference(profileScore))[0];
     if(ref)pushUnique(items,seen,{...ref,section:'appearance',source_node:person,label:target.label+' · reference'});
     for(const appearance of appearances.get(person)||[]){
       if(!asIds(appearance.time_points).includes(tp.id))continue;
       for(const ref of mediaByNode.get(appearance.id)||[])
         pushUnique(items,seen,{...ref,section:'appearance',source_node:appearance.id,label:appearance.name||'Appearance'});
     }
   }
   const frame=(mediaByNode.get(tp.id)||[]).slice().sort(byPreference(frameScore)).find(x=>['frame','comic_page'].includes(x.role))||null;
   tp.media=items;tp.thumbnail_url=frame?.thumbnail_url;
   tp.thumbnail_ratio=frame?.width&&frame?.height?frame.width/frame.height:null;
 }
 return graph;
}

// CAST LISTS + DOT ICONS (A12, C1): a state link never becomes a node's dot image. A state with no own non-state image
// falls back to its base's reference/sheet only. Each base cast node carries identities[] (age variants with states[])
// in its navigator props. The bridge calls it once after the media try, so it runs whether or not media was available
// and replaces any thumbnail the media pass chose (decorateGraphMedia no longer calls it).
export function decorateCastIdentities(graph,nodeRows=[]){
 const nodeById=new Map(graph.nodes.map(n=>[n.id,n]));
 const rowById=new Map(nodeRows.map(r=>[r.id,r]));
 const own=n=>(n?.media||[]).filter(m=>m.source_node===n?.id&&m.role!=='state');
 const best=list=>list.slice().sort(byPreference(profileScore))[0]||null;
 // a row's own direct links (state rows keep their state links here; cast rows keep their icon and sheet)
 const mediaOf=row=>(nodeById.get(row.id)?.media||[]).filter(m=>m.source_node===row.id).map(m=>({media_id:m.media_id,role:m.role,stale:false}));
 for(const n of graph.nodes){
   const row=rowById.get(n.id);
   const pick=best(own(n))||(row?.kind==='state'&&row.fields?.of_node?best(own(nodeById.get(row.fields.of_node))):null);
   n.thumbnail_url=pick?.thumbnail_url;
   n.thumbnail_ratio=pick?.width&&pick?.height?pick.width/pick.height:null;
   if(row?.kind==='characters'&&!row.fields?.identity_of)n.props={...n.props,identities:castIdentities(row,nodeRows,mediaOf)};
 }
 return graph;
}

// Time points with no frame ratio take the active workspace's shape ("9:16" -> 9/16). A frame's real size always wins.
export function applyAspectRatio(graph,workspace){
 const ratio=ratioOf(workspace?.aspect_ratio);
 if(ratio===null)return graph;
 for(const tp of graph.timepoints)if(tp.thumbnail_ratio==null)tp.thumbnail_ratio=ratio;
 return graph;
}
