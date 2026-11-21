import {createHash} from 'node:crypto';
import type {DialogueCandidate,PreparedSource,SourceChunk,SourceRange,SourceSection,SourceSegmentationInput,SourceTextSpan} from '@morpheus-wire/contracts';

interface Line {start:number;end:number;next:number;text:string;indent:number;number:number}
const VERSION='mw2-source-structure-v2' as const;
const digest=(value:string)=>createHash('sha256').update(value,'utf8').digest('hex');
const scenePattern=/^(?:(?:INT|EXT|INT\s*\/\s*EXT|EXT\s*\/\s*INT|I\s*\/\s*E)\.?)(?:\s|\.|-)/iu;
function headingKind(text:string):SourceSection['kind']|null{
 const value=text.trim();
 if(/^\[(?:HEADER|FOOTER|FOOTNOTES|ENDNOTES) — word\/[^\]]+\.xml\]$/u.test(value))return 'document_auxiliary';
 if(scenePattern.test(value))return 'scene_heading';
 if(/^(?:STORY\s+)?PAGE\s+\d+(?:\s*(?:[:|—–-]).*)?$/iu.test(value))return 'story_page';
 if(/^#{1,6}\s+\S/u.test(value)||/^(?:ACT|CHAPTER|PART|PROLOGUE|EPILOGUE)(?:\s+(?:[\dIVXLCDM]+|ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|TEN))?(?:\s*[:.—–-].*)?$/iu.test(value))return 'prose_section';
 return null;
}
function cueHint(text:string):string|null{
 const value=text.trim();
 if(!value||value.length>100||headingKind(value)||/^(?:FADE|CUT TO|SMASH CUT|DISSOLVE|MATCH CUT|SUPER|TITLE|TITLE CARD|CREDITS|MONTAGE|END MONTAGE|THE END|END OF|CONTINUED|INSERT|CLOSE ON|ANGLE ON|BACK TO|ON SCREEN|INTERCUT)\b/u.test(value))return null;
 if(value!==value.toLocaleUpperCase('en-US')||!/[\p{L}]/u.test(value)||!/^\p{L}[\p{L}\p{N}\s/&#.'’()−–—-]*$/u.test(value))return null;
 const hint=value.replace(/\s*\((?:CONT['’]?D|CONTINUED|V\.?O\.?|O\.?S\.?|O\.?C\.?)\)/giu,'').trim();
 return hint&&hint.split(/\s+/u).length<=8?hint:null;
}

/** Mechanical indexing only: every dialogue result still requires semantic speech/speaker classification. */
export function prepareSource(input:SourceSegmentationInput,maxChars=6000):PreparedSource{
 if(!input.id||!input.revision_id)throw new Error('source_identity_required');
 if(!Number.isInteger(maxChars)||maxChars<2||maxChars>12000)throw new Error('source_chunk_limit_invalid');
 const text=input.authored_text,lines:Line[]=[];
 for(let offset=0;offset<text.length;){
  const match=/\r\n|\n|\r/g;match.lastIndex=offset;const newline=match.exec(text);const end=newline?.index??text.length,next=newline?end+newline[0].length:end,value=text.slice(offset,end);
  lines.push({start:offset,end,next,text:value,indent:value.length-value.trimStart().length,number:lines.length+1});offset=next;
 }
 const lineAt=(position:number)=>{
  if(!lines.length)return 1;let low=0,high=lines.length-1;
  while(low<high){const mid=Math.ceil((low+high)/2);if(lines[mid]!.start<=position)low=mid;else high=mid-1;}return lines[low]!.number;
 };
 const range=(start:number,end:number):SourceRange=>({start,end,line_start:lineAt(start),line_end:lineAt(Math.max(start,end-1))});
 const span=(start:number,end:number):SourceTextSpan=>({...range(start,end),text:text.slice(start,end)});
 // Include the content hash so accidentally reused revision IDs cannot silently reuse old anchors.
 const textHash=digest(text),namespace=digest(JSON.stringify([VERSION,input.id,input.revision_id,textHash]));
 const stableId=(kind:string,start:number,end:number)=>`${kind}_${digest(`${namespace}:${kind}:${start}:${end}`)}`;
 let auxiliaryPart=false;
 const headers=lines.flatMap<{line:Line;kind:SourceSection['kind']}>(line=>{const kind=headingKind(line.text);if(kind==='document_auxiliary'){auxiliaryPart=true;return[{line,kind}];}return kind&&!auxiliaryPart?[{line,kind}]:[];});
 // Literal story-page labels own their narrative, including repeated ACT headings.
 // Nest subordinate headings rather than turning each page into a label-only section.
 let withinStoryPage=false;
 const sectionHeaders=headers.filter(header=>{
  if(header.kind==='story_page'){withinStoryPage=true;return true;}
  if(header.kind==='document_auxiliary'){withinStoryPage=false;return true;}
  return !(withinStoryPage&&(header.kind==='prose_section'||header.kind==='scene_heading'));
 });
 const headingRange=(line:Line)=>range(line.start+line.indent,line.end-(line.text.length-line.text.trimEnd().length));
 const sections:SourceSection[]=[];
 const addSection=(start:number,end:number,title:string,kind:SourceSection['kind'],heading:SourceRange|null)=>{
  const nested_headings:SourceSection['nested_headings']=kind==='story_page'?headers.flatMap(header=>header.line.start>start&&header.line.start<end&&(header.kind==='prose_section'||header.kind==='scene_heading')?[{...headingRange(header.line),title:header.line.text.trim(),kind:header.kind}]:[]):[];
  sections.push({...range(start,end),id:stableId('section',start,end),local_id:`s${sections.length+1}`,title,kind,heading,nested_headings});
 };
 if(text.length&&(!sectionHeaders.length||sectionHeaders[0]!.line.start>0))addSection(0,sectionHeaders[0]?.line.start??text.length,input.title||'Source opening','preamble',null);
 for(const[index,header]of sectionHeaders.entries())addSection(header.line.start,sectionHeaders[index+1]?.line.start??text.length,header.line.text.trim(),header.kind,headingRange(header.line));
 const sectionAt=(start:number)=>sections.find(s=>start>=s.start&&start<s.end)??null;
 const overlaps=(a:{start:number;end:number},b:{start:number;end:number})=>a.start<b.end&&b.start<a.end;
 const chunks:SourceChunk[]=[];
 for(let start=0;start<text.length;){
  const limit=Math.min(text.length,start+maxChars);let end=limit;
  if(limit<text.length){
   const preferredMinimum=start+Math.floor(maxChars*.5);
   const sectionBoundary=sections.filter(s=>s.start>=preferredMinimum&&s.start<=limit).at(-1)?.start;
   const paragraphBoundary=lines.filter(l=>!l.text.trim()&&l.next>=preferredMinimum&&l.next<=limit).at(-1)?.next;
   const lineBoundary=lines.filter(l=>l.next>=preferredMinimum&&l.next<=limit).at(-1)?.next;
   end=sectionBoundary??paragraphBoundary??lineBoundary??limit;
   // A UTF-16 pair and a CRLF newline each stay intact even for a forced split.
   if(end>start&&end<text.length&&((/[\uD800-\uDBFF]/u.test(text[end-1]!)&&/[\uDC00-\uDFFF]/u.test(text[end]!))||(text[end-1]==='\r'&&text[end]==='\n')))end--;
  }
  const chunkRange=range(start,end);chunks.push({...chunkRange,id:stableId('chunk',start,end),local_id:`c${chunks.length+1}`,text:text.slice(start,end),section_ids:sections.filter(s=>overlaps(s,chunkRange)).map(s=>s.id)});start=end;
 }
 const candidates:DialogueCandidate[]=[];
 const addCandidate=(candidate:Omit<DialogueCandidate,'id'|'local_id'|'source_id'|'source_revision_id'|'section_id'|'chunk_ids'|'speech_status'|'scene_heading'>)=>{
  const section=sectionAt(candidate.start),precedingScene=headers.filter(s=>s.kind==='scene_heading'&&s.line.start<=candidate.start).at(-1);
  candidates.push({...candidate,id:stableId(candidate.origin,candidate.start,candidate.end),local_id:'',source_id:input.id,source_revision_id:input.revision_id,section_id:section?.id??null,chunk_ids:chunks.filter(c=>overlaps(c,candidate)).map(c=>c.id),speech_status:'needs_classification',scene_heading:precedingScene?.line.text.trim()??null});
 };
 for(let i=0;i<lines.length;i++){
  const line=lines[i]!,hint=cueHint(line.text);if(!hint)continue;
  // A cue at the left margin needs an explicit paragraph boundary. Indented cues retain screenplay layout evidence.
  if(line.indent===0&&i>0&&lines[i-1]!.text.trim())continue;
  const spoken:SourceTextSpan[]=[],directions:SourceTextSpan[]=[];let end=line.end,last=i,parenthesisDepth=0;
  for(let j=i+1;j<lines.length;j++){
   const next=lines[j]!,trimmed=next.text.trim();if(!trimmed||headingKind(trimmed))break;
   if(line.indent>0&&next.indent===0)break;
   if(!parenthesisDepth&&cueHint(next.text)&&next.indent>=line.indent)break;
   const content=span(next.start+next.indent,next.end);
   if(parenthesisDepth>0||trimmed.startsWith('(')){
    directions.push(content);parenthesisDepth+=Array.from(trimmed).filter(c=>c==='(').length-Array.from(trimmed).filter(c=>c===')').length;parenthesisDepth=Math.max(0,parenthesisDepth);
   }else spoken.push(content);
   end=next.end;last=j;
  }
  if(!spoken.length)continue;
  addCandidate({...range(line.start,end),origin:'screenplay_cue',raw_text:text.slice(line.start,end),text:spoken.map(s=>s.text).join('\n'),spoken_spans:spoken,raw_cue:line.text.trim(),speaker_hint:hint,cue:span(line.start+line.indent,line.end),parentheticals:directions,delivery:/\(V\.?O\.?\)/iu.test(line.text)?'voice_over':/\(O\.?[SC]\.?\)/iu.test(line.text)?'off_screen':'unspecified',collective_hint:/^(?:ALL|BOTH|EVERYONE|CROWD|GROUP|CHORUS)\b/u.test(hint)||/\s(?:&|AND)\s/u.test(hint),quote_style:null});i=last;
 }
 const cueCandidates=[...candidates];
 const escaped=(offset:number)=>{let slashes=0;for(let j=offset-1;j>=0&&text[j]==='\\';j--)slashes++;return slashes%2===1;};
 const unmatchedQuotes:SourceTextSpan[]=[];
 const quotePairs=[{open:'"',close:'"',style:'straight_double'},{open:'“',close:'”',style:'curly_double'},{open:'‘',close:'’',style:'curly_single'}] as const;
 for(const pair of quotePairs){
  let open=-1,blockIndex=0;
  for(let i=0;i<text.length;i++){
   while(cueCandidates[blockIndex]&&cueCandidates[blockIndex]!.end<=i)blockIndex++;
   const block=cueCandidates[blockIndex];if(block&&i>=block.start&&i<block.end){i=block.end-1;if(open>=0)unmatchedQuotes.push(span(open,open+1));open=-1;continue;}
   const char=text[i];if(char!==pair.open&&char!==pair.close)continue;if(escaped(i))continue;
   if(pair.style==='curly_single'&&/[\p{L}\p{N}]/u.test(text[i-1]??'')&&/[\p{L}\p{N}]/u.test(text[i+1]??''))continue;
   if(open<0){if(char===pair.open)open=i;else if(!(pair.style==='curly_single'&&/[\p{L}\p{N}]/u.test(text[i-1]??'')))unmatchedQuotes.push(span(i,i+1));continue;}
   if(char!==pair.close)continue;
   const content=span(open+1,i);
   if(content.text.trim())addCandidate({...range(open,i+1),origin:'prose_quote',raw_text:text.slice(open,i+1),text:content.text,spoken_spans:[content],raw_cue:null,speaker_hint:null,cue:null,parentheticals:[],delivery:'unspecified',collective_hint:false,quote_style:pair.style});open=-1;
  }
  if(open>=0)unmatchedQuotes.push(span(open,open+1));
 }
 candidates.sort((a,b)=>a.start-b.start||a.end-b.end);candidates.forEach((c,index)=>c.local_id=`d${index+1}`);
 return {source_id:input.id,source_revision_id:input.revision_id,title:input.title,algorithm:VERSION,offset_unit:'utf16_code_unit',text_length:text.length,text_sha256:textHash,max_chars:maxChars,chunks,candidates,structure:{sections,line_count:lines.length,scene_heading_count:headers.filter(s=>s.kind==='scene_heading').length,story_page_count:sections.filter(s=>s.kind==='story_page').length,screenplay_candidate_count:cueCandidates.length,quote_candidate_count:candidates.length-cueCandidates.length,spoken_physical_line_count:cueCandidates.reduce((n,c)=>n+c.spoken_spans.length,0),unmatched_quotes:unmatchedQuotes.sort((a,b)=>a.start-b.start)}};
}
