import {inflateRawSync} from 'node:zlib';
import {SaxesParser} from 'saxes';
const W=new Set(['http://schemas.openxmlformats.org/wordprocessingml/2006/main','http://purl.oclc.org/ooxml/wordprocessingml/main']);
const LIMITS={max_bytes:20_000_000,max_entries:1000,max_total_uncompressed:40_000_000,max_xml_bytes:8_000_000,max_text_bytes:160_000,max_paragraphs:20_000};
const fail=code=>{throw new Error(code);};
const crcTable=Uint32Array.from({length:256},(_,n)=>{let c=n;for(let k=0;k<8;k++)c=c&1?0xedb88320^(c>>>1):c>>>1;return c>>>0;});
function crc32(bytes){let crc=0xffffffff;for(const b of bytes)crc=crcTable[(crc^b)&255]^(crc>>>8);return (crc^0xffffffff)>>>0;}
function zipEntries(bytes){
 if(bytes.length<22||bytes.length>LIMITS.max_bytes)fail('docx_archive_size_limit');
 let end=-1;for(let i=bytes.length-22;i>=Math.max(0,bytes.length-65557);i--)if(bytes.readUInt32LE(i)===0x06054b50&&i+22+bytes.readUInt16LE(i+20)===bytes.length){end=i;break;}
 if(end<0)fail('docx_archive_invalid');const count=bytes.readUInt16LE(end+10),directorySize=bytes.readUInt32LE(end+12),directoryStart=bytes.readUInt32LE(end+16);
 if(bytes.readUInt16LE(end+4)||bytes.readUInt16LE(end+6)||bytes.readUInt16LE(end+8)!==count||count===65535||!count||count>LIMITS.max_entries||directoryStart+directorySize!==end)fail('docx_archive_layout_unsupported');
 const entries=new Map(),folded=new Set();let offset=directoryStart,total=0;const ranges=[];
 for(let n=0;n<count;n++){
  if(offset+46>end||bytes.readUInt32LE(offset)!==0x02014b50)fail('docx_archive_invalid');
  const flags=bytes.readUInt16LE(offset+8),method=bytes.readUInt16LE(offset+10),crc=bytes.readUInt32LE(offset+16),compressed=bytes.readUInt32LE(offset+20),size=bytes.readUInt32LE(offset+24),nameLength=bytes.readUInt16LE(offset+28),extra=bytes.readUInt16LE(offset+30),comment=bytes.readUInt16LE(offset+32),local=bytes.readUInt32LE(offset+42);
  if(offset+46+nameLength+extra+comment>end||flags&1||![0,8].includes(method)||size===0xffffffff||compressed===0xffffffff||local===0xffffffff||bytes.readUInt16LE(offset+34)!==0)fail('docx_archive_layout_unsupported');
  let name;try{name=new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(offset+46,offset+46+nameLength));}catch{fail('docx_archive_path_invalid');}
  if(!name||name.includes('\\')||name.startsWith('/')||name.includes('\0')||name.split('/').some(p=>p==='..'||p==='.')||folded.has(name.toLowerCase()))fail('docx_archive_path_invalid');folded.add(name.toLowerCase());
  if(/vba(project|data)|macroenabled/i.test(name))fail('docx_macros_unsupported');
  total+=size;if(total>LIMITS.max_total_uncompressed||size>LIMITS.max_total_uncompressed||size>Math.max(1,compressed)*200)fail('docx_archive_expansion_limit');
  if(local+30>directoryStart||bytes.readUInt32LE(local)!==0x04034b50||bytes.readUInt16LE(local+6)!==flags||bytes.readUInt16LE(local+8)!==method)fail('docx_archive_invalid');
  const localNameLength=bytes.readUInt16LE(local+26),localExtra=bytes.readUInt16LE(local+28),start=local+30+localNameLength+localExtra;
  if(start+compressed>directoryStart||!bytes.subarray(local+30,local+30+localNameLength).equals(bytes.subarray(offset+46,offset+46+nameLength)))fail('docx_archive_invalid');
  ranges.push([local,start+compressed]);entries.set(name,{name,method,crc,size,start,compressed});offset+=46+nameLength+extra+comment;
 }
 if(offset!==end)fail('docx_archive_invalid');ranges.sort((a,b)=>a[0]-b[0]);for(let i=1;i<ranges.length;i++)if(ranges[i][0]<ranges[i-1][1])fail('docx_archive_overlap');
 return entries;
}
function xmlPart(bytes,entry){
 if(!entry||entry.size>LIMITS.max_xml_bytes)fail('docx_xml_part_unavailable');let expanded;
 try{const input=bytes.subarray(entry.start,entry.start+entry.compressed);expanded=entry.method===0?input:inflateRawSync(input,{maxOutputLength:Math.max(1,Math.min(entry.size,LIMITS.max_xml_bytes))});}catch{fail('docx_archive_expansion_invalid');}
 if(expanded.length!==entry.size||crc32(expanded)!==entry.crc)fail('docx_archive_integrity_failed');
 try{const text=new TextDecoder('utf-8',{fatal:true}).decode(expanded);if(/<!DOCTYPE|<!ENTITY/i.test(text))fail('docx_xml_entities_forbidden');return text;}catch(error){if(error.message?.startsWith('docx_'))throw error;fail('docx_xml_encoding_unsupported');}
}
function parseXml(xml,onOpen,onText=()=>{},onClose=()=>{}){
 const parser=new SaxesParser({xmlns:true});let depth=0,elements=0;parser.on('doctype',()=>fail('docx_xml_entities_forbidden'));parser.on('error',()=>fail('docx_xml_invalid'));
 parser.on('opentag',tag=>{if(++depth>128||++elements>300000)fail('docx_xml_complexity_limit');onOpen(tag);});parser.on('text',onText);parser.on('cdata',onText);parser.on('closetag',tag=>{onClose(tag);depth--;});parser.write(xml).close();
}
const attribute=(tag,name)=>Object.values(tag.attributes).find(a=>a.local===name)?.value;
export function validateDocxContainer(bytes){
 const entries=zipEntries(bytes);if(!entries.has('word/document.xml')||!entries.has('[Content_Types].xml')||!entries.has('_rels/.rels'))fail('docx_required_parts_missing');
 let bodyType=false;parseXml(xmlPart(bytes,entries.get('[Content_Types].xml')),tag=>{const type=attribute(tag,'ContentType')??'';if(/macroEnabled|vbaProject/i.test(type))fail('docx_macros_unsupported');if(tag.local==='Override'&&attribute(tag,'PartName')==='/word/document.xml'&&type==='application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml')bodyType=true;});
 if(!bodyType)fail('docx_document_type_unsupported');let bodyRelationship=false;parseXml(xmlPart(bytes,entries.get('_rels/.rels')),tag=>{if(tag.local==='Relationship'&&(attribute(tag,'Type')??'').endsWith('/officeDocument')){if(attribute(tag,'TargetMode')==='External'||!['word/document.xml','/word/document.xml'].includes(attribute(tag,'Target')))fail('docx_document_relationship_unsupported');bodyRelationship=true;}});if(!bodyRelationship)fail('docx_required_parts_missing');return entries;
}
export function parseDocx(bytes){
 const entries=validateDocxContainer(bytes),warnings=new Set(),reviewReasons=new Set(),blocks=[];let paragraphIndex=0,tableIndex=0,externalLinks=0;
 const warn=(message,review=false)=>{warnings.add(message);if(review)reviewReasons.add(message);};
 for(const [name,entry]of entries){if(name.endsWith('.rels'))parseXml(xmlPart(bytes,entry),tag=>{if(tag.local==='Relationship'&&attribute(tag,'TargetMode')==='External')externalLinks++;});if(/^word\/(media|embeddings)\//.test(name))warn('Embedded images or objects are retained in the original file; their visual content is not transcribed.',true);}
 if(externalLinks)warn('External relationships were retained as metadata only. No linked content was fetched.');
 function readPart(name,kind){
  let current=null,textDepth=0,suppressed=0,body=false;const stack=[],tables=[];
  parseXml(xmlPart(bytes,entries.get(name)),tag=>{
   stack.push(tag);const w=W.has(tag.uri);if(w&&tag.local==='body')body=true;if(kind!=='body')body=true;
   if(!body)return;
   if(w&&['del','moveFrom'].includes(tag.local)){suppressed++;warn('Tracked revisions exist. Deleted or moved-from text is excluded; inserted or moved-to text is included.',true);}
   if(w&&['ins','moveTo'].includes(tag.local))warn('Tracked revisions exist. Deleted or moved-from text is excluded; inserted or moved-to text is included.',true);
   if(w&&['drawing','pict','object','altChunk','txbxContent'].includes(tag.local)){warn('Embedded images, text boxes, or imported objects are retained but not interpreted.',true);suppressed++;}
   if(suppressed)return;
   if(w&&tag.local==='tbl')tables.push({table:++tableIndex,row:0,cell:0});if(w&&tag.local==='tr'&&tables.length){tables.at(-1).row++;tables.at(-1).cell=0;}if(w&&tag.local==='tc'&&tables.length)tables.at(-1).cell++;
   if(w&&tag.local==='p'){if(current)fail('docx_nested_paragraph_unsupported');if(++paragraphIndex>LIMITS.max_paragraphs)fail('docx_paragraph_limit');current={part:name,kind,paragraph:paragraphIndex,table:tables.at(-1)?.table??null,row:tables.at(-1)?.row??null,cell:tables.at(-1)?.cell??null,text:''};}
   if(w&&tag.local==='t'&&current)textDepth++;
   if(current&&w&&tag.local==='tab')current.text+='\t';if(current&&w&&['br','cr'].includes(tag.local))current.text+='\n';
   if(w&&tag.local==='numPr')warn('Automatic list numbering is represented by paragraph order; generated numbering labels are not reconstructed.');
   if(w&&tag.local==='instrText')warn('Field instructions are not executed. Existing visible field results are retained.');
   if(w&&['footnoteReference','endnoteReference'].includes(tag.local)){if(current)current.text+=` [${tag.local==='footnoteReference'?'footnote':'endnote'} ${attribute(tag,'id')??'?'}]`;}
  },value=>{if(current&&textDepth&&!suppressed){current.text+=value;if(Buffer.byteLength(current.text)>LIMITS.max_text_bytes)fail('docx_text_limit');}},tag=>{
   const w=W.has(tag.uri);if(w&&tag.local==='t'&&textDepth&&!suppressed)textDepth--;
   if(w&&tag.local==='p'&&current&&!suppressed){blocks.push(current);current=null;}
   if(w&&tag.local==='tbl'&&tables.length&&!suppressed)tables.pop();if(w&&['del','moveFrom','drawing','pict','object','altChunk','txbxContent'].includes(tag.local)&&suppressed)suppressed--;
   if(w&&tag.local==='body')body=false;stack.pop();
  });
 }
 readPart('word/document.xml','body');
 for(const name of [...entries.keys()].filter(name=>/^word\/(header\d+|footer\d+|footnotes|endnotes)\.xml$/.test(name)).sort()){const kind=name.includes('header')?'header':name.includes('footer')?'footer':name.includes('footnotes')?'footnotes':'endnotes';const before=blocks.length;readPart(name,kind);if(blocks.slice(before).some(block=>block.text.trim()))warn('Header, footer, footnote, or endnote text is appended after the document body with its part identified.');}
 if(entries.has('word/comments.xml'))warn('Review comments are retained in the original file and excluded from story text.',true);
 let text='',previous=null,byteCount=0;const paragraphs=[];
 for(const block of blocks){let separator=previous?'\n\n':'';if(previous?.part!==block.part&&block.kind!=='body')separator+=`[${block.kind.toUpperCase()} — ${block.part}]\n`;else if(previous&&block.table!==null&&previous.table===block.table)separator=previous.row===block.row?(previous.cell===block.cell?'\n':'\t'):'\n';text+=separator;const start=text.length;text+=block.text;byteCount+=Buffer.byteLength(separator+block.text,'utf8');if(byteCount>LIMITS.max_text_bytes)fail('docx_text_limit');paragraphs.push({...block,start_char:start,end_char:text.length});previous=block;}
 if(!text.trim())warn('No readable document text was found.',true);
 return {parser:'mw2-ooxml@1+saxes@6.0.0',format:'docx',paragraph_count:paragraphs.length,table_count:tableIndex,paragraphs,text,warnings:[...warnings],review_required:reviewReasons.size>0,review_reasons:[...reviewReasons],source_parts:[...new Set(paragraphs.map(p=>p.part))],original_bytes:bytes.length,revision_policy:'visible_final_text_with_review',external_fetch_performed:false};
}
