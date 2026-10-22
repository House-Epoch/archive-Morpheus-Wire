// Pure local compositor adapter. Pinned composition algorithms receive only
// explicit project bytes; this process has no provider or cloud repository.
import fs from 'node:fs';
import {createHash, randomUUID} from 'node:crypto';
import {spawn} from 'node:child_process';
import {composeBoardSheets, directorBoard, assembleWorkspace, splitBoards, dissectAfterIngest} from './src/core/compose/service.js';
import {renderAssembly} from './src/core/compose/assembly.js';
import {ROUTES, PRICE_TABLE} from './src/core/execution/routes.js';
import {styleTransferRequests} from './src/core/compose/style-transfer.js';
import {compareDialogue} from './src/core/execution/dialogue.js';
const req = JSON.parse(fs.readFileSync(0, 'utf8'));
const assets = req.assets || {}, links = [], flags = [];
const sha = b => createHash('sha256').update(b).digest('hex');
const id = () => 'media_' + randomUUID().replaceAll('-', '');
const ctx = {
  owner: 'local',
  repo: {
    download: async key => Buffer.from(assets[key].bytes, 'base64'),
    store: async (key, bytes, mime) => { Object.assign(assets[key], {bytes:bytes.toString('base64'), mime_type:mime}); },
    media: async (_owner, action, p) => {
      if (action === 'media_capability') { if (!assets[p.media_id]) throw Error('unknown media'); return assets[p.media_id]; }
      if (['derived_reserve','derive_reserve'].includes(action)) {
        const media_id = id();
        assets[media_id] = {...p, media_id, object_path:media_id, status:'pending', variant:p.clean_media_id?'tagged':'clean'};
        return assets[media_id];
      }
      if (action === 'derive_finalize') { Object.assign(assets[p.media_id],p,{status:'ready'}); return assets[p.media_id]; }
      if (action === 'node_link') {
        const a = assets[p.media_id];
        const link = {...p, link_id:'link_'+randomUUID().replaceAll('-',''), variant:a.variant, is_current:true};
        links.push(link); return {links:[link]};
      }
      if (action === 'synced') return {link_ids:p.link_ids};
      if (action === 'node_links') return {links:req.links || []};
      if (action === 'audio_get') return req.audio || {};
      throw Error('unsupported local compositor storage action: '+action);
    },
    audio: async () => req.audio || {},
  },
  storyAtom: {linkMedia:async () => ({delivered:true,held:false}), raiseFlag:async (_owner,p) => {flags.push(p);}},
};
const runFfmpeg = args => new Promise((resolve,reject)=>{
  const p=spawn(req.ffmpeg || 'ffmpeg',args,{windowsHide:true,stdio:['ignore','ignore','pipe']});
  let error=''; p.stderr.on('data',b=>{error=(error+b).slice(-2000)});
  const timer=setTimeout(()=>{p.kill();reject(Error('assembly timed out'));},120000);
  p.on('error',e=>{clearTimeout(timer);reject(e)});
  p.on('close',code=>{clearTimeout(timer);code===0?resolve():reject(Error('assembly failed: '+error))});
});
try {
  let result;
  switch(req.operation) {
    case 'routes': result={routes:ROUTES,prices:PRICE_TABLE};break;
    case 'compare_dialogue': result=compareDialogue(req.arguments.transcript,req.arguments.time_points);break;
    case 'plan_boards': result={boards:splitBoards(req.arguments.time_points)};break;
    case 'prepare_style_transfer': result={requests:styleTransferRequests(req.arguments)};break;
    case 'compose_board_sheets': result=await composeBoardSheets(ctx,req.arguments);break;
    case 'compose_director_board': result=await directorBoard(ctx,req.arguments);break;
    case 'assemble_workspace': result=await assembleWorkspace(ctx,req.arguments,input=>renderAssembly(runFfmpeg,input));break;
    case 'dissect': result=await dissectAfterIngest(ctx,req.arguments.job,{...req.arguments.file,bytes:Buffer.from(req.arguments.file.bytes,'base64')});break;
    default: throw Error('unknown compositor operation');
  }
  // The caller commits these exact files and links before returning a result.
  process.stdout.write(JSON.stringify({result,assets,links,flags}));
} catch(e) { process.stdout.write(JSON.stringify({error:e.message,flags}));process.exitCode=1; }
