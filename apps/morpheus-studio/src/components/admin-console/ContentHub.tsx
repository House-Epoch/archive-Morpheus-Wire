import { useState } from 'react';
import { NewsPostsTab } from './NewsPostsTab';
import { WalkthroughMediaTab } from './WalkthroughMediaTab';
import { BrandingTab } from './BrandingTab';

type ContentTab = 'news' | 'walkthrough' | 'branding';

/** Content section — News, Walkthrough Media, and Branding under one
 * sidebar entry (admin console redesign §2.7). */
export function ContentHub({
  teamId,
  accessToken,
  supportEmail,
}: {
  teamId: string | null;
  accessToken: string | null;
  supportEmail: string;
}) {
  const [tab, setTab] = useState<ContentTab>('news');
  return (
    <div>
      <div className="admin-console-section-tabs">
        <button type="button" className={tab === 'news' ? 'is-active' : ''} onClick={() => setTab('news')}>
          News & more
        </button>
        <button type="button" className={tab === 'walkthrough' ? 'is-active' : ''} onClick={() => setTab('walkthrough')}>
          Walkthrough media
        </button>
        <button type="button" className={tab === 'branding' ? 'is-active' : ''} onClick={() => setTab('branding')}>
          Branding
        </button>
      </div>
      {tab === 'news' ? (
        teamId && accessToken
          ? <NewsPostsTab teamId={teamId} accessToken={accessToken} />
          : <div className="admin-console-card">Waiting for team context…</div>
      ) : null}
      {tab === 'walkthrough' ? (
        teamId && accessToken
          ? <WalkthroughMediaTab teamId={teamId} accessToken={accessToken} />
          : <div className="admin-console-card">Waiting for team context…</div>
      ) : null}
      {tab === 'branding' ? <BrandingTab supportEmail={supportEmail} /> : null}
    </div>
  );
}
