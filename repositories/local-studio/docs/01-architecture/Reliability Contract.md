# Local Runtime Reliability Contract

This contract describes the local Electron/Vite Studio and its CLI processes.
Project files and the Story Atom `store.db` are the durable authoring state;
the SQLite workspace catalog is a rebuildable index. Studio startup requires
no Morpheus backend service or hosted database.

1. **Local files own project state.** Project manifests, source files, Story
   Atom data, and generated assets remain under the project directory. Catalog
   recovery may rebuild an index from those files but must not rewrite source
   facts.
2. **Operations identify their inputs.** A stage records the project, stage,
   input revision, and outcome. Replaying a read is safe; a write must detect a
   stale source revision instead of silently replacing newer authoring state.
3. **CLI processes are bounded.** The Studio starts provider and Story Atom
   CLIs with explicit project roots, cancellation, timeouts, and structured
   exit results. A child failure is reported as a local operation failure.
4. **Paid media requires a user action.** Planning and estimating do not call a
   provider. A paid render begins only after the creator approves its visible
   Studio card; the approved operation keeps its frozen inputs and provider
   receipt for recovery.
5. **A retry checks for prior effects.** Before repeating a provider request,
   recovery inspects the local operation record and provider receipt. It does
   not issue a second paid request when the first result is uncertain.
6. **Failures preserve evidence.** Errors retain a safe category, operation
   identity, elapsed time, and relevant local paths. Secrets, prompt contents,
   and unnecessary personal data are omitted from diagnostic logs.
7. **Unavailable providers stay explicit.** Missing CLIs, sign-in state, local
   models, or provider routes produce an actionable unavailable state; they do
   not fall back to a hosted Morpheus service.

## Verification boundary

A frontend build establishes that the Studio bundle compiles. A local project
journey must also show the real Electron or `/local-dev-ipc` path, a project
file or Story Atom state change, and a readback from disk before it is called
end-to-end verified. Provider execution is a separate check and must not spend
credits without the creator's explicit approval.
