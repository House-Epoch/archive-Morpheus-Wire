import { z } from 'zod';

export const MCP_PROTOCOL_VERSION='2025-11-25';
export const MCP_SCOPES=['account:read','projects:read','bible:read','sources:read','sources:write','productions:write','wallet:read','ops:observe'] as const;
export const McpScopeSchema=z.enum(MCP_SCOPES);
export type McpScope=z.infer<typeof McpScopeSchema>;
export function safeRedirectUri(value:string):boolean {
  try {const url=new URL(value);return !url.username&&!url.password&&!url.hash&&(url.protocol==='https:'||(url.protocol==='http:'&&['127.0.0.1','[::1]','localhost'].includes(url.hostname)));}catch{return false;}
}
export const OAuthClientRegistrationSchema=z.object({
  client_name:z.string().trim().min(1).max(120),
  redirect_uris:z.array(z.string().max(2048).refine(safeRedirectUri,'HTTPS or loopback redirect required')).min(1).max(5),
  grant_types:z.array(z.literal('authorization_code')).default(['authorization_code']),
  response_types:z.array(z.literal('code')).default(['code']),
  token_endpoint_auth_method:z.literal('none').default('none'),
}).strip();
export const McpAuthorizationDecisionSchema=z.object({
  request_id:z.string().uuid(),decision:z.enum(['approve','deny']),
  scopes:z.array(McpScopeSchema).max(MCP_SCOPES.length),
  project_ids:z.array(z.string().uuid()).max(100),
}).strict().superRefine((value,ctx)=>{
  if(new Set(value.scopes).size!==value.scopes.length||new Set(value.project_ids).size!==value.project_ids.length)ctx.addIssue({code:z.ZodIssueCode.custom,message:'Duplicate scope or project'});
  if(value.decision==='approve'&&!value.scopes.length)ctx.addIssue({code:z.ZodIssueCode.custom,message:'Choose at least one permission'});
  if(value.decision==='approve'&&value.scopes.some(s=>['projects:read','bible:read','sources:read','sources:write','productions:write'].includes(s))&&!value.project_ids.length)ctx.addIssue({code:z.ZodIssueCode.custom,message:'Choose at least one story for project permissions'});
});
export function parseMcpScopes(value:string):McpScope[] {
  const scopes=value.trim().split(/\s+/).filter(Boolean);
  return z.array(McpScopeSchema).min(1).max(MCP_SCOPES.length).parse([...new Set(scopes)]);
}
export const McpSourceWriteSchema=z.object({
  project_id:z.string().uuid(),expected_project_revision_id:z.string().uuid(),idempotency_key:z.string().min(8).max(200),
  title:z.string().trim().min(1).max(200),authored_text:z.string().min(1).max(2_000_000),
}).strict();
export const McpProductionWriteSchema=z.object({
  project_id:z.string().uuid(),expected_project_revision_id:z.string().uuid(),idempotency_key:z.string().min(8).max(200),
  name:z.string().trim().min(1).max(120),output_mode:z.enum(['video','comic']),
}).strict();
