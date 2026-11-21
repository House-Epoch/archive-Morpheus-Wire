import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import {chatPreviewRows,chatThumbnailPath,signedChatPreview} from '../src/core/chat-preview.js';

test('chat previews are actual WebP bytes, aspect-aware, signed privately and never replace originals',async()=>{
 const original=await sharp({create:{width:1200,height:600,channels:3,background:'#3ab7e0'}}).png().toBuffer();
 const items=new Map([['private/cast.png',original]]);
 const uploads=[];
 const storage={
   download:async path=>items.has(path)?{data:new Blob([items.get(path)]),error:null}:{data:null,error:Error('not found')},
   upload:async(path,buf,options)=>{uploads.push({path,options});items.set(path,Buffer.from(buf));return {error:null};},
   createSignedUrl:async path=>({data:{signedUrl:'https://private.invalid/'+path},error:null})
 };
 const item={object_path:'private/cast.png',status:'ready',variant:'clean',mime_type:'image/png'};
 const cache=new Map();
 const url=await signedChatPreview(storage,item,cache);
 assert.match(url,/cast\.png\.chat-preview\.webp$/);
 assert.equal(uploads.length,1);
 assert.equal(uploads[0].options.contentType,'image/webp');
 const thumb=items.get(chatThumbnailPath(item.object_path));
 assert.equal(thumb.toString('ascii',0,4),'RIFF');
 assert.equal(thumb.toString('ascii',8,12),'WEBP');
 assert.deepEqual(await sharp(thumb).metadata().then(({width,height,format})=>({width,height,format})),{width:480,height:240,format:'webp'});
 assert.equal(items.get(item.object_path).equals(original),true);
 await signedChatPreview(storage,item,cache);assert.equal(uploads.length,1,'refreshing signed URLs never regenerates');
 const asset2={object_path:'private/clip.mp4',status:'ready',variant:'clean',mime_type:'video/mp4'};
 const tagged={...item,variant:'tagged'};
 assert.equal(await signedChatPreview(storage,tagged,cache),null);
 assert.match(await signedChatPreview(storage,asset2,cache),/clip\.mp4$/);
 const rows=await chatPreviewRows(storage,[item,{...item}],cache);
 assert.equal(rows.length,2);assert.equal(uploads.length,1,'concurrent duplicate previews coalesce');
});

test('broken inputs never sign the full-resolution original as an image preview',async()=>{
 const storage={download:async()=>({data:null,error:Error('missing')}),createSignedUrl:async()=>{throw Error('must not sign');}};
 const row={object_path:'private/missing.png',status:'ready',variant:'clean',mime_type:'image/png'};
 const [r]=await chatPreviewRows(storage,[row],new Map());
 assert.equal(r.signedUrl,null);
});
