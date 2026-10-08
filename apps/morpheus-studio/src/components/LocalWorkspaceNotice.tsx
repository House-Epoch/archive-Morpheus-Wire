export function LocalWorkspaceNotice() {
  return (
    <section className="agent-chat" aria-label="Local workspace" data-testid="local-workspace-notice">
      <div style={{ padding: '24px', maxWidth: '420px' }}>
        <h2>Local workspace</h2>
        <p>You are viewing saved project records and media from this folder.</p>
        <p>Local execution is not available in this build.</p>
      </div>
    </section>
  );
}
