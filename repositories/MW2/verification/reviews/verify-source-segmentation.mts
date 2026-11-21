import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {prepareSource} from '../../apps/api/src/source-segmentation.js';
import {extractDocx} from '../../apps/api/src/source-extractor.js';
import {PreparedSourceSchema,type PreparedSource} from '@morpheus-wire/contracts';

// Read-only actual-source proof. Review files are outputs; nothing is imported into the application.
const power=JSON.parse(await readFile('verification/reviews/power-rangers-source-structure.json','utf8'));
const inter=JSON.parse(await readFile('verification/reviews/interknotted-source-paragraphs.json','utf8'));
const hash=(value:Buffer)=>createHash('sha256').update(value).digest('hex');
function verify(text:string,p:PreparedSource){
 PreparedSourceSchema.parse(p);assert.equal(p.chunks.map(c=>c.text).join(''),text);
 for(const [index,chunk] of p.chunks.entries()){
  assert.equal(chunk.start,index?p.chunks[index-1]!.end:0);assert.ok(chunk.text.length<=p.max_chars);assert.equal(text.slice(chunk.start,chunk.end),chunk.text);
 }
 assert.equal(p.chunks.at(-1)?.end??0,text.length);
 for(const [index,section] of p.structure.sections.entries()){
  assert.equal(section.start,index?p.structure.sections[index-1]!.end:0);assert.ok(p.chunks.some(c=>c.section_ids.includes(section.id)));
  if(section.heading)assert.equal(text.slice(section.heading.start,section.heading.end),section.title);
  for(const heading of section.nested_headings){assert.equal(text.slice(heading.start,heading.end),heading.title);assert.ok(heading.start>=section.start&&heading.end<=section.end);}
 }
 assert.equal(p.structure.sections.at(-1)?.end??0,text.length);
 for(const c of p.candidates){
  assert.equal(text.slice(c.start,c.end),c.raw_text);assert.equal(c.speech_status,'needs_classification');assert.ok(c.section_id&&c.chunk_ids.length);
  for(const span of [...c.spoken_spans,...c.parentheticals,...(c.cue?[c.cue]:[])])assert.equal(text.slice(span.start,span.end),span.text);
 }
 const {sections,unmatched_quotes,...counts}=p.structure;
 return {source_id:p.source_id,source_revision_id:p.source_revision_id,text_sha256:p.text_sha256,text_length:p.text_length,chunk_limit:p.max_chars,chunks:p.chunks.length,section_count:sections.length,auxiliary_sections:sections.filter(s=>s.kind==='document_auxiliary').length,counts,unmatched_quotes,all_chunks_and_sections_cover_exact_source:true,all_spoken_and_parenthetical_and_cue_spans_round_trip:true};
}
const pb=await readFile(power.source.path);assert.equal(hash(pb),power.source.sha256);
const pp=prepareSource({id:'read-only-power-rangers',revision_id:power.source.sha256,title:'Power Rangers',authored_text:pb.toString('utf8')},6000);
assert.equal(pp.structure.scene_heading_count,89);assert.equal(pp.structure.screenplay_candidate_count,553);assert.equal(pp.structure.spoken_physical_line_count,978);
const cues=pp.candidates.filter(c=>c.origin==='screenplay_cue');
for(const [index,expected]of power.dialogue_blocks.entries()){
 const candidate=cues[index]!;assert.equal(candidate.line_start,expected.cue_line);assert.equal(candidate.raw_cue,expected.cue);assert.equal(candidate.text,expected.text);assert.deepEqual(candidate.spoken_spans.map(s=>({line:s.line_start,text:s.text})),expected.spoken_lines);
}
assert.deepEqual(pp.structure.sections.filter(s=>s.kind==='scene_heading').map(s=>({line:s.line_start,heading:s.title})),power.scenes.map((s:any)=>({line:s.line,heading:s.heading})));
const ib=await readFile(inter.source_path);assert.equal(hash(ib),inter.sha256);const extracted=await extractDocx(ib);
const ip=prepareSource({id:'read-only-interknotted',revision_id:inter.sha256,title:'Interknotted',authored_text:extracted.text},12000);
assert.equal(ip.structure.story_page_count,44);assert.equal(ip.structure.screenplay_candidate_count,0);assert.equal(ip.structure.quote_candidate_count,452);
assert.equal(ip.candidates[0]!.text,'The Last Fall');assert.ok(ip.candidates.some(c=>c.text==='almost figured out the hard part.'));
const pages=ip.structure.sections.filter(s=>s.kind==='story_page');assert.equal(ip.structure.sections.length,47);
assert.equal(pages.reduce((n,s)=>n+s.nested_headings.length,0),44);
const pageOwnership=[];let currentPage:typeof pages[number]|undefined;
for(const paragraph of extracted.paragraphs.filter(p=>p.kind==='body')){
 if(/^STORY PAGE \d+$/u.test(paragraph.text.trim()))currentPage=pages.find(s=>s.start===paragraph.start_char);
 if(!currentPage||!paragraph.text.trim())continue;
 assert.ok(paragraph.start_char>=currentPage.start&&paragraph.end_char<=currentPage.end,`paragraph_${paragraph.paragraph}_page_ownership`);
 pageOwnership.push({paragraph:paragraph.paragraph,page:currentPage.title,start:paragraph.start_char,end:paragraph.end_char});
}
for(const page of pages){assert.ok(page.end-page.start>page.title.length+100);assert.ok(pageOwnership.some(p=>p.page===page.title&&p.end-p.start>100));}
for(const candidate of ip.candidates.filter(c=>c.start>=pages[0]!.start&&c.end<=pages.at(-1)!.end)){const page=pages.find(p=>candidate.start>=p.start&&candidate.start<p.end);assert.equal(candidate.section_id,page?.id);}
const report={checked_at:new Date().toISOString(),algorithm:ip.algorithm,method:'Read original user TXT/DOCX bytes, verify SHA, run production DOCX extractor and pure mechanical scanner. No DB, storage, provider requests or product records.',power_rangers:{original_sha256:hash(pb),...verify(pb.toString('utf8'),pp),all_553_blocks_and_978_spoken_lines_match_independent_parser:true,all_89_headings_match_independent_parser:true},interknotted:{original_sha256:hash(ib),...verify(extracted.text,ip),production_docx_extractor:extracted.parser,title_and_retrospective_quote_kept_as_unclassified_occurrences:true,story_pages_own_narrative_until_next_page:true,nested_act_headings:44,paragraphs_with_verified_page_ownership:pageOwnership.length,page_ownership:pageOwnership},limitation:'These checks prove deterministic source retention and candidate coverage for the supplied documents, not semantic Bible correctness or provider execution.'};
await writeFile('verification/reviews/source-segmentation-verification.json',JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({...report,interknotted:{...report.interknotted,page_ownership:'Full exact paragraph/page mapping saved in report JSON'}},null,2));
