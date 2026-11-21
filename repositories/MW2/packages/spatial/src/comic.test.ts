import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {describe,it,expect} from 'vitest';
import {ComicEditionSchema,ComicLayoutSchema,ComicPagePlanRequestSchema,comicOverlaySvg,parseComicFont,type ResolvedComicOverlay} from './comic.js';
const overlay=():ResolvedComicOverlay=>({id:randomUUID(),origin:{kind:'caption',text:'The door was still open.'},resolved_text:'The door was still open.',bounds:{x:0.08,y:0.07,width:0.6,height:0.2},tail:null,style:'caption',font_size:0.021,fill:'#ffffff',ink:'#17201a',reading_order:0,z_index:0});
describe('comic page and separate lettering contracts',()=>{
 it('rejects duplicate input identity, accidental crop transforms, duplicate reading order and off-page boxes',()=>{
  const id=randomUUID(),plan={expected_storyboard_revision_id:randomUUID(),entry_ids:[id,id],reference_ids:[],direction:'ltr',size:'1152x1536',quality:'medium',creative_brief:'Unit contract only',max_cost_usd:3};expect(ComicPagePlanRequestSchema.safeParse(plan).success).toBe(false);
  const a=overlay(),b=overlay();const layout={schema_version:'1.0',page_transform:{rotation:0,scale:1,translation:[0,0]},overlays:[a,b].map(({resolved_text,...o})=>o)};expect(ComicLayoutSchema.safeParse(layout).success).toBe(false);expect(ComicLayoutSchema.safeParse({...layout,overlays:[],page_transform:{rotation:0,scale:1.1,translation:[0,0]}}).success).toBe(false);
  expect(ComicLayoutSchema.safeParse({...layout,overlays:[{...layout.overlays[0],bounds:{x:0.95,y:0,width:0.2,height:0.2}}]}).success).toBe(false);
  expect(ComicEditionSchema.safeParse({pages:[{id,page_id:randomUUID(),page_revision_id:randomUUID(),layout_revision_id:null},{id,page_id:randomUUID(),page_revision_id:randomUUID(),layout_revision_id:null}]}).success).toBe(false);
 });
 it('uses repeatable vector glyph paths, detects text overflow and refuses unavailable glyphs',async()=>{
  const bytes=await readFile(new URL('../assets/DejaVuSans.ttf',import.meta.url)),font=parseComicFont(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength) as ArrayBuffer),o=overlay();
  const first=comicOverlaySvg(1152,1536,[o],font);expect(first.conflicts).toEqual([]);expect(first.svg).toContain('<path d=');expect(first.svg).not.toContain('<text');expect(comicOverlaySvg(1152,1536,[o],font)).toEqual(first);
  expect(comicOverlaySvg(1152,1536,[{...o,bounds:{x:0,y:0,width:0.01,height:0.01}}],font).conflicts).toContainEqual({overlay_id:o.id,code:'text_does_not_fit'});
  expect(comicOverlaySvg(1152,1536,[{...o,resolved_text:'𠮷'}],font).conflicts).toContainEqual({overlay_id:o.id,code:'font_glyph_unavailable'});
 });
});
