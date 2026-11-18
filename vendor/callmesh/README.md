# Callmesh

Callmesh connects applications and agents to locally installed command-line AI tools. It provides provider adapters, one-off calls, retained conversations, background jobs, rooms, an SDK, a command line, an application-facing MCP server and an HTTP bridge. The built-in provider IDs are `claude`, `codex`, `agy`, `grok`, `kimi` and `muse`.

Start with the [engine contract](docs/ENGINE-CONTRACT.md) for host integration and provider execution boundaries, the [operations guide](docs/OPERATIONS.md) for safe inspection and recovery, and the [lexicon](docs/LEXICON.md) for terms used by people and agents. The [connector and model workbook](docs/connector-knowledge/connector-capabilities.xlsx) is the editable knowledge reference; its [JSON projection](docs/connector-knowledge/connector-capabilities.json) is for machine reading. See the [knowledge maintenance guide](docs/connector-knowledge/MAINTENANCE.md), [implementation and limits](docs/connector-knowledge/IMPLEMENTATION.md), [historical transport coverage](docs/connector-knowledge/receipts/connector-transport-coverage-2026-11-16.md), and [live validation receipt](docs/connector-knowledge/receipts/live-connector-validation-2026-11-16.md).

## Quick start

Requirements: Node.js **22.13 or later**, npm, and a checkout of this repository. Installing Callmesh does not install or sign in to a provider CLI.

```sh
npm ci
npm run build
node dist/cli/index.js doctor --read-only --json
node dist/cli/index.js connector inspect claude --json
node dist/cli/index.js connector health claude --json
```

Replace `claude` with another provider ID, or omit it to inspect all providers. The `doctor --read-only` form uses filesystem discovery and does not run provider executables, install, update, log in, or send a model request. Health is an assessment of the evidence available to it: **unknown is not ready**. Plain `doctor` and `discover` are different legacy commands and can execute a CLI version probe. Do not use them as a substitute for the read-only form.

Run `node dist/cli/index.js --help` for the command list. If the package is installed as a command, `callmesh` can replace `node dist/cli/index.js` in the examples. `npm test` builds and runs the suite; tests use fake providers unless a test explicitly states otherwise.

## Calling and conversations

Opening a provider's plain command usually starts an interactive terminal; passing a prompt to its non-interactive command runs a single request. Neither alone means that one long-lived process carries every turn. Callmesh's normal conversation routes generally start a process per turn and resume the exact native session; persistent streams are a separate option with provider-specific support. See [operations](docs/OPERATIONS.md#choose-a-route-and-policy) and the [live receipt](docs/connector-knowledge/receipts/live-connector-validation-2026-11-16.md) for the tested limits.

A one-off call sends a prompt through the selected adapter and returns a result. A retained conversation records history and the provider's native session identity. Continuation requires that exact identity and matching session binding; missing, placeholder or mismatched identity is refused. It does not silently select a latest session or replay history. A send that may have reached a provider can be `outcome_unknown`; reconcile it before deciding whether another operation is safe.

After selecting an authorized installed provider and access policy, the CLI exposes these operations:

```sh
callmesh conversation open --provider claude --json
callmesh conversation send --id <conversation-id> --prompt "Hello" --json
callmesh conversation history --id <conversation-id> --json
callmesh conversation close --id <conversation-id> --json
```

These send commands invoke a provider and may use its tools or consume usage. They are not health probes. The legacy `session` spelling is an alias for `conversation`. A conversation close ends its session; it is not proof that external work or side effects were undone.

The SDK supplies the same building blocks:

```ts
import { CallmeshRouter } from 'callmesh';

const router = new CallmeshRouter();
const session = await router.openSession({
  id: 'example', provider: 'claude', mode: 'conversational',
  autoGrantPermissions: false,
});
const reply = await session.send('Hello');
await router.closeSession(session.sessionId);
```

This example requires an authorized, configured provider and performs a real call. Inspect `reply.status` and errors; a successful process launch alone is not a completed answer. Provider models, tool support, permissions and transport options differ. Use a policy appropriate to the work; do not assume that setting a workspace disables tools or grants containment.

## Jobs, rooms and interfaces

Background jobs return an ID so callers can inspect the original operation. Supply the same idempotency key and payload when retrying a job start; a changed payload conflicts. An ambiguous operation is not permission to create a new key and submit it again.

```sh
callmesh job start --provider claude --prompt "Summarize the approved notes" --idempotency-key example-1 --json
callmesh job status --id <job-id> --json
callmesh job wait --id <job-id> --json
callmesh job cancel --id <job-id> --json
```

Cancellation requests a stop; inspect the returned state and cleanup evidence rather than assuming every descendant exited. Rooms coordinate members, messages and turns; run `callmesh room` for its available operations. A live steer is injected only when supported; otherwise it is refused or queued for a later room turn, not silently replayed.

`callmesh mcp` serves Callmesh tools to an application over MCP; `callmesh serve --port 4318` starts the HTTP bridge. These are **application-facing** interfaces. They are separate from configuring an **upstream MCP server** for a provider's tools. Per-call upstream MCP is implemented for Claude and Codex; other built-in adapters reject it. Read the access and authentication options in the CLI help before exposing a bridge. Starting either interface is not installing an operating-system service.

## For agents and maintainers

Use the workbook as the editable record and the JSON as its generated projection. Before relying on the projection, run the consistency check documented in [knowledge maintenance](docs/connector-knowledge/MAINTENANCE.md). Compare the actual worker, binary, configuration, adapter, policy and scoped evidence. Documentation, advertised models, configuration, implementation and a completed live verification are different evidence classes. An unknown, stale or mismatched required capability must remain unknown or be refused; never turn a catalog entry into proof of execution.

Managed connector control is **opt-in** through the SDK. The owner supplies scoped profile and health evidence; no ready profile is automatically created. Its checks have documented limits, including configuration coverage and process cleanup, in [implementation and limits](docs/connector-knowledge/IMPLEMENTATION.md). No connector or transport is certified for live use merely because a fake test passed. See the [coverage receipt](docs/connector-knowledge/receipts/connector-transport-coverage-2026-11-16.md) before making a claim about testing.

Maintenance is separate from inspection. `callmesh maintain` defaults to install/update actions; login is requested with `--login`. Do not run it as a doctor or assume a launcher cannot update itself. See [operations](docs/OPERATIONS.md) before performing maintenance or recovering uncertain work.

## More reference

The SDK also exposes the programmable handler and communication hub for applications coordinating calls. See the built CLI's help and the exported types for current options. The [extension playbook](docs/EXTENSION-PLAYBOOK.md) covers adding an adapter and its checks. For security and deployment boundaries, consult [operations](docs/OPERATIONS.md) and the current access and bridge options before enabling tools or accepting requests.
