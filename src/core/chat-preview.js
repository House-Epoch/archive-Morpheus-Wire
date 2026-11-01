import sharp from 'sharp';

// Private, deterministic chat preview: one WebP derivative per immutable original.
// The original media, its hash and its download link are not touched.
export const CHAT_THUMBNAIL = Object.freeze({width:480,quality:72});
// How long a private media link returned to the owner stays valid: 7 days. One constant for every link the owner is handed
// (delivery, previews, generation results). Links handed to a provider (provider-io.js) and upload capabilities stay short.
export const MEDIA_LINK_TTL_SECONDS = 7 * 24 * 3600;
// A duration in words, computed: 604800 -> '7 days', 7200 -> '2 hours', 300 -> '5 minutes'.
export const linkWindow = seconds => {
  const [n, unit] = seconds % 86400 === 0 ? [seconds / 86400, 'day'] : seconds % 3600 === 0 ? [seconds / 3600, 'hour'] : [Math.max(1, Math.round(seconds / 60)), 'minute'];
  return n + ' ' + unit + (n === 1 ? '' : 's');
};
export const chatThumbnailPath = path => path + '.chat-preview.webp';

// The cached WebP derivative of one immutable original: created once, then reused (also after a restart). render(originalBytes)
// makes the WebP bytes (default: the chat thumbnail of an image); a video poster passes its own. Returns the derivative's path.
export const chatThumbnailWebp=input=>sharp(input,{limitInputPixels:80_000_000})
  .rotate().resize({width:CHAT_THUMBNAIL.width,withoutEnlargement:true}).webp({quality:CHAT_THUMBNAIL.quality}).toBuffer();
export function chatDerivative(storage, path, render=chatThumbnailWebp, readyCache=new Map()) {
  let preparing=readyCache.get(path);
  if(!preparing){
    preparing=(async()=>{
      const thumb=chatThumbnailPath(path);
      const already=await storage.download(thumb);
      if(already.error || !already.data) {
        const original=await storage.download(path);
        if(original.error || !original.data)throw original.error||Error('Media unavailable');
        const bytes=await render(Buffer.from(await original.data.arrayBuffer()));
        const uploaded=await storage.upload(thumb,bytes,{contentType:'image/webp',upsert:true});
        if(uploaded.error)throw uploaded.error;
      }
      return thumb;
    })().catch(e=>{readyCache.delete(path);throw e;});
    readyCache.set(path,preparing);
  }
  return preparing;
}

export async function signedChatPreview(storage, item, readyCache = new Map()) {
  const path=item.object_path;
  if(!path || item.status !== 'ready' || item.variant === 'tagged') return null;
  if(String(item.mime_type||'').startsWith('image/') && !/^image\/(?:png|jpeg|webp)$/.test(item.mime_type)) return null;
  if(!String(item.mime_type||'').startsWith('image/')) {
    const {data,error}=await storage.createSignedUrl(path,MEDIA_LINK_TTL_SECONDS);
    if(error)throw error;
    return data.signedUrl;
  }
  const thumb=await chatDerivative(storage,path,undefined,readyCache);
  const {data,error}=await storage.createSignedUrl(thumb,MEDIA_LINK_TTL_SECONDS);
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
