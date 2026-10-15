import {z} from 'zod';
import {CLOUD_CALLBACKS} from './cloud-catalog.js';
import {scopes,origin,callback} from './contracts.js';
import {hash,nonce,challenge} from './repository.js';
const bounded=z.string().min(1).max(256);
const tokenBody=z.object({grant_type:z.enum(['authorization_code','refresh_token']),client_id:bounded,resource:z.string().url(),
 code:z.string().max(128).optional(),redirect_uri:z.string().url().optional(),code_verifier:z.string().regex(/^[A-Za-z0-9._~-]{43,128}$/).optional(),
 scope:z.string().max(100).optional(),refresh_token:z.string().max(128).optional()}).strict();
export function oauthRoutes(app,repo,env,{issuer,resource}){
 const home=env.HOMEPAGE_ORIGIN?origin(env.HOMEPAGE_ORIGIN):null;
 const additional=JSON.parse(env.HOMEPAGE_ALLOWED_ORIGINS_JSON||'[]');
 if(!Array.isArray(additional)||additional.some(x=>typeof x!=='string'))throw Error('Invalid homepage origin allowlist');
 const browserOrigins=new Set([...(home?[home]:[]),...additional.map(origin)]);
 const allowed=[...CLOUD_CALLBACKS,...JSON.parse(env.OAUTH_REDIRECT_URIS_JSON||'[]')].map(callback);
 const authServer={issuer,authorization_response_iss_parameter_supported:true,authorization_endpoint:issuer+'/oauth/authorize',
  token_endpoint:issuer+'/oauth/token',registration_endpoint:issuer+'/oauth/register',revocation_endpoint:issuer+'/oauth/revoke',
  response_types_supported:['code'],grant_types_supported:['authorization_code','refresh_token'],token_endpoint_auth_methods_supported:['none'],
  code_challenge_methods_supported:['S256'],scopes_supported:scopes};
 const protectedResource={resource,authorization_servers:[issuer],scopes_supported:scopes,bearer_methods_supported:['header']};
 for(const route of ['/.well-known/oauth-protected-resource','/.well-known/oauth-protected-resource/mcp'])app.get(route,(_q,s)=>s.json(protectedResource));
 app.get('/.well-known/oauth-authorization-server',(_q,s)=>s.json(authServer));
 const browser=(req,res,next)=>{
  if(!browserOrigins.has(req.get('origin')))return res.status(403).json({error:'invalid_origin'});
  res.set({'Access-Control-Allow-Origin':req.get('origin'),'Vary':'Origin','Access-Control-Allow-Headers':'Authorization, Content-Type','Access-Control-Allow-Methods':'GET, POST, OPTIONS'});
  if(req.method==='OPTIONS')return res.sendStatus(204);next();
 };
 app.use(['/oauth/requests','/oauth/consent','/oauth/connections'],browser);
 const bearer=req=>{const m=/^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(req.get('authorization')||'');if(!m)throw Object.assign(Error('unauthorized'),{status:401});return m[1];};
 const identity=(req,grant=false)=>repo.identity(bearer(req),grant?env.TERMS_VERSION:undefined);
 app.post('/oauth/register',async(req,res)=>{
  const p=z.object({client_name:z.string().min(1).max(120).default('ChatGPT'),redirect_uris:z.array(z.string()).min(1).max(5),
   token_endpoint_auth_method:z.literal('none').default('none'),grant_types:z.array(z.enum(['authorization_code','refresh_token'])).min(1).refine(values=>values.includes('authorization_code')).optional(),
   response_types:z.array(z.literal('code')).min(1).optional()}).strip().parse(req.body);
  const redirects=p.redirect_uris.map(callback);if(redirects.some(x=>!allowed.includes(x)))return res.status(400).json({error:'invalid_redirect_uri'});
  const id=nonce();await repo.oauth('register',{id,name:p.client_name,redirect_uris:redirects});
  res.status(201).json({client_id:id,client_name:p.client_name,redirect_uris:redirects,token_endpoint_auth_method:'none',grant_types:['authorization_code','refresh_token'],response_types:['code']});
 });
 app.get('/oauth/authorize',async(req,res)=>{
  if(!home)return res.status(503).json({error:'homepage_not_configured'});
  const p=z.object({client_id:bounded,redirect_uri:z.string(),resource:z.literal(resource),response_type:z.literal('code'),
   state:z.string().min(1).max(512),code_challenge:z.string().regex(/^[A-Za-z0-9_-]{43}$/),code_challenge_method:z.literal('S256'),
   scope:z.string().max(100)}).strict().parse(req.query);
  const redirect=callback(p.redirect_uri);if(!allowed.includes(redirect))return res.status(400).json({error:'invalid_redirect_uri'});
  const requested=p.scope.split(' ');if(!requested.length||requested.some(s=>!scopes.includes(s))||new Set(requested).size!==requested.length)return res.status(400).json({error:'invalid_scope'});
  const request=nonce();await repo.oauth('authorize',{hash:hash(request),client_id:p.client_id,redirect_uri:redirect,resource,state:p.state,challenge:p.code_challenge,scopes:requested});
  res.redirect(302,home+'/#/connectors?request='+request);
 });
 app.get('/oauth/requests/:request',async(req,res)=>{
  const request=z.string().regex(/^[A-Za-z0-9_-]{43}$/).parse(req.params.request);
  res.json(await repo.oauth('request',{hash:hash(request)}));
 });
 app.post('/oauth/consent',async(req,res)=>{
  const p=z.object({request:z.string().regex(/^[A-Za-z0-9_-]{43}$/),decision:z.enum(['allow','deny'])}).strict().parse(req.body);
  const owner=await identity(req,p.decision==='allow'),code=nonce();
  const result=await repo.oauth('consent',{hash:hash(p.request),owner,decision:p.decision,code_hash:hash(code)});
  const redirect=new URL(result.redirect_uri);redirect.searchParams.set(p.decision==='allow'?'code':'error',p.decision==='allow'?code:'access_denied');
  redirect.searchParams.set('state',result.state);redirect.searchParams.set('iss',issuer);res.json({redirect:redirect.href});
 });
 app.post('/oauth/token',async(req,res)=>{
  const p=tokenBody.parse(req.body);if(p.resource!==resource)return res.status(400).json({error:'invalid_target'});
  const access=nonce(),refresh=nonce();
  if(p.grant_type==='authorization_code'&&(!p.code||!p.redirect_uri||!p.code_verifier))return res.status(400).json({error:'invalid_request'});
  if(p.grant_type==='refresh_token'&&!p.refresh_token)return res.status(400).json({error:'invalid_request'});
  const result=await repo.oauth(p.grant_type==='authorization_code'?'code':'refresh',{hash:hash(p.code||p.refresh_token),client_id:p.client_id,
   redirect_uri:p.redirect_uri,resource,...(p.scope===undefined?{}:{scope:p.scope}),challenge:p.code_verifier?challenge(p.code_verifier):undefined,access_hash:hash(access),refresh_hash:hash(refresh)});
  if(result.error)return res.status(400).json({error:result.error});
  res.json({access_token:access,refresh_token:refresh,token_type:'Bearer',expires_in:900,scope:result.scope});
 });
 app.post('/oauth/revoke',async(req,res)=>{
  const p=z.object({token:z.string().min(1).max(128),client_id:bounded,token_type_hint:z.enum(['access_token','refresh_token']).optional()}).strict().parse(req.body);
  await repo.oauth('revoke',{hash:hash(p.token),client_id:p.client_id});res.sendStatus(200);
 });
 app.get('/oauth/connections',async(req,res)=>res.json(await repo.oauth('connections',{owner:await identity(req)})));
 app.post('/oauth/connections/revoke',async(req,res)=>{
  const p=z.object({id:z.uuid()}).strict().parse(req.body);res.json(await repo.oauth('disconnect',{owner:await identity(req),id:p.id}));
 });
 return {issuer,resource};
}
