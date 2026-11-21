# Local Studio Observability

Morpheus Studio runs on the creator's machine. The Electron process, local
development bridge, Python CLI, and provider CLI are the relevant operation
boundaries; no hosted Morpheus service is required for project work.

## Local operation records

For each meaningful operation, preserve a correlation identifier, project and
operation identity, start and finish times, duration, outcome, and a redacted
error category. The Studio progress channel reports stage transitions to the
active project view. Durable authoring facts remain in project files and Story
Atom's project store, rather than being inferred from progress messages.

## Diagnostic logs

Use the configured local log directory and rotate files to bound disk use.
Logs may include safe paths inside the active project, operation IDs, provider
names, and exit status. They must not include credentials, access tokens,
complete prompts, source text, or private media. A provider CLI owns its own
authentication and diagnostic output.

## Tracing

OpenTelemetry is inert unless an exporter endpoint is explicitly configured.
Local development does not require an exporter or a telemetry account. If an
endpoint is configured for a diagnostic session, the operator is responsible
for its destination and retention policy; do not attach prompts, credentials,
or project content to spans.

## Failure diagnosis

Start with the Studio operation result and correlation identifier, then inspect
the corresponding local log and project operation record. Distinguish user
input errors, unavailable local CLIs, provider failures, cancellation, timeout,
and internal defects. A responsive Vite page alone does not establish that the
Electron bridge, Python process, local persistence, or provider path works.
