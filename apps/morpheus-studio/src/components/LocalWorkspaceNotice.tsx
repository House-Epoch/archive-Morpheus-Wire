export function LocalWorkspaceNotice() {
  return (
    <section className="agent-chat" aria-label="Local workspace" data-testid="local-workspace-notice">
      <div style={{ padding: '24px', maxWidth: '420px' }}>
        <h2>Local workspace</h2>
        <p>This folder is the source of truth for this project’s saved records and media.</p>
        <p>Committed Story Atom outline results appear here as they are saved.</p>
      </div>
    </section>
  );
}
