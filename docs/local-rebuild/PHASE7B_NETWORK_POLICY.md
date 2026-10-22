# Local runtime MCP network boundary

Every call through `pipeline.llm.cli_route_client` applies the run-scoped policy
in `local_mcp_policy.py` before launching cli-route. Morpheus does not rewrite user CLI configuration files; CLI-managed changes
are checked separately in replay evidence.

| CLI | Runtime behavior |
| --- | --- |
| Codex | Ignore inherited configuration/rules, reset MCP registrations, accept only validated project registrations, and disable inherited plugin/app/hook integrations. |
| Claude | Strict inline MCP configuration, safe mode and restricted settings; an empty registration is supplied when no project MCP is needed. Child-only environment settings disable nonessential traffic, telemetry and error reporting after credential cleanup. |
| Grok, Kimi, Antigravity, Gemini | Launch refused until a verified per-run MCP isolation policy is implemented. Their global settings remain untouched. |

Remote MCP URLs are rejected in direct transports and stdio bridge arguments.
Codex overrides are parsed as TOML, including compact/equals options, quoted keys,
escaped characters and whitespace. Claude configurations are parsed as inline
JSON. Local app `media_mcp` configuration is checked on both load and save.
Loopback HTTP MCP and the project-bound Python stdio server remain supported.

The installed cli-route SDK can already add isolation switches. The Morpheus
adapter deduplicates those switches at the final command boundary for single
calls and conversations. Nonzero CLI exits raise an error. Claude initialization with no tools raises
an error when the caller explicitly requested tools.

## Observing a replay

`scripts/capture_run_network.py EVIDENCE_DIRECTORY` reads `capture-roots.json`
containing PID/creation-time pairs and writes TCP observations with ownership
and ancestry. Register roots before launching their children. Existing
`processes.jsonl` receipts can retain ancestors after they exit. PID creation
times prevent reuse from inheriting membership. Unknown ancestry remains
unknown and eligible for later reconciliation. A process that predates all
registered roots is outside their descendant trees.

Raw TCP sampling runs separately from slower ancestry resolution. Stop the
collector with `stop-fast-capture` in the evidence directory. No command lines,
credentials or network payloads are captured. This collector observes TCP;
sampling can miss short connections and does not establish UDP packet coverage.

For hostname evidence, the acceptance run also uses a local CONNECT proxy that
records requested host, originating PID/creation time, and the exact upstream
socket tuple. Reconcile every sampled external run-tree tuple against that log.
Keep denied requests, unresolved identities, actual sampling gaps and failed
attempts in the report. An IP shared by several services is not hostname proof.

The fresh replay also exposed a PREGRAPH correction failure: addressing only the
latest schema rejection allowed earlier errors to recur. Stage A now carries
all prior rejection errors, including archived bounded-cohort attempts, into
its next prompt. Accepted outputs and the strict evaluator are unchanged.
