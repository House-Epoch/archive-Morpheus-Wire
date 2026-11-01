// agent: Roxy. MCP Apps initialization, size reporting and result delivery; no account or provider actions.
export const UI_BOOTSTRAP=`<script>
(()=>{const initId='morpheus-ui-initialize';let ready=false,pendingSize=null;
 const send=(method,params)=>window.parent.postMessage({jsonrpc:'2.0',method,params},'*');
 window.__morpheusNotifySize=(height,width)=>{
  const doc=typeof document!=='undefined'?document:null;
  const h=Math.ceil(Number(height)||doc?.getElementById?.('wrap')?.getBoundingClientRect?.().height||doc?.body?.scrollHeight||0);
  if(h<=0)return;
  const w=Math.ceil(Number(width)||0);
  const params={height:h,...(w>0?{width:w}:{})};
  if(ready)send('ui/notifications/size-changed',params);else pendingSize=params;
  window.openai?.notifyIntrinsicHeight?.(h);
 };
 window.addEventListener('message',event=>{
  if(event.source!==window.parent || event.data?.jsonrpc!=='2.0')return;
  const message=event.data;
  if(message.id===initId && !message.error){ready=true;send('ui/notifications/initialized',{});if(pendingSize){send('ui/notifications/size-changed',pendingSize);pendingSize=null;}}
  if(message.method==='ui/notifications/tool-result'){
   window.__morpheusToolResult=message.params;
   window.dispatchEvent(new CustomEvent('morpheus:tool-result',{detail:message.params}));
  }
 });
 window.parent.postMessage({jsonrpc:'2.0',id:initId,method:'ui/initialize',params:{appInfo:{name:'Morpheus Wire',version:'1.0.0'},appCapabilities:{},protocolVersion:'2026-01-26'}},'*');
})();
</script>`;
export const bootstrapUI=html=>html.replace('<head>','<head>'+UI_BOOTSTRAP);
