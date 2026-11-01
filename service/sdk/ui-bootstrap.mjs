// agent: Roxy. MCP Apps initialization and result delivery; no account or provider actions.
export const UI_BOOTSTRAP=`<script>
(()=>{const initId='morpheus-ui-initialize';
 const send=(method,params)=>window.parent.postMessage({jsonrpc:'2.0',method,params},'*');
 window.addEventListener('message',event=>{
  if(event.source!==window.parent || event.data?.jsonrpc!=='2.0')return;
  const message=event.data;
  if(message.id===initId && !message.error)send('ui/notifications/initialized',{});
  if(message.method==='ui/notifications/tool-result'){
   window.__morpheusToolResult=message.params;
   window.dispatchEvent(new CustomEvent('morpheus:tool-result',{detail:message.params}));
  }
 });
 window.parent.postMessage({jsonrpc:'2.0',id:initId,method:'ui/initialize',params:{appInfo:{name:'Morpheus Wire',version:'1.0.0'},appCapabilities:{},protocolVersion:'2026-01-26'}},'*');
})();
</script>`;
export const bootstrapUI=html=>html.replace('<head>','<head>'+UI_BOOTSTRAP);
