import {readFile} from 'node:fs/promises';
import {parseDocx} from './docx-parser.mjs';
try{process.stdout.write(JSON.stringify(parseDocx(await readFile(process.argv[2]))));}catch(error){process.stderr.write(/^docx_[a-z_]+$/.test(error?.message)?error.message:'docx_extraction_failed');process.exitCode=1;}
