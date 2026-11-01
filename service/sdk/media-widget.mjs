// agent: Roxy. Owned saved-media display (image + video player); no provider calls or generation controls.
import {bootstrapUI} from './ui-bootstrap.mjs';
export const MEDIA_URI='ui://morpheus-wire/saved-media-v2.html';
export const MEDIA_HTML=bootstrapUI(`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>html,body{margin:0;padding:0;overflow:hidden;font:12px/1.4 system-ui,sans-serif;color:light-dark(#172031,#eee);background:light-dark(#fff,#171a22);color-scheme:light dark}#wrap{padding:6px 8px}img,video{display:block;width:100%;max-height:420px;object-fit:contain;border-radius:8px;background:light-dark(#f4f6fa,#0f1218)}p{margin:4px 0 0;line-height:1.3}a{color:light-dark(#245caa,#a6c6ff);text-decoration:none}a:hover{text-decoration:underline}#gallery{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px}.card{margin:0;padding:6px;border-radius:8px;border:1px solid light-dark(#dfe5f0,#283040)}[hidden]{display:none}</style></head><body><div id="wrap"><p id="status" role="status" hidden></p><img id="preview" hidden alt="Saved project image"><video id="player" hidden controls playsinline preload="metadata"></video><p id="link-row" hidden><a id="download" target="_blank" rel="noreferrer">Open original image</a></p><div id="gallery" hidden></div></div><script>
const wrap=document.getElementById('wrap'),picture=document.getElementById('preview'),player=document.getElementById('player'),status=document.getElementById('status'),linkRow=document.getElementById('link-row'),download=document.getElementById('download'),gallery=document.getElementById('gallery');
const reportSize=()=>window.__morpheusNotifySize?.(Math.ceil(wrap?.getBoundingClientRect?.().height||document.body.scrollHeight||0));
if(typeof ResizeObserver==='function'&&wrap)new ResizeObserver(()=>reportSize()).observe(wrap);
function metadata(value){if(typeof value==='string'){try{return metadata(JSON.parse(value));}catch{return;}}if(!value||typeof value!=='object')return;if(value['morpheus/media_delivery'])return value['morpheus/media_delivery'];for(const key of ['_meta','result','mcp_tool_result','call_tool_result']){const found=metadata(value[key]);if(found)return found;}}
function blocks(value){if(typeof value==='string'){try{return blocks(JSON.parse(value));}catch{return[];}}if(!value||typeof value!=='object')return[];if(Array.isArray(value.content))return value.content;for(const key of ['result','mcp_tool_result','call_tool_result']){const found=blocks(value[key]);if(found.length)return found;}return[];}
function dataUriOf(p){return p&&/^image\\/(png|jpeg|webp|gif)$/.test(p.mimeType)&&typeof p.data==='string'?'data:'+p.mimeType+';base64,'+p.data:null;}
function srcOf(item){if(!item||typeof item!=='object')return null;return dataUriOf(item.preview||item)||(typeof item.url==='string'&&item.url.startsWith('https://')?item.url:null);}
function hydrate(value=window.__morpheusToolResult||window.openai?.toolResponseMetadata){
 const media=metadata(value),content=blocks(value);
 const list=Array.isArray(media?.items)&&media.items.length?media.items:content.filter(b=>b&&b.type==='image').map((b,i)=>({label:'Image '+(i+1),preview:b}));
 if(list.length>1){
  gallery.innerHTML='';picture.hidden=true;player.hidden=true;linkRow.hidden=true;status.hidden=true;
  for(const item of list){const src=srcOf(item);if(!src)continue;const fig=document.createElement('figure');fig.className='card';const img=document.createElement('img');img.src=src;img.alt=item.label||'Saved project image';img.onload=reportSize;fig.appendChild(img);if(item.label||item.url){const cap=document.createElement('figcaption');cap.style.marginTop='4px';if(typeof item.url==='string'&&item.url.startsWith('https://')){const a=document.createElement('a');a.href=item.url;a.target='_blank';a.rel='noreferrer';a.textContent=item.label?'Open '+item.label:'Open original image';cap.appendChild(a);}else cap.textContent=item.label;fig.appendChild(cap);}gallery.appendChild(fig);}
  if(gallery.children.length){gallery.hidden=false;reportSize();return;}
 }
 gallery.hidden=true;
 const single=media||(list.length===1?list[0]:null);if(!single){status.hidden=true;return;}
 const isVideo=/^video\\//.test(single.mime_type||'')||Boolean(single.video_data);
 const posterSrc=dataUriOf(single.preview);
 if(typeof single.url==='string'&&single.url.startsWith('https://')){
  download.href=single.url;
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
 if(!imgSrc){status.textContent='Preview unavailable.';status.hidden=false;reportSize();return;}
 player.hidden=true;status.hidden=true;picture.src=imgSrc;picture.hidden=false;
 picture.onload=reportSize;
 picture.onerror=()=>{status.textContent='Preview could not load. Open the original media below.';status.hidden=false;reportSize();};
 reportSize();
}
window.addEventListener('openai:set_globals',()=>hydrate());window.addEventListener('morpheus:tool-result',event=>hydrate(event.detail));hydrate();
</script></body></html>`);
