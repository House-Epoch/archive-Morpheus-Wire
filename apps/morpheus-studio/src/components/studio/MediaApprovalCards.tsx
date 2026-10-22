import { useCallback, useEffect, useState } from 'react';

export interface MediaApprovalCard {
  job_id: string;
  manifest_hash: string;
  version: number;
  challenge: string;
  spec: { estimate: { credits: number; unit: string }; [key: string]: unknown };
}

export function MediaApprovalCards({ projectDir }: { projectDir: string }) {
  const [cards, setCards] = useState<MediaApprovalCard[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    if (!window.electronAPI?.mediaCards) return;
    try { const result = await window.electronAPI.mediaCards(projectDir); setCards(result.cards); setError(''); }
    catch (err) { setError(err instanceof Error ? err.message : String(err)); }
  }, [projectDir]);
  useEffect(() => { void refresh(); const timer = setInterval(() => void refresh(), 5000); return () => clearInterval(timer); }, [refresh]);
  const confirm = async (card: MediaApprovalCard) => {
    setBusy(card.job_id);
    try {
      await window.electronAPI?.mediaConfirm?.({ projectDir, job_id: card.job_id, manifest_hash: card.manifest_hash, expected_version: card.version, challenge: card.challenge });
      await refresh();
    } catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(null); }
  };
  if (!cards.length && !error) return null;
  return <aside aria-label="Media approvals" style={{ padding: 16, maxHeight: '45vh', overflow: 'auto', borderTop: '1px solid #a88b35', background: '#171611' }}>
    {error && <p role="alert">{error}</p>}
    {cards.map(card => <section key={card.job_id} style={{ padding: 12, border: '1px solid #a88b35', marginBottom: 12 }}>
      <strong>{card.spec.tool === 'apply_rebase' ? 'Confirm local rebase choices' : 'Approve Higgsfield generation'}</strong>
      <p>Estimated cost: {card.spec.estimate.credits} {card.spec.estimate.unit}</p>
      <p>Confirm this exact request. A change to the request or inputs requires a new approval.</p>
      <details><summary>Review exact request</summary><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(card.spec, null, 2)}</pre><code>{card.manifest_hash}</code></details>
      <button disabled={busy !== null} onClick={() => void confirm(card)}>{busy === card.job_id ? 'Confirming…' : `Confirm ${card.spec.estimate.credits} credit estimate`}</button>
    </section>)}
  </aside>;
}
