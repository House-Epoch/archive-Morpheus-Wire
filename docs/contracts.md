# v0.2 return and persistence contracts

All private tools require an active opaque bearer capability bound to the exact configured canonical MCP resource, never a caller-supplied owner ID. Inputs reject unknown fields. UUIDs identify projects/assets. Identifiers, filenames, cid spelling, and nested JSON are preserved. Default page size is 30, maximum 100, offset maximum 1,000,000.

The only public tool is service_status. get_profile is authenticated and returns only {id:<stable Supabase owner UUID>}; its outputSchema and openai/profile metadata are published. It retains status=online, authenticated, capabilities and note in its JSON text and adds structuredContent. /health is process liveness; /readyz performs a database read and returns 503 when unavailable.

## Tool results

Successful tools return {content:[{type:"text",text:JSON.stringify(data)}],structuredContent:data,_meta?}. Signed capabilities exist only in _meta. Errors have isError:true with concise error text; expired/missing authorization produces HTTP 401 and WWW-Authenticate resource_metadata, or mcp/www_authenticate metadata where a tool callback handles authorization.

| Tool | Inputs beyond project_id | structuredContent |
|---|---|---|
| get_profile | no arguments | id: stable opaque owner UUID |
| list_projects | limit, offset | projects:[{id,name,revision,updated_at}],limit,offset |
| create_project | name,scope,mediaStyle,aspectRatio,creativeFreedom,idempotency_key | id,owner_user_id,revision,manifest,created_at,updated_at |
| open_project | — | canonical project row, same shape as create |
| list_documents | limit,offset | documents:[{path,revision,mime_type,bytes}],project_revision |
| read_document | path, optional revision, limit,offset | path,revision,project_revision,content,total_characters,mime_type |
| write_document | path,content,mime_type,expected_project_revision,expected_document_revision,idempotency_key | project_id,project_revision,path,document_revision |
| read_graph | limit,offset | bounded canonical graph document, same shape as document read |
| query_graph | kind=nodes/edges,prefix,from_cid,to_cid,limit,offset | nodes:[{cid,source_revision,data}] or edges:[{ordinal,source_revision,data}],project_revision |
| save_graph | graph,expected_project_revision,expected_document_revision,idempotency_key | same write receipt |
| list_media | session_id,limit,offset | media:[{asset_id,mime_type,size,status,metadata}],selection:asset_id or null,selection_revision (0 when absent),project_id,project_revision,session_id; _meta.previews maps asset IDs to 120-second URLs |
| reserve_media_upload | filename,mime_type,size,metadata,idempotency_key | asset_id,project_id,status=pending,mime_type,size; _meta.upload:{path,token,signedUrl} |
| finalize_media_upload | asset_id,idempotency_key | asset_id,status=ready |
| select_media | asset_id,session_id,expected_selection_revision (0=create),idempotency_key | asset_id,project_id,session_id,selection_revision |
| refresh_media_preview | asset_id | project_id,asset_id,mime_type,expires_in=120; _meta.previewUrl |
| list_workflow_instructions | prefix,limit,offset; no project ID | files:[{path,sha256,bytes}],adaptation |
| read_workflow_instruction | path,offset,length<=20000; no project ID | path,sha256,offset,total_characters,text,adaptation |

read_document offsets/lengths are characters: offset is a character offset; limit is a Ki-character budget capped at 65,536 characters. project.json is a small read-only manifest projection: {path,revision,content,mime_type}, not another mutable document. read_graph is bounded too; retrieve subsequent ranges to reconstruct large JSON. Query indexes do not load the corpus. Workflow text includes original CRLF characters; its sha256 describes original bytes, not a reserialized response.

Every mutation requires an 8–128 character idempotency key. Receipts bind authenticated user, action, and complete normalized semantic payload. Replays return the same domain result; mismatched payload/action rejects. Upload reservation replays can mint another signed capability for the same object; no object upsert is allowed. A signing failure leaves the pending reservation and receipt intact for retry. Signed reads are intentionally outside receipts.

## Data authority and revisions

public.mwcp_projects.manifest is the only manifest. Creation seeds source_files/onboarding_config.json from the exact reference template plus exact extracted creative-freedom contracts and the same chosen settings. Manifest/onboarding settings are immutable in this first slice; changing their contracts coherently is a subsequent operation, not a generic document edit. scope choices follow core/local_project.py; mediaStyle preserves caller spelling; creativeFreedom includes strict/balanced/creative/unbounded. No Story Atom run is marked complete.

Paths must be relative forward-slash logical paths <=240 characters. Supported roots: source_files/, story/, story_context.json, graph/project_graph.json. Hidden path segments, traversal, backslashes, drive/URL forms, percent escapes, NUL, and absolute paths reject in SQL and at the tool boundary. MIME is text/plain, text/markdown, application/json. Content <=1 MiB UTF-8 in SQL.

A write must match the project revision and document revision; document revision 0 creates. Project writes lock the owner receipt lane and project row. Document versions are append-only and protected by an immutable trigger, including against service-role UPDATE/DELETE. Failed writes roll back domain changes, graph indexes, history, and receipts together. Direct authenticated clients receive SELECT only and owner RLS; no direct mutation grant bypasses revisions.

Graph canonical data remains graph/project_graph.json. Envelope nodes/edges may be arrays or objects per pinned source persistence. Map node keys supply absent cid; conflicting key/cid rejects. Duplicate cid, invalid envelopes, and dangling from_cid/to_cid reject. Unknown envelope/node/edge data stays in canonical JSON, and derived data retains complete node/edge objects. Embedded per-node graph_cast edge fields remain intact; the derived edge query indexes the canonical top-level edge collection only. Limits: 10,000 nodes, 30,000 edges, 1 MiB document. Source revisions describe document revisions. Full graph save rebuilds indexes atomically; indexes never write canon.

Media paths are <owner>/<project>/<asset>/<safe filename>. Max 50 MiB; image JPEG/PNG/WebP, video MP4/WebM, audio MPEG/WAV/Ogg. Private bucket mwcp-media. A restrictive bucket-scoped Storage policy prevents inherited broad authenticated/anonymous policies from exposing it; other buckets keep their prior policy behavior. The finalize RPC reads actual storage.objects system metadata and requires matching size/MIME before ready. A same-project/user ready asset is mandatory for selection. Session identifiers are application session labels, not OAuth credentials; UI uses "default". Read capabilities last two minutes. Supabase's pinned signed-upload API fixes upload validity at two hours; bucket constraints still apply and upsert is false. No URL import or remote fetch feature exists.

## OAuth boundary

Issuer is PLUGIN_ORIGIN; resource is that exact origin + /mcp. DCR only; no CIMD advertisement. Exact allowed redirect defaults to https://chatgpt.com/connector_platform_oauth_redirect; OAUTH_REDIRECT_URIS_JSON may add exact HTTPS callbacks. No credentials/fragments/wildcards. Invalid client/redirect never redirects. State <=512 characters, S256 challenge, registered client, exact resource, and supported scopes validate before creating a request.

Requests <=10 minutes; single-use code <=5 minutes; access <=15 minutes; refresh <=30 days each issuance. Only SHA256 hashes of random 256-bit codes/tokens/nonces are stored. High-entropy hash lookups determine authority. Supabase auth.getUser validates the existing homepage bearer; confirmed email required. TERMS_VERSION adds a read-only beta_terms_acceptances check. Supabase tokens are neither persisted nor returned by plugin tools.

Explicit homepage click allows/denies consent. Response redirect derives only from a stored request and includes state and iss. Code exchange checks client, exact redirect/resource, expiration, consumed state and S256 verifier in the same transaction. Refresh rotates; replay commits family revocation before returning invalid_grant. Each request checks active connection and token expiration/revocation. Connection revocation preserves all projects/history/media. Owner identity is passed to the consent/connection RPC only by the separately authenticated HTTP bridge; tool gateway RPCs exclusively resolve owner from stored capability hashes.

Browser bridge endpoints require Origin in the explicit HOMEPAGE_ORIGIN/HOMEPAGE_ALLOWED_ORIGINS_JSON set; the authorization redirect uses only canonical HOMEPAGE_ORIGIN, restrictive CORS, no-store and no-referrer. OAuth and MCP have bounded per-address rate limits; authenticated MCP also has per-token limits. Maps are bounded and expire. No forwarded-IP trust: multi-instance/global limiter and ingress-specific client-IP configuration need deployment validation. Supabase fetches time out at 10 seconds, HTTP request timeout 30 seconds. Logs contain request ID, route pattern, outcome and duration, never queries, bodies, tokens or original errors.

## Luna review corrections

The authoritative audience is mwcp_connections.resource, copied from the validated authorization request. Codes reference that grant; no separate mutable code audience exists. Owner/gateway RPCs require p_resource with no default/wildcard and reject missing/mismatched resources. Refresh validates the supplied resource against the stored grant before consumption. Optional refresh scope must equal the granted scope set (order independent, no duplicates); otherwise invalid_scope. DCR strips unsupported metadata such as scope/client_uri/logo_uri without fetching it, while supported grant types, response types, callback allowlist and auth method remain strictly validated.

Top-level securitySchemes and compatibility _meta.securitySchemes come from the same tool definitions and Zod schemas used for registration. A documented low-level ListToolsRequestSchema handler emits the catalog because SDK 1.32.1 drops the top-level field during registerTool. No private registry is used. Every emitted bearer challenge includes error and error_description.

Granting consent alone requires configured current beta terms. Listing/revoking old connections and denying consent require confirmed identity but not new terms. The additive homepage route allows these operations before the existing terms gate; a grant-only terms link preserves the pending request hash.

Media selection revision is independent of project/document revision. select_media checks expected_selection_revision under the existing project lock, increments atomically and keeps user/action/full-payload receipts. Replaying an old successful key returns its original receipt without reverting current selection. _meta.view carries authorized minimal project context and tool intent for host-driven document/graph/media navigation. Signed reads/previews remain visual-only metadata. The extracted presentation reducer rejects stale request tickets after project switches, restores existing selection/previews without writes, and changes fullscreen state only for a host-granted mode.

Production service_role is not granted SELECT/UPDATE on auth.users; fixtures explicitly test both denials and allowed SELECT on storage.objects. Mutations use a mwcp-namespaced advisory mutex. Graph edge indexing uses a monotonic local ordinal, not per-edge count(*). Raw SQL exception content is returned only as a whitelisted public error category, never as arbitrary database detail.
