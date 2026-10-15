import {origin} from './contracts.js';

export const providers=Object.freeze([
 {id:'higgsfield',name:'Higgsfield',category:'media',mcpUrl:'https://mcp.higgsfield.ai/mcp',auth:'oauth',documentation:'https://higgsfield.ai/creator-hub/help-center/integrations/what-is-higgsfield-mcp'},
 {id:'runway',name:'Runway',category:'media',mcpUrl:'https://mcp.runwayml.com/mcp',auth:'oauth',documentation:'https://help.runwayml.com/hc/en-us/articles/51931843164691-Connecting-to-Runway-MCP'}
]);
const targets={chatgpt:new Set(['chatgpt.com']),claude:new Set(['claude.ai','claude.com']),gemini:new Set(['geminicli.com'])};
function installLink(value,id){
 if(!value)return null;
 const url=new URL(value);
 if(url.protocol!=='https:'||!targets[id].has(url.hostname)||url.username||url.password||url.hash||url.port)throw Error('Invalid '+id+' install URL');
 return url.href;
}
export function connectorCatalog(env,issuer){
 issuer=origin(issuer);
 const mcpUrl=issuer+'/mcp';
 const hosts=[
  {id:'chatgpt',name:'ChatGPT',category:'reasoning',setupUrl:'https://chatgpt.com/',installUrl:installLink(env.CHATGPT_INSTALL_URL,'chatgpt'),instructions:['Open Plugins in ChatGPT, select +, then Add custom MCP server.','Paste the MCP URL below, choose OAuth and create the plugin.','Sign in to Morpheus Wire and approve the requested access.']},
  {id:'claude',name:'Claude',category:'reasoning',setupUrl:'https://claude.ai/customize/connectors?modal=add-custom-connector',installUrl:installLink(env.CLAUDE_INSTALL_URL,'claude'),instructions:['Open the custom connector form in Claude.','Name it Morpheus Wire and paste the MCP URL below.','Choose OAuth with automatic client registration, then sign in and approve access.']},
  {id:'gemini',name:'Gemini / other MCP clients',category:'reasoning',setupUrl:'https://geminicli.com/docs/tools/mcp-server/',installUrl:null,instructions:['Consult your client documentation for remote Streamable HTTP MCP support.','This release requires a registered HTTPS callback. Native localhost CLI callbacks are not supported.','Consumer Gemini web installation and a universal one-click configuration flow are not verified.']}
 ].map(host=>({...host,mode:host.installUrl?'install':'manual'}));
 return {mcpUrl,hosts,providers:providers.map(p=>({...p,configured:false})),categories:['reasoning','media','drive'],
  genericInstructions:['Copy this MCP URL.','In your AI client, add a custom remote MCP server and paste the URL.','Select OAuth, sign in to Morpheus Wire and approve the connection.'],
  config:{mcpServers:{morpheus:{url:mcpUrl,type:'http'}}}};
}
export const CLOUD_CALLBACKS=['https://chatgpt.com/connector_platform_oauth_redirect','https://claude.ai/api/mcp/auth_callback','https://claude.com/api/mcp/auth_callback'];
