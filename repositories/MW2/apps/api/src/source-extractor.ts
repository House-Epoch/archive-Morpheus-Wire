import {spawn} from 'node:child_process';
import {mkdtemp,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {DomainError} from './core.js';
import {removeMediaScratch} from './media-process.js';
export type DocxExtraction={parser:string;format:'docx';paragraph_count:number;table_count:number;paragraphs:{part:string;kind:string;paragraph:number;table:number|null;row:number|null;cell:number|null;text:string;start_char:number;end_char:number}[];text:string;warnings:string[];review_required:boolean;review_reasons:string[];source_parts:string[];original_bytes:number;revision_policy:string;external_fetch_performed:false};
export async function extractDocx(bytes:Buffer):Promise<DocxExtraction>{return runDocumentExtractor(bytes,'docx') as Promise<DocxExtraction>;}
export function pdfExtractionDisposition(extraction:{text:string;pages:{page:number;text:string}[]}){
 const missing_pages=extraction.pages.filter(page=>!page.text.trim()).map(page=>page.page);
 return {status:!extraction.text.trim()?'needs_ocr':missing_pages.length?'needs_review':'extracted',publish_text:!!extraction.text.trim()&&!missing_pages.length,missing_pages} as const;
}
export async function extractPdf(bytes:Buffer):Promise<{parser:string;page_count:number;pages:{page:number;start_char:number;end_char:number;text:string}[];text:string;warnings:string[]}>{
 return runDocumentExtractor(bytes,'pdf') as Promise<{parser:string;page_count:number;pages:{page:number;start_char:number;end_char:number;text:string}[];text:string;warnings:string[]}>;
}
async function runDocumentExtractor(bytes:Buffer,format:'pdf'|'docx'):Promise<unknown>{
 const directory=await mkdtemp(join(tmpdir(),`mw2-media-${format}-`));
 try{
  const path=join(directory,`source.${format}`);await writeFile(path,bytes);
  return await new Promise((resolve,reject)=>{
   const child=spawn(process.execPath,['--max-old-space-size=256',fileURLToPath(new URL(`./${format}-extractor.mjs`,import.meta.url)),path],{windowsHide:true,stdio:['ignore','pipe','pipe'],env:Object.fromEntries(['PATH','SystemRoot','WINDIR','TEMP','TMP'].filter(key=>process.env[key]).map(key=>[key,process.env[key]!]))});
   let stdout='',stderr='';const timer=setTimeout(()=>{child.kill();reject(new DomainError(422,`${format}_processing_timeout`));},60_000);
   child.stdout.on('data',chunk=>{stdout+=String(chunk);if(stdout.length>6_000_000){child.kill();reject(new DomainError(422,`${format}_extraction_output_limit`));}});child.stderr.on('data',chunk=>{stderr=(stderr+String(chunk)).slice(-2000);});child.on('error',()=>{clearTimeout(timer);reject(new DomainError(503,`${format}_extractor_unavailable`));});child.on('close',code=>{clearTimeout(timer);if(code!==0){reject(new DomainError(422,new RegExp(`^${format}_[a-z_]+$`).test(stderr)?stderr:`${format}_extraction_failed`));return;}try{resolve(JSON.parse(stdout));}catch{reject(new DomainError(422,`${format}_extraction_failed`));}});
  });
 }finally{await removeMediaScratch(directory);}
}
