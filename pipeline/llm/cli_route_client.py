"""Thin Morpheus client for the existing House-Epoch/cli-route SDK.

Provider credentials are loaded only through core.cli_credentials. Calls are
single shot and always set autoGrantPermissions false.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

CLI_ROUTE_ROOT = Path(r"D:\Luna Portal\Repos\cli-route")
SDK_ENTRY = CLI_ROUTE_ROOT / "dist" / "index.js"

_JS = r'''const fs=require("fs");
const {CliRouter}=require(process.env.MORPHEUS_CLI_ROUTE_SDK);
(async()=>{
 const q=JSON.parse(fs.readFileSync(0,"utf8"));
 const r=new CliRouter({autoMaintainOnFirstUse:false});
 // The installed SDK may already supply these switches. Normalize the actual
 // command before spawn (including resumes), without changing the shared SDK.
 const driver=r.getProvider(q.provider);
 for(const method of ['buildSingleCallCommand','buildConversationalTurnCommand']){
  const original=driver[method].bind(driver);
  driver[method]=(...input)=>{
   const spec=original(...input);const seen=new Set();
   const once=new Set(['--ignore-user-config','--ignore-rules','--strict-mcp-config','--safe-mode','--restricted']);
   spec.args=spec.args.filter(arg=>{if(!once.has(arg))return true;if(seen.has(arg))return false;seen.add(arg);return true;});
   return spec;
  };
 }
 const abort=new AbortController();
 const timer=q.abortPath?setInterval(()=>{if(fs.existsSync(q.abortPath)) abort.abort();},100):null;
 try {
  const build={id:"morpheus-"+Date.now(),provider:q.provider,mode:q.conversation?"conversational":"single-call",
   model:q.model||undefined,reasoningEffort:q.effort||undefined,cwd:q.cwd,cd:q.cwd,
   autoGrantPermissions:false,timeoutMs:q.timeoutMs||60000,extraArgs:q.extraArgs||[],
   systemInstruction:q.system||undefined,allowedDirs:q.allowedDirs||[]};
  let session;
  if(q.conversation){
   session=await r.openSession(build);
   if(q.session?.providerSessionId) session.restorePersistedState(q.session.id,q.session.providerSessionId,q.session.history||[]);
  }
  const input={userInput:q.prompt,cwd:q.cwd,media:q.media||[],signal:abort.signal};
  const x=session?await session.send(input):await r.call(build,input);
  if(x.exitCode!==0) throw new Error('CLI exited '+x.exitCode+': '+(x.rawStderr||'').slice(0,1500));
  const savedSession=session?{id:session.sessionId,providerSessionId:session.getProviderSessionId(),history:session.getHistory().map(t=>({turnNumber:t.turnNumber,timestamp:t.timestamp,userInput:t.userInput,mediaFiles:[]}))}:undefined;
  const lines=(x.rawStdout||'').split('\n').flatMap(line=>{try{return [JSON.parse(line)];}catch{return [];}});
  if(q.provider==='claude'){
   const index=q.extraArgs.indexOf('--tools');
   const requested=index>=0?q.extraArgs[index+1]:'';
   const init=lines.find(e=>e.type==='system'&&e.subtype==='init');
   if(requested && requested!=='default' && init && !(init.tools||[]).length)
    throw new Error('Claude exposed no tools despite an explicit --tools request; no tool work was performed');
  }
  const agyResult=q.provider==='agy'?lines.findLast(e=>e.event==='result')?.result:undefined;
  const observedModel=q.provider==='agy'?lines.find(e=>e.event==='init')?.init?.model:undefined;
  if(agyResult?.status && agyResult.status!=='SUCCESS') throw new Error('Agy returned '+agyResult.status);
  const text=agyResult?agyResult.response:x.text;
  const policy=q.provider==='agy'?{deniedActions:agyResult?.denied_actions||[],mode:lines.find(e=>e.event==='init')?.init?.permission_mode}:undefined;
  process.stdout.write(JSON.stringify({savedSession,text,provider:q.provider,model:observedModel||x.model||q.model,effort:x.reasoningEffort||q.effort,modelReceiptSource:observedModel?'provider-init':x.model?'sdk':'explicit-provider-argv',processId:x.processId,sessionId:x.providerSessionId,exitCode:x.exitCode,durationMs:x.durationMs,processKilled:x.processKilled,argv:x.commandSpec.args,policy,toolEvents:q.readOnly?x.events.filter(e=>e.type==='tool_use').map(e=>e.raw):undefined,auditStdout:q.auditEvents?x.rawStdout:undefined}));
 } finally { if(timer) clearInterval(timer); await r.closeAllSessions(); }
})().catch(e=>{process.stderr.write(String(e&&e.message||e));process.exitCode=1;});'''

def validate_local_request(*, token: str | None, expected_token: str | None,
                           host: str, peer: str, bind: str = "127.0.0.1") -> None:
    """Validate the app/router HTTP boundary before dispatch."""
    import hmac
    import ipaddress
    if bind not in {"127.0.0.1", "::1", "localhost"}:
        raise PermissionError("cli-route must bind to loopback")
    if host.split(":", 1)[0].strip("[]").lower() not in {"127.0.0.1", "::1", "localhost"}:
        raise PermissionError("non-localhost Host rejected")
    try:
        if not ipaddress.ip_address(peer).is_loopback:
            raise PermissionError("non-loopback peer rejected")
    except ValueError:
        raise PermissionError("invalid peer address") from None
    if not token or not expected_token or not hmac.compare_digest(token, expected_token):
        raise PermissionError("missing or invalid bearer token")


def validate_provider_argv(argv: list[str]) -> None:
    """Fail closed if the selected router driver adds a permission bypass."""
    forbidden = {"--dangerously-skip-permissions", "--dangerously-bypass-approvals-and-sandbox",
                 "--dangerously-bypass-hook-trust", "--yolo", "--always-approve", "bypassPermissions"}
    if any(arg in forbidden for arg in argv):
        raise PermissionError("cli-route generated a provider argv with permission bypass enabled")


def call(provider: str, prompt: str, *, cwd: str | Path, model: str = "",
         effort: str = "", system: str = "", media: list[str] | None = None,
         allowed_dirs: list[str] | None = None,
         timeout: float = 60, env: dict[str, str] | None = None,
         read_only: bool = False, abort_path: str | Path | None = None,
         audit_events: bool = False, conversation: bool = False,
         session: dict | None = None, agent_args: list[str] | None = None) -> dict[str, Any]:
    if not SDK_ENTRY.is_file():
        raise RuntimeError("Existing cli-route SDK build is unavailable")
    from core import cli_credentials
    child_env = dict(cli_credentials.apply(dict(os.environ)))
    child_env.update(env or {})
    if provider == 'claude':
        # Apply after credential/session cleanup, which intentionally removes
        # inherited CLAUDE_CODE_* settings. These are per-child, never global.
        child_env.update(CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1',
                         DISABLE_TELEMETRY='1', DISABLE_ERROR_REPORTING='1')
    child_env["MORPHEUS_CLI_ROUTE_SDK"] = str(SDK_ENTRY)
    child_env["NO_COLOR"] = "1"
    extra_args = []
    if read_only:
        if provider == "codex":
            extra_args = ["--sandbox", "read-only", "--ignore-user-config", "--ignore-rules", "-c", "approval_policy=\"never\"", "-c", "mcp_servers={}"]
        elif provider == "claude":
            extra_args = ["--tools", "", "--safe-mode", "--restricted", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--effort", effort]
        elif provider == "grok":
            extra_args = ["--tools", "", "--deny", "*", "--no-subagents", "--disable-web-search", "--permission-mode", "plan", "--reasoning-effort", effort]
        elif provider == "agy":
            extra_args = ["--mode", "plan", "--sandbox", "--disable-slash-commands", "--effort", effort]
        else:
            raise PermissionError("provider has no verified read-only PREGRAPH policy")
    extra_args.extend(agent_args or [])
    from pipeline.llm.local_mcp_policy import isolate_mcp_args
    extra_args = isolate_mcp_args(provider, extra_args)
    if provider == 'codex':
        # Plugins/apps load independently of --ignore-user-config and may start
        # remote MCPs before the model's first turn. Isolate every Morpheus call,
        # including PREGRAPH, from the user's globally installed integrations.
        extra_args += ['-c', 'features.daemon_auto_start=false', '-c', 'features.plugins=false',
                       '-c', 'features.remote_plugin=false', '-c', 'features.apps=false',
                       '-c', 'features.hooks=false', '-c', 'features.memories=false',
                       '-c', 'features.skill_search=false', '-c', 'features.browser_use=false',
                       '-c', 'features.computer_use=false']
    validate_provider_argv(extra_args)
    payload = json.dumps({"provider": provider, "prompt": prompt, "cwd": str(Path(cwd).resolve()),
                          "conversation": conversation, "session": session,
                          "model": model, "effort": effort, "system": system,
                          "media": media or [], "allowedDirs": allowed_dirs or [],
                          "timeoutMs": int(timeout * 1000), "extraArgs": extra_args,
                          "abortPath": str(abort_path) if abort_path else None, "readOnly": read_only,
                          "auditEvents": audit_events})
    bearer = secrets.token_urlsafe(32)
    outcome: dict[str, Any] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            return

        def do_POST(self) -> None:
            try:
                validate_local_request(token=self.headers.get("Authorization", "").removeprefix("Bearer "),
                                       expected_token=bearer, host=self.headers.get("Host", ""),
                                       peer=str(self.client_address[0]), bind=str(self.server.server_address[0]))
                if self.path != "/call":
                    raise PermissionError("unknown cli-route path")
                request_body = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode("utf-8")
                if read_only or conversation:
                    from pipeline.llm.process_tree import run_owned
                    proc = run_owned(["node", "-e", _JS], input=request_body, timeout=timeout+15, env=child_env)
                else:
                    proc = subprocess.run(["node", "-e", _JS], input=request_body, text=True,
                                          capture_output=True, encoding="utf-8", errors="replace",
                                          timeout=timeout + 15, env=child_env,
                                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if proc.returncode:
                    outcome["error"] = (proc.stderr or f"cli-route exited {proc.returncode}").strip()[:500]
                    self.send_response(502)
                    body = json.dumps({"error": outcome["error"]}).encode()
                else:
                    body = proc.stdout.encode("utf-8")
                    self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except PermissionError as exc:
                self.send_response(403)
                body = json.dumps({"error": str(exc)}).encode()
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as exc:
                outcome["error"] = str(exc)[:500]
                self.send_response(502)
                body = json.dumps({"error": outcome["error"]}).encode()
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        req = Request(f"http://127.0.0.1:{port}/call", data=payload.encode(), method="POST",
                      headers={"Authorization": f"Bearer {bearer}", "Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=timeout + 20) as response:
                result = json.loads(response.read().decode("utf-8"))
                validate_provider_argv(result.get("argv") or [])
                answer = str(result.get("text") or "")
                if re.search(r"^\s*\[(?:Kimi|Grok|Claude|Codex|Agy) Error\]|not signed in|no credential configured|authentication required", answer, re.I):
                    raise RuntimeError("Provider returned an authentication or execution error through cli-route")
                return result
        except Exception as exc:
            if "error" in outcome:
                raise RuntimeError(outcome["error"]) from None
            raise RuntimeError(f"Authenticated local cli-route request failed: {exc}") from None
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
