// agent: Roxy. Owned saved-media display; no provider calls or generation controls.
import {bootstrapUI} from './ui-bootstrap.mjs';
export const MEDIA_URI='ui://morpheus-wire/saved-media-v2.html';
export const MEDIA_HTML=bootstrapUI(`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{margin:0;padding:16px;font:14px system-ui;color:light-dark(#172031,#eee);background:light-dark(#fff,#171a22);color-scheme:light dark}img{display:block;width:100%;max-height:560px;object-fit:contain;border-radius:8px}p{line-height:1.5}a{color:light-dark(#245caa,#a6c6ff)}[hidden]{display:none}</style></head><body><p id="status" role="status">Loading saved media…</p><img id="preview" hidden alt="Saved project image"><p><a id="download" hidden target="_blank" rel="noreferrer">Open original image</a></p><script>
const picture=document.getElementById('preview'),status=document.getElementById('status'),download=document.getElementById('download');
function metadata(value){if(typeof value==='string'){try{return metadata(JSON.parse(value));}catch{return;}}if(!value||typeof value!=='object')return;if(value['morpheus/media_delivery'])return value['morpheus/media_delivery'];for(const key of ['_meta','result','mcp_tool_result','call_tool_result']){const found=metadata(value[key]);if(found)return found;}}
function hydrate(value=window.__morpheusToolResult||window.openai?.toolResponseMetadata){const media=metadata(value);if(!media)return;
 if(media.preview && /^image\\/(png|jpeg|webp|gif)$/.test(media.preview.mimeType) && typeof media.preview.data==='string')picture.src='data:'+media.preview.mimeType+';base64,'+media.preview.data;
 else if(typeof media.url==='string' && media.url.startsWith('https://'))picture.src=media.url;else{status.textContent='Preview unavailable.';return;}
 picture.hidden=false;picture.onload=()=>{status.textContent='Saved image';window.openai?.notifyIntrinsicHeight?.(document.body.scrollHeight);};picture.onerror=()=>{status.textContent='Preview could not load. Open the original image below.';};
 if(typeof media.url==='string' && media.url.startsWith('https://')){download.href=media.url;download.hidden=false;}
}
window.addEventListener('openai:set_globals',()=>hydrate());window.addEventListener('morpheus:tool-result',event=>hydrate(event.detail));hydrate();
</script></body></html>`);
