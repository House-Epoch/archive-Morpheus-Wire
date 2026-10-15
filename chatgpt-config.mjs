const DEFAULT='https://chatgpt-plugin-cloud-service-production.up.railway.app';
export function chatgptConfig(env){
 const u=new URL(env.CHATGPT_PLUGIN_ORIGIN||DEFAULT);
 if(u.protocol!=='https:'||u.username||u.password||u.pathname!=='/'||u.search||u.hash)throw Error('Invalid CHATGPT_PLUGIN_ORIGIN');
 let installUrl=null;
 if(env.CHATGPT_INSTALL_URL){
  const install=new URL(env.CHATGPT_INSTALL_URL);
  if(install.protocol!=='https:'||install.hostname!=='chatgpt.com'||install.port||install.username||install.password||install.hash)throw Error('Invalid CHATGPT_INSTALL_URL');
  installUrl=install.href;
 }
 return {pluginOrigin:u.origin,mcpUrl:u.origin+'/mcp',installUrl};
}
