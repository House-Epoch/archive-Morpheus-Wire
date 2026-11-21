// agent: Roxy. MCP Apps initialization, size reporting, link opening and result delivery; no account or provider actions.
export const UI_BOOTSTRAP=`<script>
(()=>{const initId='morpheus-ui-initialize';let ready=false,pendingSize=null,seq=0;
 const send=(method,params)=>window.parent.postMessage({jsonrpc:'2.0',method,params},'*');
 window.__morpheusNotifySize=(height,width)=>{
  const doc=typeof document!=='undefined'?document:null;
  const raw=height!==undefined?Number(height):(doc?.getElementById?.('wrap')?.getBoundingClientRect?.().height||doc?.body?.scrollHeight||NaN);
  if(!Number.isFinite(raw)||raw<0)return;
  const h=Math.ceil(raw),w=Math.ceil(Number(width)||0);
  const params={height:h,...(w>0?{width:w}:{})};
  if(ready)send('ui/notifications/size-changed',params);else pendingSize=params;
  window.openai?.notifyIntrinsicHeight?.(h);
 };
 window.__morpheusOpenLink=url=>{
  if(typeof url!=='string'||!url.startsWith('https://'))return false;
  let handled=false;
  if(window.parent&&window.parent!==window){window.parent.postMessage({jsonrpc:'2.0',id:'morpheus-open-link-'+(++seq),method:'ui/open-link',params:{url}},'*');handled=true;}
  if(typeof window.openai?.openExternal==='function'){window.openai.openExternal({href:url});handled=true;}
  return handled;
 };
 window.addEventListener('message',event=>{
  if(event.source!==window.parent || event.data?.jsonrpc!=='2.0')return;
  const message=event.data;
  if(message.id===initId && !message.error){
   ready=true;
   const maxH=Number(message.result?.hostContext?.containerDimensions?.maxHeight||0);
   if(maxH>0){window.__morpheusHostMaxHeight=maxH;window.dispatchEvent?.(new CustomEvent('morpheus:host-context',{detail:{maxHeight:maxH}}));}
   send('ui/notifications/initialized',{});
   if(pendingSize){send('ui/notifications/size-changed',pendingSize);pendingSize=null;}
  }
  if(message.method==='ui/notifications/tool-result'){
   window.__morpheusToolResult=message.params;
   window.dispatchEvent(new CustomEvent('morpheus:tool-result',{detail:message.params}));
  }
 });
 window.parent.postMessage({jsonrpc:'2.0',id:initId,method:'ui/initialize',params:{appInfo:{name:'Morpheus Wire',version:'1.0.0'},appCapabilities:{},protocolVersion:'2026-01-26'}},'*');
})();
</script>`;
export const bootstrapUI=html=>html.replace('<head>','<head>'+UI_BOOTSTRAP);
