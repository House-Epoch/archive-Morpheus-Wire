// Read-only, loopback-only artifact browser. This is evidence, not a product mock.
import {createServer} from 'node:http';
import {readFile,stat} from 'node:fs/promises';
import {resolve,sep,extname} from 'node:path';
import {fileURLToPath} from 'node:url';
const root=resolve(fileURLToPath(new URL('../verification/creative-proof/',import.meta.url)));
const mimes={'.html':'text/html; charset=utf-8','.json':'application/json; charset=utf-8','.txt':'text/plain; charset=utf-8','.md':'text/plain; charset=utf-8','.png':'image/png','.jpg':'image/jpeg','.mp4':'video/mp4','.pdf':'application/pdf','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'};
const server=createServer(async(req,res)=>{
 if(!['GET','HEAD'].includes(req.method)){res.writeHead(405);res.end();return;}
 try{const pathname=decodeURIComponent(new URL(req.url,'http://127.0.0.1').pathname);const path=resolve(root,'.'+(pathname==='/'?'/index.html':pathname));if(path!==root&&!path.startsWith(root+sep)){res.writeHead(403);res.end();return;}const details=await stat(path);if(!details.isFile())throw new Error('not_file');const bytes=req.method==='HEAD'?null:await readFile(path);res.writeHead(200,{'Content-Type':mimes[extname(path)]??'application/octet-stream','Content-Length':details.size,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'self'; style-src 'unsafe-inline'; img-src 'self'; media-src 'self'; script-src 'none'"});res.end(bytes);}catch{res.writeHead(404);res.end('Artifact unavailable');}
});
server.listen(3010,'127.0.0.1',()=>console.log('Creative proof index listening at http://127.0.0.1:3010'));
