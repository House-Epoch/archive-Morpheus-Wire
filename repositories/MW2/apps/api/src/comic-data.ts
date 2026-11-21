import {readFile} from 'node:fs/promises';
import type postgres from 'postgres';
import {ComicLayoutSchema,parseComicFont,comicOverlaySvg,type ComicLayout,type ResolvedComicOverlay} from '@morpheus-wire/spatial';
import {DomainError} from './core.js';
export const comicFontUrl=new URL('../../../packages/spatial/assets/DejaVuSans.ttf',import.meta.url);
let fontPromise:ReturnType<typeof loadFont>|undefined;
async function loadFont(){const bytes=await readFile(comicFontUrl);return parseComicFont(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength) as ArrayBuffer);}
export const comicFont=()=>fontPromise??=loadFont();
export const blankComicLayout=():ComicLayout=>({schema_version:'1.0',page_transform:{rotation:0,scale:1,translation:[0,0]},overlays:[]});
export async function resolveComicOverlays(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string,state:unknown){
 const layout=ComicLayoutSchema.parse(state),resolved:ResolvedComicOverlay[]=[];
 for(const overlay of layout.overlays){
  let text:string,speakerId:string|null=null,speakerRevision:string|null=null;
  if(overlay.origin.kind==='caption')text=overlay.origin.text;
  else{
   const origin=overlay.origin;
   const [current]=await sql`select text,candidate,speaker_entity_id,speaker_revision_id from dialogues where account_id=${accountId} and project_id=${projectId} and id=${origin.dialogue_id} and revision_id=${origin.dialogue_revision_id}`;
   const [old]=!current?await sql`select content from mw2_private.canon_revisions where account_id=${accountId} and project_id=${projectId} and record_type='Dialogue' and record_id=${origin.dialogue_id} and revision_id=${origin.dialogue_revision_id}`:[];
   const row=current??old?.content;
   if(!row||row.candidate!==false||typeof row.text!=='string')throw new DomainError(409,'comic_canonical_dialogue_revision_unavailable');
   text=row.text;speakerId=row.speaker_entity_id??null;speakerRevision=row.speaker_revision_id??null;
  }
  resolved.push({...overlay,resolved_text:text,accessibility_text:text,speaker_entity_id:speakerId,speaker_revision_id:speakerRevision});
 }
 return resolved;
}
export async function validateComicLayout(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string,state:unknown,width:number,height:number){
 const resolved=await resolveComicOverlays(sql,accountId,projectId,state),rendered=comicOverlaySvg(width,height,resolved,await comicFont());
 if(rendered.conflicts.length)throw new DomainError(422,`comic_${rendered.conflicts[0]!.code}`);
 return {resolved,...rendered};
}
