import {randomUUID,createHash} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {describe,it,expect} from 'vitest';
import sharp from 'sharp';
import JSZip from 'jszip';
import {PDFDocument} from 'pdf-lib';
import {packageComic,type ComicExportSnapshot} from './comic-worker.js';
describe('actual comic packaging with isolated unit art only',()=>{
 it('rasterizes saved overlay glyphs into ordered PNGs and a real PDF with exact revision manifests',async()=>{
  const art=await sharp({create:{width:1152,height:1536,channels:3,background:'#71926d'}}).composite([{input:Buffer.from('<svg width="1152" height="1536"><rect x="45" y="45" width="1062" height="680" fill="#2e4537"/><rect x="45" y="770" width="1062" height="720" fill="#526f8b"/></svg>')}]).png().toBuffer(),contentHash=createHash('sha256').update(art).digest('hex'),overlay={id:randomUUID(),origin:{kind:'caption' as const,text:'Isolated unit export — no application data.'},resolved_text:'Isolated unit export — no application data.',bounds:{x:0.09,y:0.09,width:0.68,height:0.13},tail:null,style:'caption' as const,font_size:0.022,fill:'#ffffff',ink:'#17201a',reading_order:0,z_index:0};
  const {resolved_text,...storedOverlay}=overlay;
  const snapshot:ComicExportSnapshot={schema_version:'1.0',project_id:randomUUID(),production_id:randomUUID(),edition_id:randomUUID(),edition_revision_id:randomUUID(),format:'png_zip',artifact_id:randomUUID(),artifact_revision_id:randomUUID(),requested_at:'2026-09-19T12:00:00Z',snapshot_policy:'export_pinned_revision',pages:[{id:randomUUID(),page_id:randomUUID(),page_revision_id:randomUUID(),layout_revision_id:randomUUID(),artifact_id:randomUUID(),artifact_revision_id:randomUUID(),storage_path:'isolated-unit-only',content_hash:contentHash,width:1152,height:1536,layout:{schema_version:'1.0',page_transform:{rotation:0,scale:1,translation:[0,0]},overlays:[storedOverlay]},resolved_overlays:[overlay]}]};
  const result=await packageComic(snapshot,[art]),zip=await JSZip.loadAsync(result.bytes),png=await zip.file('0001.png')!.async('nodebuffer'),manifest=JSON.parse(await zip.file('manifest.json')!.async('string'));
  expect(png).not.toEqual(art);expect((await sharp(png).metadata()).width).toBe(1152);expect(manifest.page_files[0].sha256).toBe(createHash('sha256').update(png).digest('hex'));expect(manifest.pages[0].layout_revision_id).toBe(snapshot.pages[0]!.layout_revision_id);expect(manifest.pages[0].resolved_overlays[0].resolved_text).toBe(resolved_text);
  const pdf=await packageComic({...snapshot,format:'pdf'},[art]);expect((await PDFDocument.load(pdf.bytes)).getPageCount()).toBe(1);const output=new URL('../../../tmp/pdfs/',import.meta.url);await mkdir(output,{recursive:true});await writeFile(new URL('comic-export-unit.pdf',output),pdf.bytes);await writeFile(new URL('comic-export-unit.png',output),png);
  await expect(packageComic({...snapshot,pages:[{...snapshot.pages[0]!,content_hash:'a'.repeat(64)}]},[art])).rejects.toThrow('comic_art_integrity_invalid');
  await expect(packageComic({...snapshot,pages:[{...snapshot.pages[0]!,resolved_overlays:[{...overlay,font_size:0.08}]}]},[art])).rejects.toThrow('comic_overlay_render_conflict');
 });
});
