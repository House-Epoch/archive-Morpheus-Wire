import {AppBridge,PostMessageTransport} from '@modelcontextprotocol/ext-apps/app-bridge';
const frame=document.querySelector('iframe');
const bridge=new AppBridge(null,{name:'Explicit local verification host',version:'1'},{serverTools:{},serverResources:{},updateModelContext:{}},
 {hostContext:{displayMode:'inline',availableDisplayModes:['inline','fullscreen'],theme:'dark'}});
bridge.oncalltool=async(params)=>{const response=await fetch('/fixture/rpc',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(params)});return response.json();};
bridge.onrequestdisplaymode=async({mode})=>{frame.style.height=mode==='fullscreen'?'95vh':'800px';return {mode};};
bridge.onsizechange=({height})=>{frame.style.height=Math.max(600,height)+'px';};
await bridge.connect(new PostMessageTransport(frame.contentWindow,frame.contentWindow));
frame.src='/widget/widget.html';
