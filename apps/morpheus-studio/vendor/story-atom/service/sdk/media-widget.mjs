// agent: Roxy. Owned saved-media display (image, video player & 2x2 storyboard gallery); no provider calls or generation controls.
import {bootstrapUI} from './ui-bootstrap.mjs';
export const MEDIA_URI='ui://morpheus-wire/saved-media-v2.html';
export const MEDIA_HTML=bootstrapUI(`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>html,body{margin:0;padding:0;overflow:hidden;font:12px/1.4 system-ui,sans-serif;color:light-dark(#172031,#eee);background:light-dark(#fff,#171a22);color-scheme:light dark}#wrap{padding:6px 8px;box-sizing:border-box}img,video{display:block;width:100%;height:auto;max-height:var(--media-max-h,none);object-fit:contain;border-radius:8px;background:light-dark(#f4f6fa,#0f1218)}p{margin:4px 0 0;line-height:1.3}a{color:light-dark(#245caa,#a6c6ff);text-decoration:none}a:hover{text-decoration:underline}#gallery{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}#gallery img,#gallery video{max-height:var(--gallery-max-h,none)}.card{margin:0;padding:5px;border-radius:8px;border:1px solid light-dark(#dfe5f0,#283040);min-width:0}#lightbox{position:fixed;inset:0;z-index:99;display:flex;align-items:center;justify-content:center;background:rgba(10,12,18,.92);padding:12px;box-sizing:border-box;cursor:zoom-out}#lightbox img{max-height:94vh;max-width:96vw;width:auto;height:auto;object-fit:contain}[hidden]{display:none!important}</style></head><body><div id="wrap"><p id="status" role="status" hidden></p><img id="preview" hidden alt="Saved project image"><video id="player" hidden controls playsinline preload="metadata"></video><p id="link-row" hidden><a id="download" target="_blank" rel="noreferrer">Open original image</a></p><div id="gallery" hidden></div><div id="lightbox" hidden><img id="lightbox-img" alt="Fullscreen preview"></div></div><script>
const wrap=document.getElementById('wrap'),picture=document.getElementById('preview'),player=document.getElementById('player'),status=document.getElementById('status'),linkRow=document.getElementById('link-row'),download=document.getElementById('download'),gallery=document.getElementById('gallery'),lightbox=document.getElementById('lightbox'),lightboxImg=document.getElementById('lightbox-img');
const syncHostBounds=()=>{const hostH=Number(window.openai?.maxHeight||window.__morpheusHostMaxHeight||(window.innerHeight>220?window.innerHeight:0));const rootStyle=document.documentElement?.style;if(rootStyle){rootStyle.setProperty('--media-max-h',hostH>0?Math.max(160,hostH-36)+'px':'none');rootStyle.setProperty('--gallery-max-h',hostH>0?Math.max(120,Math.floor((hostH-48)/2))+'px':'none');}};
const reportSize=()=>{syncHostBounds();const rect=wrap?.getBoundingClientRect?.();window.__morpheusNotifySize?.(wrap?.hidden?0:Math.ceil(rect?.height||document.body.scrollHeight||0),Math.ceil(rect?.width||0));};
if(typeof ResizeObserver==='function'&&wrap)new ResizeObserver(()=>reportSize()).observe(wrap);
window.addEventListener('resize',reportSize);
window.addEventListener('morpheus:host-context',reportSize);
if(lightbox)lightbox.onclick=()=>{lightbox.hidden=true;if(document.fullscreenElement)document.exitFullscreen?.().catch(()=>{});reportSize();};
function openFullscreenImage(src,url){
 if(lightbox&&lightboxImg&&src){
  lightboxImg.src=src;lightbox.hidden=false;
  window.openai?.requestDisplayMode?.({mode:'fullscreen'});
  document.documentElement?.requestFullscreen?.().catch(()=>{});
  reportSize();
  return true;
 }
 return typeof url==='string'&&url.startsWith('https://')?Boolean(window.__morpheusOpenLink?.(url)):false;
}
function bindLink(el,url,imgSrc){
 if(!el)return;
 if(el.tagName==='A'&&typeof url==='string'&&url.startsWith('https://')){
  el.href=url;el.target='_blank';el.rel='noreferrer';
  el.onclick=e=>{if(window.__morpheusOpenLink?.(url))e.preventDefault();};
  return;
 }
 el.style.cursor='zoom-in';
 el.onclick=e=>{if(openFullscreenImage(imgSrc||el.src,url))e.preventDefault();};
}
function metadata(value){if(typeof value==='string'){try{return metadata(JSON.parse(value));}catch{return;}}if(!value||typeof value!=='object')return;if(value['morpheus/media_delivery'])return value['morpheus/media_delivery'];for(const key of ['_meta','result','mcp_tool_result','call_tool_result']){const found=metadata(value[key]);if(found)return found;}}
function blocks(value){if(typeof value==='string'){try{return blocks(JSON.parse(value));}catch{return[];}}if(!value||typeof value!=='object')return[];if(Array.isArray(value.content))return value.content;for(const key of ['result','mcp_tool_result','call_tool_result']){const found=blocks(value[key]);if(found.length)return found;}return[];}
function dataUriOf(p){return p&&/^image\\/(png|jpeg|webp|gif)$/.test(p.mimeType)&&typeof p.data==='string'?'data:'+p.mimeType+';base64,'+p.data:null;}
function srcOf(item){if(!item||typeof item!=='object')return null;return dataUriOf(item.preview||item)||(typeof item.url==='string'&&item.url.startsWith('https://')?item.url:null);}
function hydrate(value=window.__morpheusToolResult||window.openai?.toolResponseMetadata){
 const media=metadata(value),content=blocks(value);
 const list=Array.isArray(media?.items)&&media.items.length?media.items:content.filter(b=>b&&b.type==='image').map((b,i)=>({label:'Image '+(i+1),preview:b}));
 if(list.length>1){
  wrap.hidden=false;gallery.innerHTML='';picture.hidden=true;player.hidden=true;linkRow.hidden=true;status.hidden=true;
  for(const item of list){
   const isVid=/^video\\//.test(item?.mime_type||'');
   const poster=dataUriOf(item?.preview);
   const src=srcOf(item);
   if(!src&&!(isVid&&typeof item?.url==='string'&&item.url.startsWith('https://')))continue;
   const fig=document.createElement('figure');fig.className='card';
   if(isVid&&typeof item.url==='string'&&item.url.startsWith('https://')){
    const vid=document.createElement('video');vid.controls=true;vid.playsInline=true;vid.preload='metadata';
    if(poster)vid.poster=poster;vid.src=item.url;vid.onloadedmetadata=reportSize;vid.onloadeddata=reportSize;
    vid.onerror=()=>{if(poster){const img=document.createElement('img');img.src=poster;img.alt=item.label||'Video poster';img.onload=reportSize;fig.replaceChild(img,vid);}reportSize();};
    fig.appendChild(vid);
   }else{
    const img=document.createElement('img');img.src=src;img.alt=item.label||'Saved project image';img.onload=reportSize;
    bindLink(img,item.url,src);
    fig.appendChild(img);
   }
   if(item.label||item.url){
    const cap=document.createElement('figcaption');cap.style.marginTop='4px';
    if(typeof item.url==='string'&&item.url.startsWith('https://')){const a=document.createElement('a');bindLink(a,item.url);a.textContent=item.label?'Open '+item.label:(isVid?'Open video (MP4)':'Open original image');cap.appendChild(a);}
    else cap.textContent=item.label;
    fig.appendChild(cap);
   }
   gallery.appendChild(fig);
  }
  if(gallery.children.length){gallery.hidden=false;reportSize();return;}
 }
 gallery.hidden=true;
 const single=media||(list.length===1?list[0]:null);
 if(!single){wrap.hidden=true;status.hidden=true;window.__morpheusNotifySize?.(0);return;}
 wrap.hidden=false;
 const isVideo=/^video\\//.test(single.mime_type||'')||Boolean(single.video_data);
 const posterSrc=dataUriOf(single.preview);
 if(typeof single.url==='string'&&single.url.startsWith('https://')){
  bindLink(download,single.url);
  download.textContent=single.label?'Open '+single.label:(isVideo?'Open original video (MP4)':'Open original image');
  linkRow.hidden=false;
 }else linkRow.hidden=true;
 if(isVideo){
  const videoSrc=typeof single.video_data==='string'&&single.video_data?'data:'+(single.mime_type||'video/mp4')+';base64,'+single.video_data:(typeof single.url==='string'&&single.url.startsWith('https://')?single.url:null);
  if(posterSrc)player.poster=posterSrc;
  if(videoSrc){
   picture.hidden=true;status.hidden=true;player.src=videoSrc;player.hidden=false;
   player.onloadedmetadata=reportSize;player.onloadeddata=reportSize;
   player.onerror=()=>{if(posterSrc){player.hidden=true;picture.src=posterSrc;picture.hidden=false;picture.onload=reportSize;}else{status.textContent='Video preview could not load. Open the original video below.';status.hidden=false;}reportSize();};
   reportSize();return;
  }
 }
 const imgSrc=posterSrc||(typeof single.url==='string'&&single.url.startsWith('https://')?single.url:null);
 if(!imgSrc){wrap.hidden=true;status.hidden=true;window.__morpheusNotifySize?.(0);return;}
 player.hidden=true;status.hidden=true;picture.src=imgSrc;picture.hidden=false;
 bindLink(picture,single.url,imgSrc);
 picture.onload=reportSize;
 picture.onerror=()=>{status.textContent='Preview could not load. Open the original media below.';status.hidden=false;reportSize();};
 reportSize();
}
window.addEventListener('openai:set_globals',()=>hydrate());window.addEventListener('morpheus:tool-result',event=>hydrate(event.detail));hydrate();
</script></body></html>`);
