import {describe,it,expect} from 'vitest';
import {createHash} from 'node:crypto';
import {extractDocx} from './source-extractor.js';
import {unitDocx,WORD_NS} from './source-test-fixtures.js';
describe('bounded OOXML source extraction',()=>{
 it('preserves exact paragraph runs, Unicode, line breaks, table cells, order, and source anchors without changing original bytes',async()=>{
  const bytes=await unitDocx('<w:p><w:r><w:t xml:space="preserve">Mira: “Hold </w:t></w:r><w:r><w:t>on.”</w:t><w:tab/><w:t>Now</w:t><w:br/><w:t>Listen.</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>Left</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Right</w:t></w:r></w:p></w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>Below</w:t></w:r></w:p></w:tc></w:tr></w:tbl><w:p><w:r><w:t>After the table.</w:t></w:r></w:p>');
  const hash=createHash('sha256').update(bytes).digest('hex'),result=await extractDocx(bytes);expect(result.text).toBe('Mira: “Hold on.”\tNow\nListen.\n\nLeft\tRight\nBelow\n\nAfter the table.');expect(result.paragraph_count).toBe(5);expect(result.table_count).toBe(1);expect(result.paragraphs[2]).toMatchObject({table:1,row:1,cell:2});expect(result.paragraphs.every(p=>result.text.slice(p.start_char,p.end_char)===p.text)).toBe(true);expect(createHash('sha256').update(bytes).digest('hex')).toBe(hash);expect(result.review_required).toBe(false);
 });
 it('marks revisions and untranscribed image content for human review without silently mixing deleted text',async()=>{
  const bytes=await unitDocx('<w:p><w:del><w:r><w:delText>Old identity</w:delText></w:r></w:del><w:ins><w:r><w:t>Revised identity</w:t></w:r></w:ins><w:r><w:drawing/></w:r></w:p>');const result=await extractDocx(bytes);expect(result.text).toBe('Revised identity');expect(result.review_required).toBe(true);expect(result.warnings.some(w=>w.includes('Tracked revisions'))).toBe(true);expect(result.warnings.some(w=>w.includes('images'))).toBe(true);
 });
 it('retains auxiliary prose separately and never fetches external relationships',async()=>{
  const bytes=await unitDocx('<w:p><w:r><w:t>Body</w:t></w:r></w:p>',{'word/header1.xml':`<w:hdr xmlns:w="${WORD_NS}"><w:p><w:r><w:t>Header</w:t></w:r></w:p></w:hdr>`,'word/_rels/document.xml.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="x" Target="https://unreachable.invalid/private" TargetMode="External" Type="hyperlink"/></Relationships>'});const result=await extractDocx(bytes);expect(result.text).toContain('Body\n\n[HEADER — word/header1.xml]\nHeader');expect(result.external_fetch_performed).toBe(false);expect(result.source_parts).toEqual(['word/document.xml','word/header1.xml']);
 });
 it('rejects DTD/entity declarations, macros, path traversal, and impossible expansion sizes before publication',async()=>{
  const xml=`<!DOCTYPE x [<!ENTITY x SYSTEM "file:///private">]><w:document xmlns:w="${WORD_NS}"><w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>`;
  await expect(extractDocx(await unitDocx('',{'word/document.xml':xml}))).rejects.toThrow('docx_xml_entities_forbidden');
  await expect(extractDocx(await unitDocx('',{'word/vbaProject.bin':'not executable'}))).rejects.toThrow('docx_macros_unsupported');
  await expect(extractDocx(await unitDocx('',{'../escape.xml':'<x/>'}))).rejects.toThrow('docx_archive_path_invalid');
  const bomb=await unitDocx('<w:p/>'),central=bomb.indexOf(Buffer.from([0x50,0x4b,0x01,0x02]));bomb.writeUInt32LE(41_000_000,central+24);await expect(extractDocx(bomb)).rejects.toThrow('docx_archive_expansion_limit');
 });
});
