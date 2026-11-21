import { ComicFlipbookPlayer, type ComicBalloonPatchItem, type ComicFlipbookData } from './ComicFlipbookPlayer';
import type { V2DeliveryScorecard } from './v2Api';

const CHECK_LABELS: Record<string, string> = {
  story_comprehension: 'Story prepared', orthogonal_cards: 'Cards reviewed',
  spatial_3d_check: 'Scene checked', actor_free_loc_grid: 'Location captured',
  previs_renders: 'Previs captured', style_collage: 'Style reference',
  seven_part_shot: 'Shot prepared', voiced_flipbook: 'Voiced flipbook',
};
const DELIVERY_LABELS: Record<string, string> = {
  deliv_loc_grid: 'Location grid', deliv_blocking: 'Blocking still',
  deliv_previs_mp4: 'Previs video', deliv_style: 'Style reference', deliv_flipbook_mp4: 'Voiced flipbook',
};

type DeliveryItem = {
  deliveryId: string;
  outputWorkspaceId: string;
  status: 'complete' | 'delivered_with_gaps';
  dialogueGapCount?: number;
  viewingUrl?: string | null;
  editablePackageUrl?: string | null;
};

type Props = {
  projectId: string;
  outputWorkspaceId: string | null;
  flipbook: ComicFlipbookData | null;
  balloonPatches: ComicBalloonPatchItem[];
  deliveries: DeliveryItem[];
  scorecardData: V2DeliveryScorecard | null;
  onSaveBalloonPatch?: (patch: ComicBalloonPatchItem) => void | Promise<void>;
  onRefreshScorecard?: () => void | Promise<void>;
};

export function DestinationDelivery({
  projectId,
  outputWorkspaceId,
  flipbook,
  balloonPatches,
  deliveries,
  scorecardData,
  onSaveBalloonPatch,
  onRefreshScorecard,
}: Props) {
  const sc = scorecardData?.scorecard;
  const delivs = scorecardData?.deliverables ?? [];

  return (
    <section
      data-testid="dest-view-delivery"
      style={{ display: 'grid', gap: 12, padding: '0 12px 12px', minWidth: 0 }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <h3 style={{ margin: 0, color: '#f4f6fa' }}>Delivery</h3>
        {onRefreshScorecard ? (
          <button type="button" className="cc-btn-quiet" data-testid="delivery-refresh-btn" onClick={() => void onRefreshScorecard()}>
            Refresh
          </button>
        ) : null}
      </div>

      {sc ? (
        <div
          data-testid="delivery-scorecard"
          style={{
            padding: 12,
            borderRadius: 10,
            background: '#0f1529',
            border: '1px solid rgba(155,170,255,0.24)',
            display: 'grid',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            <span>Media review pending</span>
            <div data-testid="scorecard-completion" style={{ padding: '8px 12px', borderRadius: 8, background: '#0b1020', border: '1px solid rgba(181,241,209,0.35)' }}>
              <div style={{ fontSize: 11, color: '#b9c6ff' }}>Readiness</div>
              <strong style={{ fontSize: 18, color: '#b5f1d1' }}>
                {sc.completion_score}% ({sc.passed_checks}/{sc.total_checks})
              </strong>
            </div>
          </div>

          <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 4, fontSize: 12 }}>
            {sc.checks.map((c) => (
              <li key={c.id} style={{ color: c.passed ? '#b5f1d1' : '#ffd58a' }}>
                {c.passed ? 'Ready' : 'Pending'} · {CHECK_LABELS[c.id] ?? c.label}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {delivs.length > 0 ? (
        <ul
          data-testid="delivery-files-list"
          style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}
        >
          {delivs.map((d) => (
            <li
              key={d.id}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: 10,
                borderRadius: 8,
                background: '#0f1529',
                border: '1px solid rgba(155,170,255,0.2)',
                gap: 8,
                flexWrap: 'wrap',
              }}
            >
              <div>
                <strong style={{ color: '#f4f6fa' }}>{DELIVERY_LABELS[d.id] ?? d.label}</strong>
                <div style={{ fontSize: 12, color: '#b9c6ff' }}>{d.kind}</div>
              </div>
              <a className="splash-button" href={d.url} download>
                Download
              </a>
            </li>
          ))}
        </ul>
      ) : null}

      <ComicFlipbookPlayer
        projectId={projectId}
        outputWorkspaceId={outputWorkspaceId ?? flipbook?.outputWorkspaceId ?? 'default'}
        flipbook={flipbook}
        balloonPatches={balloonPatches}
        onSaveBalloonPatch={onSaveBalloonPatch}
      />

      {deliveries.length ? (
        <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
          {deliveries.map((d) => (
            <li
              key={d.deliveryId}
              style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: 10, borderRadius: 8, border: '1px solid rgba(255,255,255,0.1)' }}
            >
              <div>
                <strong>{d.status === 'delivered_with_gaps' ? 'Delivered with gaps' : 'Ready'}</strong>
                {d.dialogueGapCount ? <span> · {d.dialogueGapCount} dialogue gap(s)</span> : null}
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                {d.viewingUrl ? (
                  <a className="splash-button" href={d.viewingUrl} download>
                    Download file
                  </a>
                ) : null}
                {d.editablePackageUrl ? (
                  <a className="cc-btn-quiet" href={d.editablePackageUrl} download>
                    Editable package
                  </a>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : delivs.length === 0 ? (
        <p style={{ margin: 0, color: '#b9c6ff' }}>No deliveries</p>
      ) : null}
    </section>
  );
}
