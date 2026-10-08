"""OAuth HTTP boundary composed from the official MCP SDK handlers."""
from __future__ import annotations

from html import escape
import json
import re
import secrets
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.handlers.register import RegistrationHandler
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.client_auth import AuthenticationError
from mcp.server.auth.provider import AuthorizeError
from mcp.server.auth.settings import ClientRegistrationOptions
from mcp.server.transport_security import RequestBodyLimitMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route, request_response

from core.project_recall import READ_SCOPE
from core.project_commands import WRITE_SCOPE
from morpheus_chatgpt.oauth_provider import (
    HashedClientAuthenticator, MorpheusOAuthProvider, SupabaseAccountAuthority,
)

_COOKIE = "__Host-mw_oauth_browser"
_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
_FORM_TYPE = "application/x-www-form-urlencoded"


def _error(code="invalid_request", status=400):
    return JSONResponse({"error": code}, status_code=status, headers=_NO_STORE)


async def _form(request: Request):
    if request.headers.get("content-type", "").split(";")[0].lower() != _FORM_TYPE:
        raise ValueError("Form content type required")
    form = await request.form()
    items = form.multi_items()
    if len(items) > 24 or len({k for k, _ in items}) != len(items):
        raise ValueError("Duplicate or excessive parameters")
    if any(not isinstance(v, str) or len(v) > 16384 for _, v in items):
        raise ValueError("Invalid parameter")
    return form


def _json_object(raw: bytes):
    def distinct(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON member")
            result[key] = value
        return result
    value = json.loads(raw, object_pairs_hook=distinct,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
    if not isinstance(value, dict):
        raise ValueError("JSON object required")
    return value


def _issuer_redirect(response: Response, provider: MorpheusOAuthProvider) -> Response:
    """Only decorate validated exact callback destinations, including SDK errors."""
    location = response.headers.get("location")
    if not location:
        return response
    parsed = urlsplit(location)
    target = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
    if target in provider.config.redirect_uris and not parsed.fragment:
        params = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k != "iss"]
        params.append(("iss", provider.config.issuer))
        response.headers["location"] = urlunsplit(
            (parsed.scheme, parsed.netloc, parsed.path, urlencode(params), "")
        )
        # Never forward a browser POST body across the redirect.
        response.status_code = 303
    response.headers.update(_NO_STORE)
    return response


def _consent_html(request_id: str, nonce: str, accounts: SupabaseAccountAuthority,
                  scopes: list[str] | tuple[str, ...] = (READ_SCOPE,)) -> str:
    # The constructor has already refused any service/secret key here.
    settings = json.dumps({"request": request_id, "authUrl": accounts.url + "/auth/v1",
                           "publicKey": accounts.publishable_key}).replace("<", "\\u003c")
    write = WRITE_SCOPE in scopes
    heading = ("Give ChatGPT read access and permission to rename projects" if write
               else "Give ChatGPT read access to your stories and media")
    capabilities = ("ChatGPT will be able to list your projects, recall stored Story Atom snapshots, "
                    "and request private links to your existing media.")
    if write:
        capabilities += (" It can also change project display names. "
                         "This permission does not approve or edit Story Atom source, start operations, "
                         "generate media, or spend credits.")
    approve_label = "Connect with project renaming" if write else "Connect read access"
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Connect Morpheus Wire to ChatGPT</title>
<style nonce="NONCE">
:root{color-scheme:dark;font:17px/1.5 system-ui;background:#101317;color:#eef2f4}
body{margin:0;padding:2rem}main{max-width:32rem;margin:4vh auto}h1{line-height:1.15;font-size:2rem}
label{display:block;margin:1rem 0 .3rem}input,button{box-sizing:border-box;width:100%;font:inherit;padding:.75rem;border-radius:.5rem;border:1px solid #64717e}
input{background:#20272e;color:inherit}button{cursor:pointer;margin-top:1rem;background:#d1f7b4;color:#152010;font-weight:650}
.secondary{background:transparent;color:inherit}button:disabled{opacity:.5;cursor:wait}.muted{color:#b6c1c9}
#status{min-height:1.5rem}a{color:#d1f7b4}[hidden]{display:none}
</style></head><body><main>
<p class="muted">Morpheus Wire · ChatGPT connection</p>
<h1>CONSENT_HEADING</h1>
<p>CONSENT_CAPABILITIES</p>
<p>Media links expire after five minutes. Anyone holding a link can use it until it expires. This connection lasts up to 30 days and can be removed in ChatGPT.</p>
<form id="connect">
<label for="email">Morpheus account email</label><input id="email" type="email" autocomplete="username" required>
<label for="password">Password</label><input id="password" type="password" autocomplete="current-password" required>
<div id="mfa" hidden><label for="code">Authenticator code</label><input id="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6"></div>
<button id="approve" type="submit">CONSENT_APPROVE</button>
</form><button id="deny" class="secondary" type="button">Cancel</button>
<p id="status" role="status" aria-live="polite"></p>
<p class="muted">Sign in with your existing Morpheus password. Passwords go directly to Morpheus account authentication and are never stored by this connection. If your account uses another sign-in method, open <a href="https://app.morpheuswire.io" target="_blank" rel="noopener noreferrer">Morpheus account settings</a>.</p>
<script nonce="NONCE">
"use strict";
const cfg=SETTINGS;
let session=null, factor=null, challenge=null;
const $=id=>document.getElementById(id);
const status=text=>{$("status").textContent=text;};
async function auth(path,body,bearer){
  const headers={"Content-Type":"application/json","apikey":cfg.publicKey};
  if(bearer) headers.Authorization="Bearer "+bearer;
  const response=await fetch(cfg.authUrl+path,{method:"POST",headers,body:JSON.stringify(body),credentials:"omit",redirect:"error",cache:"no-store"});
  if(!response.ok) throw new Error("Sign-in could not be verified. Check your details and try again.");
  return response.json();
}
async function decide(approved){
  const headers={"Content-Type":"application/json"};
  if(approved) headers.Authorization="Bearer "+session;
  const response=await fetch("/oauth/consent",{method:"POST",credentials:"same-origin",redirect:"error",cache:"no-store",
    headers,body:JSON.stringify({request:cfg.request,approved})});
  if(!response.ok) throw new Error(response.status===503?"Morpheus authentication is temporarily unavailable. Try again.":"This connection could not be approved. Restart linking from ChatGPT.");
  const result=await response.json();
  session=null; $("password").value=""; $("code").value="";
  window.location.replace(result.redirect_uri);
}
$("connect").addEventListener("submit",async event=>{
  event.preventDefault(); $("approve").disabled=true; $("deny").disabled=true; status("Verifying your account…");
  try{
    if(!session){
      const result=await auth("/token?grant_type=password",{email:$("email").value.trim(),password:$("password").value});
      session=result.access_token; $("password").value=""; $("password").required=false;
      const factors=(result.user?.factors||[]).filter(f=>f.status==="verified");
      if(factors.length){
        factor=factors.find(f=>f.factor_type==="totp");
        if(!factor) throw new Error("Use your Morpheus account settings to enable an authenticator before linking here.");
        $("mfa").hidden=false; $("code").required=true; $("code").focus(); status("Enter the code from your authenticator, then connect."); return;
      }
    }
    if(factor){
      challenge=(await auth("/factors/"+encodeURIComponent(factor.id)+"/challenge",{},session)).id;
      const result=await auth("/factors/"+encodeURIComponent(factor.id)+"/verify",{challenge_id:challenge,code:$("code").value},session);
      session=result.access_token; factor=null; challenge=null;
    }
    await decide(true);
  }catch(error){ status(error.message||"Connection unavailable. Try again."); }
  finally{ $("approve").disabled=false; $("deny").disabled=false; }
});
$("deny").addEventListener("click",async()=>{
  $("approve").disabled=true; $("deny").disabled=true;
  try{await decide(false);}catch(error){status(error.message);$("approve").disabled=false;$("deny").disabled=false;}
});
</script></main></body></html>""".replace("NONCE", escape(nonce, quote=True)).replace(
        "CONSENT_HEADING", escape(heading)).replace("CONSENT_CAPABILITIES", escape(capabilities)).replace(
        "CONSENT_APPROVE", escape(approve_label)).replace("SETTINGS", settings)


def oauth_routes(provider: MorpheusOAuthProvider, accounts: SupabaseAccountAuthority) -> list[Route]:
    config = provider.config
    authenticator = HashedClientAuthenticator(provider)
    authorize_handler = AuthorizationHandler(provider)
    token_handler = TokenHandler(provider, authenticator)
    registration_handler = RegistrationHandler(provider, ClientRegistrationOptions(
        # These are capabilities of newly registered clients, not granted user
        # permissions. Omitted authorize scope still means read-only consent.
        # Existing registrations and grants are never rewritten on activation.
        enabled=True, valid_scopes=list(config.supported_scopes), default_scopes=list(config.supported_scopes),
    ))

    async def metadata(_request):
        return JSONResponse({
            "issuer": config.issuer,
            "authorization_endpoint": config.issuer + "/authorize",
            "token_endpoint": config.issuer + "/token",
            "registration_endpoint": config.issuer + "/register",
            "revocation_endpoint": config.issuer + "/revoke",
            "scopes_supported": list(config.supported_scopes),
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["client_secret_post", "none"],
            "revocation_endpoint_auth_methods_supported": ["client_secret_post", "none"],
            "authorization_response_iss_parameter_supported": True,
        }, headers=_NO_STORE)

    async def authorize(request):
        try:
            params = request.query_params if request.method == "GET" else await _form(request)
            pairs = params.multi_items()
            if (len(pairs) > 24 or len({k for k, _ in pairs}) != len(pairs)
                    or any(not isinstance(v, str) or len(v) > 4096 for _, v in pairs)):
                return _error()
            # The SDK handles client/callback validation and applicable error redirects.
            # Reject omitted S256 explicitly; the SDK's default would assume it.
            if params.get("code_challenge_method") != "S256":
                return _error()
            return _issuer_redirect(await authorize_handler.handle(request), provider)
        except ValueError:
            return _error()

    async def token(request):
        try:
            form = await _form(request)
            if form.get("resource") != config.resource:
                return _error("invalid_target")
            if form.get("grant_type") not in {"authorization_code", "refresh_token"}:
                return _error("unsupported_grant_type")
            if form.get("grant_type") == "authorization_code" and not re.fullmatch(
                r"[A-Za-z0-9._~-]{43,128}", form.get("code_verifier", "")
            ):
                return _error()
            return await token_handler.handle(request)
        except ValueError:
            return _error()

    async def register(request):
        try:
            if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
                return _error()
            data = _json_object(await request.body())
            # Unused external metadata is not fetched. Keep the user-facing client
            # identity fixed in consent instead of trusting a DCR display name.
            if set(data) - {"redirect_uris", "token_endpoint_auth_method", "grant_types",
                            "response_types", "client_name", "client_uri", "logo_uri",
                            "scope", "contacts", "tos_uri", "policy_uri", "software_id",
                            "software_version", "application_type"}:
                return _error("invalid_client_metadata")
            response = await registration_handler.handle(request)
            response.headers.update(_NO_STORE)
            return response
        except ValueError:
            return _error("invalid_client_metadata")

    async def revoke(request):
        try:
            form = await _form(request)
            client = await authenticator.authenticate_request(request)
            raw = form.get("token")
            if not isinstance(raw, str) or not 1 <= len(raw) <= 1024:
                return _error()
            found = (await provider.load_access_token(raw) if raw.startswith("mw_at_")
                     else await provider.load_refresh_token(client, raw))
            if found is not None and found.client_id == client.client_id:
                await provider.revoke_token(found)
            return Response(status_code=200, headers=_NO_STORE)
        except AuthenticationError:
            return _error("invalid_client", 401)
        except ValueError:
            return _error()

    async def consent(request):
        try:
            if request.method == "GET":
                pairs = request.query_params.multi_items()
                if len(pairs) != 1 or pairs[0][0] != "request":
                    return _error()
                request_id = pairs[0][1]
                browser = request.cookies.get(_COOKIE, "")
                if not re.fullmatch(r"[A-Za-z0-9_-]{43}", browser):
                    browser = secrets.token_urlsafe(32)
                bound = await provider.bind_request(request_id, browser)
                nonce = secrets.token_urlsafe(24)
                response = HTMLResponse(_consent_html(request_id, nonce, accounts, bound.payload["params"]["scopes"]), headers={
                    **_NO_STORE, "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                    "X-Content-Type-Options": "nosniff",
                    "Content-Security-Policy": (
                        "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; "
                        f"script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                        f"connect-src 'self' {accounts.url}"
                    ),
                })
                response.set_cookie(_COOKIE, browser, secure=True, httponly=True,
                                    samesite="lax", max_age=600, path="/")
                return response
            if request.headers.get("origin") != config.issuer:
                return _error("access_denied", 403)
            if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
                return _error()
            data = _json_object(await request.body())
            if (set(data) != {"request", "approved"} or type(data["approved"]) is not bool
                    or not isinstance(data["request"], str)):
                return _error()
            bearer = request.headers.get("authorization", "")
            session = bearer[7:] if bearer.startswith("Bearer ") else ""
            redirect = await provider.decide(data["request"], request.cookies.get(_COOKIE, ""),
                                             session, data["approved"])
            return JSONResponse({"redirect_uri": redirect}, headers=_NO_STORE)
        except AuthorizeError as error:
            return _error(error.error, 400)
        except (ValueError, KeyError, TypeError):
            return _error()

    def route(path, endpoint, methods):
        return Route(path, RequestBodyLimitMiddleware(request_response(endpoint), 32768), methods=methods)

    return [
        route("/.well-known/oauth-authorization-server", metadata, ["GET"]),
        route("/authorize", authorize, ["GET", "POST"]),
        route("/token", token, ["POST"]),
        route("/register", register, ["POST"]),
        route("/revoke", revoke, ["POST"]),
        route("/oauth/consent", consent, ["GET", "POST"]),
    ]
