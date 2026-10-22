# R0 threat model

Status: mixed design inventory and R0 harness evidence. Rows below distinguish exercised harness controls from controls still requiring app/runtime integration.

| Boundary / threat | Impact | Required control / evidence |
|---|---|---|
| Renderer sends forged IPC or arbitrary paths | Project data overwrite or local code access | Harness checks resolved project-root containment and request schemas; Electron sender checks and IPC allowlisting remain unimplemented. |
| Malicious project document or prompt injection | Untrusted text drives file, process or provider actions | Treat project text and imported media metadata as untrusted; tools expose least privilege; approval is a separate trusted action. |
| CLI argument injection / unsafe permissions | Arbitrary commands or filesystem access | Use fixed executable mapping and structured arguments, no shell concatenation; permissions deny by default; reject elevated/bypass flags. |
| Child process survives cancellation or crash | Resource leak, duplicate jobs, unexpected writes | Supervisor owns process groups, timeout, abort and reap; record process receipt and verify no child remains. Contract harness releases a successful graph lease and exposes owner-checked manual release only after process-stop confirmation; durable media state is read after restart and ambiguous `unknown` jobs cannot resubmit. |
| Project-root traversal or symlink escape | Reads/writes outside selected project | Canonicalize paths, reject traversal and disallowed symlink targets, enforce size/extension limits; test Windows path edge cases. |
| Concurrent graph writers / retry replay | Lost updates or duplicate graph changes | Harness serializes imports with a SQLite immediate transaction; enforces expected-revision check, durable project lease, payload-bound idempotency and file-first/index recovery. |
| Higgsfield approval spoof/replay | Unapproved spend or wrong-input remote job | Harness schema-validates immutable approval shape, binds request/input/project/provider/model, checks expiry and persists one-use IDs. Durable fixture job state survives reopen and offline dispatch is rejected. No provider dispatch exists here; real-provider reconciliation remains open. |
| Credential exposure through renderer, project files or logs | Account compromise | Keep credentials in OS-protected storage; pass only to isolated process; redact argv, environment, stderr and structured events; never put values in artifacts. |
| Unexpected outbound network | Source or credential exfiltration | R0 decision: app runtime has no direct cloud HTTP; LLM calls go only through user-installed CLIs via `cli-route`; Higgsfield is the sole approved media destination after approval. Real ephemeral loopback HTTP harness checks Host/peer/token; no production listener or OS-level egress capture exists. |
| Malformed/oversized MCP payload | Crash, resource exhaustion, path abuse | Runtime harness validates against the four Draft 2020-12 schemas, including bounded arrays; timeouts, queue caps and cancellation remain unimplemented. |
| Media file substitution or corrupt download | Wrong asset linked or unsafe decode | Success transition checks project-contained artifact path, actual byte length and SHA-256. Provider MIME verification, download limits and immutable remote receipt integration remain open. |
| Logs include story/private source text | Confidentiality loss | Event allowlist and redaction; store hashes and IDs instead of raw prompt/source by default. Define retention before implementation. |

Open review items: production token handoff and listener lifecycle, Windows ACL and protected-store behavior, exact Higgsfield host set, model/CLI permission defaults, and local audit retention. Offline policy is decided: local work continues while media jobs remain `queued` and no dispatch occurs until explicit retry; restart reconciles a known remote job before retry.
