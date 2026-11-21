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

// The stored file an item's preview shows: the WebP derivative of a png/jpeg/webp image, the original of a non-image,
// nothing for other images, tagged copies or items that are not ready.
export function previewSource(item) {
  const path=item.object_path, mime=String(item.mime_type||'');
  if(!path || item.status !== 'ready' || item.variant === 'tagged') return null;
  if(!mime.startsWith('image/')) return {path, derivative:false};
  return /^image\/(?:png|jpeg|webp)$/.test(mime) ? {path:chatThumbnailPath(path), derivative:true} : null;
}

export async function signedChatPreview(storage, item, readyCache = new Map()) {
  const source=previewSource(item);
  if(!source) return null;
  if(source.derivative) await chatDerivative(storage,item.object_path,undefined,readyCache);
  const {data,error}=await storage.createSignedUrl(source.path,MEDIA_LINK_TTL_SECONDS);
  if(error)throw error;
  return data.signedUrl;
}

// Keep the graph snapshot bounded when projects contain many media assets.
export async function chatPreviewRows(storage,ready,cache,concurrency=4,log=()=>{}){
  const result=new Array(ready.length);let next=0;
  await Promise.all(Array.from({length:Math.min(concurrency,ready.length)},async()=>{
    while(next<ready.length){
      const idx=next++;
      try{const signedUrl=await signedChatPreview(storage,ready[idx],cache);result[idx]={path:ready[idx].object_path,signedUrl};}
      catch(error){log({event:'chat_preview_failed',media_id:ready[idx].media_id,error});result[idx]={path:ready[idx].object_path,signedUrl:null};}
    }
  }));
  return result;
}

// At most this many missing derivatives are made inside one graph read; the rest are made in the background and reported as
// pending, so a fresh batch of pictures never stalls the read (a first open once took 5.5 s making every derivative inline).
export const PORTAL_INLINE_PREVIEWS = 4;

// The previews of a project's ready media for one graph read: every existing preview is signed in one storage call; at most
// `inline` missing derivatives are made now; the rest go to warm(items) and their media_ids come back in `pending`.
// skip(path) is true for an original whose derivative just failed: it gets no preview and is not reported pending.
export async function portalPreviews(storage, ready, cache, {inline=PORTAL_INLINE_PREVIEWS, warm=()=>{}, skip=()=>false, log=()=>{}}={}) {
  const previews={}, pending=[];
  const wanted=ready.map(item=>({item,source:previewSource(item)})).filter(w=>w.source);
  if(!wanted.length) return {previews,pending};
  // Supabase answers a missing object with a per-row error and a null signedUrl.
  const sign=async list=>{
    const {data,error}=await storage.createSignedUrls(list.map(w=>w.source.path),MEDIA_LINK_TTL_SECONDS);
    if(error)throw error;
    const byPath=new Map(data.map(row=>[row.path,row]));
    return list.map(w=>{const row=byPath.get(w.source.path);return row && !row.error && row.signedUrl ? row.signedUrl : null;});
  };
  let urls;
  try{urls=await sign(wanted);}
  catch(error){
    log({event:'portal_previews_sign_failed',count:wanted.length,error});
    return {previews,pending:wanted.map(w=>w.item.media_id)};
  }
  const missing=[], lost=[];
  wanted.forEach((w,i)=>{
    if(urls[i]) previews[w.item.media_id]=urls[i];
    else if(!w.source.derivative) lost.push(w.item.media_id);
    else if(!skip(w.item.object_path)) missing.push(w);
  });
  if(lost.length) log({event:'portal_original_missing',media_ids:lost});
  const now=missing.slice(0,inline), later=missing.slice(inline);
  const made=(await Promise.all(now.map(w=>chatDerivative(storage,w.item.object_path,undefined,cache).then(()=>w,error=>{
    log({event:'chat_preview_failed',media_id:w.item.media_id,error});return null;})))).filter(Boolean);
  if(made.length){
    try{(await sign(made)).forEach((url,i)=>{if(url)previews[made[i].item.media_id]=url;else pending.push(made[i].item.media_id);});}
    catch(error){log({event:'portal_previews_sign_failed',count:made.length,error});pending.push(...made.map(w=>w.item.media_id));}
  }
  if(later.length){pending.push(...later.map(w=>w.item.media_id));warm(later.map(w=>w.item));}
  return {previews,pending};
}

// Makes missing derivatives off the request path, `concurrency` at a time; the shared cache coalesces a path already being made.
// A failure is logged and remembered for retryMs, so a broken original is not reported as pending on every read.
export function previewWarmer(storage, cache, {concurrency=2, retryMs=10*60_000, log=()=>{}, now=Date.now}={}) {
  const queue=[], queued=new Set(), failed=new Map(), waiters=[];
  let active=0;
  const pump=()=>{
    while(active<concurrency && queue.length){
      const item=queue.shift();
      active++;
      Promise.resolve().then(()=>chatDerivative(storage(),item.object_path,undefined,cache))
        .then(()=>{failed.delete(item.object_path);},error=>{failed.set(item.object_path,now());log({event:'chat_preview_failed',media_id:item.media_id,error});})
        .finally(()=>{active--;queued.delete(item.object_path);pump();if(!active && !queue.length)waiters.splice(0).forEach(done=>done());});
    }
  };
  return {
    schedule(items){
      for(const item of items){
        if(!previewSource(item)?.derivative || queued.has(item.object_path)) continue;
        queued.add(item.object_path);queue.push(item);
      }
      pump();
    },
    failedRecently(path){
      const at=failed.get(path);
      if(at===undefined) return false;
      if(now()-at<retryMs) return true;
      failed.delete(path);return false;
    },
    idle:()=>active||queue.length ? new Promise(done=>waiters.push(done)) : Promise.resolve(),
  };
}
