import JSZip from 'jszip';
export const WORD_NS='http://schemas.openxmlformats.org/wordprocessingml/2006/main';
/** Isolated parser fixture only. Never uploaded to a live application. */
export async function unitDocx(body:string,parts:Record<string,string>={}){
 const zip=new JSZip();zip.file('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>');
 zip.file('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>');
 zip.file('word/document.xml',`<w:document xmlns:w="${WORD_NS}"><w:body>${body}</w:body></w:document>`);for(const [name,xml]of Object.entries(parts))zip.file(name,xml);return zip.generateAsync({type:'nodebuffer',compression:'DEFLATE'});
}
