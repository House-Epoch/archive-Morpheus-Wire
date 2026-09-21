import {describe,it,expect} from 'vitest';
import {PDFDocument,StandardFonts} from 'pdf-lib';
import {extractPdf,pdfExtractionDisposition} from './source-extractor.js';
describe('bounded original PDF extraction',()=>{
 it('extracts actual page text with resolvable retained page anchors',async()=>{const pdf=await PDFDocument.create(),font=await pdf.embedFont(StandardFonts.Helvetica);pdf.addPage().drawText('Isolated unit text: Mira keeps the red toolbox.',{font});pdf.addPage().drawText('Second page preserves the unknown speaker.',{font});const result=await extractPdf(Buffer.from(await pdf.save()));expect(result.page_count).toBe(2);expect(result.parser).toBe('pdfjs-dist@6.3.289');for(const page of result.pages)expect(result.text.slice(page.start_char,page.end_char)).toBe(page.text);expect(result.text).toContain('unknown speaker');},20000);
 it('reports an image-only page as requiring OCR rather than fabricated text',async()=>{const pdf=await PDFDocument.create();pdf.addPage();const result=await extractPdf(Buffer.from(await pdf.save()));expect(result.text).toBe('');expect(result.warnings).toHaveLength(1);});
 it('rejects files that are not PDFs',async()=>{await expect(extractPdf(Buffer.from('Not a PDF'))).rejects.toThrow('pdf_format_invalid');});
 it('holds partial PDFs for missing-page review and keeps every page anchor resolvable',async()=>{const pdf=await PDFDocument.create();pdf.addPage().drawText('Readable isolated page.');pdf.addPage();pdf.addPage().drawText('Later readable page.');const result=await extractPdf(Buffer.from(await pdf.save()));expect(pdfExtractionDisposition(result)).toEqual({status:'needs_review',publish_text:false,missing_pages:[2]});for(const page of result.pages)expect(result.text.slice(page.start_char,page.end_char)).toBe(page.text);});
});
