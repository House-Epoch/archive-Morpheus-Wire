# Morpheus Wire: authenticated recall boundary

This additive read-only service uses the official Python MCP SDK 2.3.0 and
stateless Streamable HTTP. Its entrypoint is `python -m morpheus_chatgpt`.
It is not the legacy `mcp/` implementation. The single domain service is
`core.project_recall.ProjectRecallService`; the single cloud adapter is
`persistence.project_recall.SupabaseRecallRepository`.

It reads existing `user_projects` and `morpheuswire_project_assets` through the
established Assets client. Reads never hydrate a workspace, start Electron or
a sidecar, reconcile writes, launch jobs, or invoke a provider. No second story
model, asset catalog, or operation lifecycle is introduced.

## Runtime isolation

Do not install the official SDK into the legacy `.venv`: both the SDK and the
legacy local adapters use the `mcp` import namespace. From this same checkout:

```powershell
python -m venv .artifacts\chatgpt-mcp-venv
.\.artifacts\chatgpt-mcp-venv\Scripts\python.exe -m pip install -r morpheus_chatgpt/requirements.lock.txt
.\.artifacts\chatgpt-mcp-venv\Scripts\python.exe -m morpheus_chatgpt
```

Startup requires the explicit process configuration in `.env.example`; it does
not load checkout dotenv files. Missing OAuth configuration fails before
opening persistence. The default listener is loopback. Hosted operation must
configure its bind address and preserve `/mcp` and OAuth discovery routes.
`/healthz` is liveness only. Existing website/worker startup is unchanged.

## Token contract and release gate

The configured issuer must mint an RS256/ES256 access token with exact `iss`,
exact single MCP-resource `aud`, canonical account UUID `sub`, integer `iat`
and `exp` with a lifetime of at most one hour, an allowlisted `client_id`,
`role=authenticated`, and space-delimited `scope` including `morpheus:read`.
JWT discovery URLs are never trusted. Backend service credentials, normal
website sessions, and development bypasses are not caller identities.

This is an implemented resource-server contract, not completed OAuth linking.
Public discovery for the existing Supabase project reported OAuth disabled on
2026-10-08. Supabase documents standard OpenID scopes and a default audience
of `authenticated`; enabling it alone will not meet this contract. Complete
an explicit supported issuance/permission adapter, consent and actual ChatGPT
client/callback registration before release. Never relax resource or project
checks to make an incompatible issuer appear connected.

`python -m morpheus_chatgpt.preflight --issuer <HTTPS_ISSUER> --jwks-url
<HTTPS_JWKS> --resource <HTTPS_MCP_RESOURCE> --report <NEW_REPORT_PATH>` checks
bounded public discovery only. Supply the actual URLs on one command line.
Passing metadata is not proof of user consent or a linked ChatGPT account.

## Exposed tools and records

- `morpheus_list_projects`: bounded, owner-scoped existing project index.
- `morpheus_get_project`: existing metadata; unknown source revisions stay null.
- `morpheus_list_assets`: Story Atom references and allowlisted media IDs/hashes.
- `morpheus_read_story_snapshot`: explicit asset ID/hash and paged projection.
- `morpheus_deliver_media`: five-minute link to existing content-addressed media.

The service is owner-only. It does not silently infer team/shared grants.
Story bytes are capped at 32 MiB and SHA-256 verified in full before any excerpt;
results are capped at 16,000 Unicode codepoints. Changed asset hashes during
paging or delivery conflict instead of mixing revisions. A projection is not
an authoring source, approval, or proof of which story revision is current.

The cloud adapter explicitly reuses the existing Assets publisher's path codec,
including its `objects/<kind>/<sha>` layout and normalized project names. It
never renames existing media to match a new path assumption. Bucket, namespace,
expected hash, MIME type, and exact signed URL origin/path are validated.
Mutable media locators are rejected. Revocation blocks new links, while already
issued bearer links expire within five minutes. A returned hash is not a claim
that the MCP server downloaded the image or video bytes.

## Verification

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
.\.artifacts\chatgpt-mcp-venv\Scripts\python.exe -m pytest -p pytest_asyncio.plugin -c services/chatgpt_mcp/pytest.ini --confcutdir=services/chatgpt_mcp services/chatgpt_mcp/tests -q
```

The default suite blocks external HTTP. It tests fixture JWTs/records, actual
SDK HTTP calls, the real Assets client against mocked upstreams, ownership and
hash conflicts, outage handling, storage compatibility and OAuth preflight.

Separate operator diagnostics retrieved existing cloud records from two fresh
processes and verified a signed image's downloaded SHA-256. Those backend-key
checks are NOT real OAuth linking, new-write persistence, job/purchase replay,
Electron synchronization, or proof of deployed operation with the computer off.
No plugin is registered with a placeholder endpoint. No paid generation occurs.
See `docs/01-architecture/ChatGPT First Migration.md` for the implementation
receipt and the next acceptance gates.

## Official references

- https://developers.openai.com/plugins/build/mcp-server
- https://developers.openai.com/plugins/build/auth
- https://supabase.com/docs/guides/auth/oauth-server/oauth-flows
- https://supabase.com/docs/guides/auth/oauth-server/token-security
