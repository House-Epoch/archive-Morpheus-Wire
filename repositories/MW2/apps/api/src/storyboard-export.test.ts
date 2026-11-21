import { randomUUID,createHash } from 'node:crypto';
import { mkdir,writeFile } from 'node:fs/promises';
import { describe,it,expect } from 'vitest';
import sharp from 'sharp';
import JSZip from 'jszip';
import { PDFDocument } from 'pdf-lib';
import { packageStoryboard } from './storyboard-export.js';
describe('actual storyboard export packaging, isolated unit inputs',()=>{
 it('produces a real PDF and ordered original PNG archive with matching hashes',async()=>{
  const bytes=await sharp({create:{width:1280,height:720,channels:3,background:'#586d46'}}).png().toBuffer();
  const capture_hash=createHash('sha256').update(bytes).digest('hex');
  const snapshot={schema_version:'1.0' as const,project_id:randomUUID(),production_id:randomUUID(),storyboard_id:randomUUID(),storyboard_revision_id:randomUUID(),format:'pdf' as const,snapshot_policy:'export_pinned_revision' as const,entries:[0,1].map(i=>({id:randomUUID(),moment_id:randomUUID(),moment_revision_id:randomUUID(),name:`Unit capture ${i+1}`,capture_storage_path:'isolated-unit-only',capture_hash,start_tick:i*72000,end_tick:(i+1)*72000,duration_ticks:72000,transition:'cut' as const})),cues:[],ticks_per_second:24000,duration_ticks:144000,artifact_id:randomUUID(),artifact_revision_id:randomUUID(),requested_at:'2026-09-19T12:00:00.000Z'};
  const pdf=await packageStoryboard(snapshot,[bytes,bytes]);expect(pdf.bytes.subarray(0,4).toString()).toBe('%PDF');expect((await PDFDocument.load(pdf.bytes)).getPageCount()).toBe(2);
  const path=new URL('../../../tmp/pdfs/',import.meta.url);await mkdir(path,{recursive:true});await writeFile(new URL('storyboard-export-unit.pdf',path),pdf.bytes);
  const output=await packageStoryboard({...snapshot,format:'png_zip'},[bytes,bytes]);const zip=await JSZip.loadAsync(output.bytes);expect(Object.keys(zip.files).sort()).toEqual(['0001.png','0002.png','manifest.json']);expect(await zip.file('0001.png')!.async('nodebuffer')).toEqual(bytes);
  const manifest=JSON.parse(await zip.file('manifest.json')!.async('string'));expect(manifest.storyboard_revision_id).toBe(snapshot.storyboard_revision_id);expect(manifest.image_files[1].sha256).toBe(capture_hash);
  await expect(packageStoryboard(snapshot,[Buffer.from('changed'),bytes])).rejects.toThrow('export_capture_hash_mismatch');
 });
});
