import {readFile} from 'node:fs/promises';
import {getDocument,version} from 'pdfjs-dist/legacy/build/pdf.mjs';
const bytes=await readFile(process.argv[2]);
let task;
try{
 if(bytes.length>20_000_000||!bytes.subarray(0,1024).includes(Buffer.from('%PDF-')))throw Error('pdf_format_invalid');
 task=getDocument({data:new Uint8Array(bytes),isEvalSupported:false,disableFontFace:true,useSystemFonts:false,enableXfa:false,useWorkerFetch:false,disableAutoFetch:true,disableStream:true,stopAtErrors:true,verbosity:0});
 const pdf=await task.promise;if(pdf.numPages>100)throw Error('pdf_page_limit');
 const pages=[];let text='',byteCount=0;
 for(let i=1;i<=pdf.numPages;i++){
  const page=await pdf.getPage(i),content=await page.getTextContent({disableNormalization:false});
  const pageText=content.items.filter(item=>'str' in item).map(item=>item.str+(item.hasEOL?'\n':' ')).join('').trim();
  const separator=pageText&&text?'\n\n':'';text+=separator;const start=text.length;text+=pageText;byteCount+=Buffer.byteLength(separator+pageText,'utf8');if(byteCount>160000)throw Error('pdf_text_limit');
  pages.push({page:i,start_char:start,end_char:text.length,text:pageText});page.cleanup();
 }
 await task.destroy();process.stdout.write(JSON.stringify({parser:'pdfjs-dist@'+version,page_count:pages.length,pages,text:text.trimEnd(),warnings:pages.filter(p=>!p.text).map(p=>`Page ${p.page} has no selectable text; OCR was not performed.`)}));
}catch(error){process.stderr.write(error?.name==='PasswordException'?'pdf_password_unsupported':/^(pdf_)/.test(error?.message)?error.message:'pdf_extraction_failed');process.exitCode=1;try{await task?.destroy();}catch{}}
