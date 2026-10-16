import { createHash } from 'node:crypto';
import { tagReference, buildIngredientSheet } from './image-preparation.js';

const hash = x => createHash('sha256').update(x).digest('hex');
const fail = (message, status=409) => Object.assign(new Error(message), {status});
const list = v => Array.isArray(v) ? v : v ? [v] : [];
const nameOf = node => [node?.fields?.name,node?.fields?.title,node?.fields?.label,node?.title,node?.label].find(v=>typeof v==='string' && v.trim())||null;
const isUUID = s => typeof s==='string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(s);

export async function graphSubject(ctx,project_id,cid,scope){
  const get=cid=>ctx.ws.gateway('story_get',{project_id,cid,...(scope!==undefined?{scope}:{})});
  const n=await get(cid);
  const deps=list(n.fields?.depends_on);
  const isWardrobe=n.type==='wardrobe';
  if(isWardrobe && !deps.length)throw fail('wardrobe_owner_missing');
  let identity=n;
  if(isWardrobe){
    for(const owner of deps){
      const candidate=await ctx.ws.gateway('story_get',{project_id,cid:owner});
      if(candidate.type==='character'){identity=candidate;break;}
    }
    if(identity===n)throw fail('wardrobe_owner_missing');
  }
  const label=nameOf(identity);
  if(!label)throw fail('graph_subject_name_missing');
  return {source_node_cid:cid,source_node_version:n.version,subject_cid:identity.cid,label};
}
async function ready(ctx,project_id,asset_id){
  if(!isUUID(asset_id))throw fail('invalid_asset_id',400);
  const asset=await ctx.ws.gateway('media_capability',{project_id,asset_id});
  if(asset.status!=='ready')throw fail('media_not_ready');
  return asset;
}
async function save(ctx,{project_id,kind,bytes,source_ids,subject_cid=null,source_node_cid=null,label=null,derivative_key}){
  if(bytes.length>52428800)throw fail('derivative_too_large',413);
  const hex=hash(bytes);
  const key=hash([project_id,kind,derivative_key,hex].join('|')).slice(0,48);
  const metadata={derived_kind:kind,derivative_key,source_asset_ids:source_ids,subject_cid,source_node_cid,label,sha256:hex,processor_version:'1'};
  const result=await ctx.ws.gateway('reserve_media_upload',{project_id,idempotency_key:'derive-reserve-'+key,filename:kind+'-'+key.slice(0,16)+'.png',mime_type:'image/png',size:bytes.length,metadata});
  if(result.status!=='ready'){
    await ctx.repo.store(result.object_path,bytes,'image/png');
    await ctx.ws.gateway('finalize_media_upload',{project_id,idempotency_key:'derive-finish-'+key,asset_id:result.asset_id});
  }
  const confirmed=await ready(ctx,project_id,result.asset_id);
  if(confirmed.mime_type!=='image/png'||confirmed.size!==bytes.length||confirmed.metadata?.derivative_key!==derivative_key)throw fail('derived_asset_integrity_failure');
  return {asset_id:result.asset_id,sha256:hex,derivative_key};
}
export async function tagGraphReference(ctx,{project_id,cid,scope,source_asset_id}){
  const linked=await ctx.ws.gateway('node_links',{project_id,cid,...(scope!==undefined?{scope}:{})});
  const association=linked.associations?.find(a=>a.asset_id===source_asset_id && a.role==='reference' && a.association_meta?.plate!=='tagged' && !a.is_stale);
  if(!association)throw fail('approved_reference_link_required');
  const asset=await ready(ctx,project_id,source_asset_id);
  if(!String(asset.mime_type).startsWith('image/'))throw fail('reference_must_be_image');
  const source=await ctx.repo.download(asset.object_path);
  const identity=await graphSubject(ctx,project_id,cid,scope);
  const revision=hash(source);
  const output=await tagReference(source,{label:identity.label,cid:identity.subject_cid,sourceRevision:revision});
  const result=await save(ctx,{project_id,kind:'identity_tag',bytes:output.bytes,source_ids:[source_asset_id],source_node_cid:cid,subject_cid:identity.subject_cid,label:identity.label,derivative_key:output.derivative_key});
  const linkKey=hash([project_id,cid,result.asset_id,identity.source_node_version,'link-tag-v1'].join('|')).slice(0,48);
  await ctx.ws.gateway('node_link',{project_id,idempotency_key:'derive-link-'+linkKey,cid,...(scope!==undefined?{scope}:{}),asset_id:result.asset_id,role:'reference',
    association_meta:{plate:'tagged',source_asset_id,source_sha256:revision,subject_cid:identity.subject_cid,label:identity.label,derivative_key:result.derivative_key},is_primary_thumbnail:false});
  return {...result,subject_cid:identity.subject_cid,source_node_cid:cid,label:identity.label,source_asset_id};
}
export async function composeProjectSheet(ctx,{project_id,kind,rows}){
  if(!Array.isArray(rows)||rows.length<1||rows.length>16)throw fail('invalid_sheet_rows',400);
  const rendered=[];
  const sources=[];
  for(const row of rows){
    if(!row.cid || !Array.isArray(row.asset_ids)||!row.asset_ids.length||row.asset_ids.length>15)throw fail('invalid_sheet_row',400);
    const plates=[];
    for(const asset_id of row.asset_ids){
      const asset=await ready(ctx,project_id,asset_id);
      const metadata=asset.metadata||{};
      if(metadata.derived_kind!=='identity_tag'||metadata.subject_cid!==row.cid||!metadata.source_node_cid)throw fail('untagged_ingredient');
      const links=await ctx.ws.gateway('node_links',{project_id,cid:metadata.source_node_cid});
      if(!links.associations?.some(a=>a.asset_id===asset_id && a.role==='reference' && a.association_meta?.plate==='tagged' && !a.is_stale))throw fail('ingredient_link_missing_or_stale');
      plates.push({bytes:await ctx.repo.download(asset.object_path),subject_cid:row.cid,source_revision:metadata.derivative_key});
      sources.push(asset_id);
    }
    rendered.push({cid:row.cid,plates});
  }
  const sheet=await buildIngredientSheet(kind,rendered);
  const result=await save(ctx,{project_id,kind:'ingredient_sheet',bytes:sheet.bytes,source_ids:sources,derivative_key:sheet.derivative_key});
  return {...result,kind,rows:rows.map(r=>({cid:r.cid,asset_ids:r.asset_ids})),source_asset_ids:sources};
}
