import { z } from 'zod';
import opentype,{type Font} from 'opentype.js';
const {parse}=opentype;
const id=z.string().uuid(),unit=z.number().finite().min(0).max(1),color=z.string().regex(/^#[a-fA-F0-9]{6}$/);
export const ComicPagePlanRequestSchema=z.object({expected_storyboard_revision_id:id,entry_ids:z.array(id).min(1).max(6),reference_ids:z.array(id).max(8),direction:z.enum(['ltr','rtl']),size:z.enum(['1152x1536','1024x1536']),quality:z.enum(['low','medium','high']),creative_brief:z.string().trim().min(1).max(5000),max_cost_usd:z.number().min(0.1).max(25),replaces_page_id:id.nullable().default(null)}).strict().superRefine((v,ctx)=>{if(v.entry_ids.length+v.reference_ids.length>10)ctx.addIssue({code:'custom',message:'This page adapter supports at most 10 total moment and reference inputs'});if(new Set(v.entry_ids).size!==v.entry_ids.length||new Set(v.reference_ids).size!==v.reference_ids.length)ctx.addIssue({code:'custom',message:'Selected input identities must be unique'});});
export const ComicOverlaySchema=z.object({id,origin:z.discriminatedUnion('kind',[z.object({kind:z.literal('dialogue'),dialogue_id:id,dialogue_revision_id:id}).strict(),z.object({kind:z.literal('caption'),text:z.string().trim().min(1).max(2000)}).strict()]),bounds:z.object({x:unit,y:unit,width:unit.refine(v=>v>0),height:unit.refine(v=>v>0)}).strict(),tail:z.object({x:unit,y:unit}).strict().nullable(),style:z.enum(['speech','caption']),font_size:z.number().min(0.008).max(0.08),fill:color,ink:color,reading_order:z.number().int().min(0).max(1000),z_index:z.number().int().min(0).max(1000)}).strict().superRefine((v,ctx)=>{if(v.bounds.x+v.bounds.width>1||v.bounds.y+v.bounds.height>1)ctx.addIssue({code:'custom',path:['bounds'],message:'Text bounds must fit within the page'});});
export const ComicLayoutSchema=z.object({schema_version:z.literal('1.0'),page_transform:z.object({rotation:z.literal(0),scale:z.literal(1),translation:z.tuple([z.literal(0),z.literal(0)])}).strict(),overlays:z.array(ComicOverlaySchema).max(80)}).strict().superRefine((value,ctx)=>{const ids=new Set<string>(),order=new Set<number>();for(const o of value.overlays){if(ids.has(o.id)||order.has(o.reading_order))ctx.addIssue({code:'custom',message:'Overlay identities and reading positions must be unique'});ids.add(o.id);order.add(o.reading_order);}});
export const ComicEditionSchema=z.object({pages:z.array(z.object({id,page_id:id,page_revision_id:id,layout_revision_id:id.nullable()}).strict()).max(100)}).strict().refine(v=>new Set(v.pages.map(p=>p.id)).size===v.pages.length,'Page placement identities must be unique');
export type ComicOverlay=z.infer<typeof ComicOverlaySchema>;
export type ComicLayout=z.infer<typeof ComicLayoutSchema>;
export type ComicEdition=z.infer<typeof ComicEditionSchema>;
export type ResolvedComicOverlay=ComicOverlay&{resolved_text:string;accessibility_text?:string;speaker_entity_id?:string|null;speaker_revision_id?:string|null};
export function parseComicFont(bytes:ArrayBuffer){return parse(bytes);}
// The bundled font's contextual-substitution table is outside opentype.js 2's
// supported lookup formats. Use its low-level glyph API for this explicit
// unjoined-script profile; do not silently mis-shape contextual scripts.
function glyphRun(text:string,font:Font,size:number,x=0,y=0){
 let advance=0,path='';const glyphs=[...text.normalize('NFC')].map(c=>font.charToGlyph(c)),scale=size/font.unitsPerEm;
 for(const [index,glyph] of glyphs.entries()){if(y)path+=glyph.getPath(x+advance,y,size).toPathData(2)+' ';advance+=(glyph.advanceWidth??0)*scale;if(index<glyphs.length-1)advance+=font.getKerningValue(glyph,glyphs[index+1]!)*scale;}
 return {advance,path};
}
function wrap(text:string,font:Font,size:number,width:number){
 const lines:string[]=[];for(const paragraph of text.normalize('NFC').split('\n')){let line='';for(const word of paragraph.split(/\s+/)){const candidate=line?`${line} ${word}`:word;if(glyphRun(candidate,font,size).advance<=width){line=candidate;continue;}if(line)lines.push(line);line='';for(const letter of word){if(glyphRun(line+letter,font,size).advance>width&&line){lines.push(line);line=letter;}else line+=letter;}}lines.push(line);}return lines;
}
/** Shared vector glyphs make browser previews and server exports independent of system fonts. */
export function comicOverlaySvg(width:number,height:number,overlays:ResolvedComicOverlay[],font:Font){
 const parts:string[]=[],conflicts:{overlay_id:string;code:string}[]=[];
 for(const overlay of [...overlays].sort((a,b)=>a.z_index-b.z_index||a.reading_order-b.reading_order)){
  const b=overlay.bounds,x=b.x*width,y=b.y*height,w=b.width*width,h=b.height*height,size=overlay.font_size*width,pad=Math.max(6,size*0.5),stroke=Math.max(1,width*0.0015);
  const lines=wrap(overlay.resolved_text,font,size,w-pad*2),lineHeight=size*1.25;
  if(w<=pad*2||lines.some(line=>glyphRun(line,font,size).advance>w-pad*2)||lines.length*lineHeight>h-pad*2)conflicts.push({overlay_id:overlay.id,code:'text_does_not_fit'});
  if([...overlay.resolved_text].some(c=>!/\s/.test(c)&&font.charToGlyphIndex(c)===0))conflicts.push({overlay_id:overlay.id,code:'font_glyph_unavailable'});
  if(!/^[\p{Script=Latin}\p{Script=Greek}\p{Script=Cyrillic}\p{Script=Common}\s]*$/u.test(overlay.resolved_text.normalize('NFC')))conflicts.push({overlay_id:overlay.id,code:'script_shaping_unavailable'});
  if(overlay.style==='speech'&&overlay.tail){const ax=overlay.tail.x*width,ay=overlay.tail.y*height,base=Math.max(x+pad,Math.min(x+w-pad,ax));parts.push(`<path d="M ${base-pad/2} ${y+h-stroke} L ${ax} ${ay} L ${base+pad/2} ${y+h-stroke}" fill="${overlay.fill}" stroke="${overlay.ink}" stroke-width="${stroke}"/>`);}
  parts.push(`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${overlay.style==='speech'?size:0}" fill="${overlay.fill}" stroke="${overlay.ink}" stroke-width="${stroke}"/>`);
  for(const [index,line] of lines.entries()){const measured=glyphRun(line,font,size).advance,tx=overlay.style==='speech'?x+(w-measured)/2:x+pad,ty=y+pad+size+index*lineHeight;parts.push(`<path d="${glyphRun(line,font,size,tx,ty).path}" fill="${overlay.ink}"/>`);}
 }
 return {svg:`<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">${parts.join('')}</svg>`,conflicts};
}
