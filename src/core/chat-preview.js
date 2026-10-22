import sharp from 'sharp';

// Private, deterministic chat preview: one WebP derivative per immutable original.
// The original media, its hash and its download link are not touched.
export const CHAT_THUMBNAIL = Object.freeze({width:480,quality:72});
export const chatThumbnailPath = path => path + '.chat-preview.webp';

export async function signedChatPreview(storage, item, readyCache = new Map()) {
  const path=item.object_path;
  if(!path || item.status !== 'ready' || item.variant === 'tagged') return null;
  if(String(item.mime_type||'').startsWith('image/') && !/^image\/(?:png|jpeg|webp)$/.test(item.mime_type)) return null;
  if(!String(item.mime_type||'').startsWith('image/')) {
    const {data,error}=await storage.createSignedUrl(path,300);
    if(error)throw error;
    return data.signedUrl;
  }
  let preparing=readyCache.get(path);
  if(!preparing){
    preparing=(async()=>{
      const thumb=chatThumbnailPath(path);
      // A process restart reuses the private derivative without a second conversion.
      const already=await storage.download(thumb);
      if(already.error || !already.data) {
        const original=await storage.download(path);
        if(original.error || !original.data)throw original.error||Error('Media unavailable');
        const input=Buffer.from(await original.data.arrayBuffer());
        const bytes=await sharp(input,{limitInputPixels:80_000_000})
          .rotate().resize({width:CHAT_THUMBNAIL.width,withoutEnlargement:true})
          .webp({quality:CHAT_THUMBNAIL.quality}).toBuffer();
        const uploaded=await storage.upload(thumb,bytes,{contentType:'image/webp',upsert:true});
        if(uploaded.error)throw uploaded.error;
      }
      return thumb;
    })().catch(e=>{readyCache.delete(path);throw e;});
    readyCache.set(path,preparing);
  }
  const thumb=await preparing;
  const {data,error}=await storage.createSignedUrl(thumb,300);
  if(error)throw error;
  return data.signedUrl;
}

// Keep the graph snapshot bounded when projects contain many media assets.
export async function chatPreviewRows(storage,ready,cache,concurrency=4){
  const result=new Array(ready.length);let next=0;
  await Promise.all(Array.from({length:Math.min(concurrency,ready.length)},async()=>{
    while(next<ready.length){
      const idx=next++;
      try{const signedUrl=await signedChatPreview(storage,ready[idx],cache);result[idx]={path:ready[idx].object_path,signedUrl};}
      catch{result[idx]={path:ready[idx].object_path,signedUrl:null};}
    }
  }));
  return result;
}
