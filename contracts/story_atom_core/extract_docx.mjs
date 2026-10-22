// Use the pinned DOCX decoder, including text in tables and nested structures.
import {readFileSync} from 'node:fs';
import {docxToText} from './service/docx.mjs';
try { process.stdout.write(docxToText(readFileSync(0))); }
catch(error) { process.stderr.write(error.message); process.exitCode=1; }
