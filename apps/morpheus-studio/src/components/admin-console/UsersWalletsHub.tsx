import { useState } from 'react';
import { MembersHub } from './MembersHub';
import { AllowancesTab } from './AllowancesTab';
import { StaffTab } from './StaffTab';
import { TrialsHub } from './TrialsHub';
import { RequestsHub } from './RequestsHub';

type UsersTab = 'members' | 'wallets' | 'staff' | 'trials' | 'requests';

/** Users & Wallets section — merges Members, Staff, Trials, Requests and the
 * credit/wallet grants (former Token Allowance tab) into one sidebar entry
 * (admin console redesign §2.5). */
export function UsersWalletsHub({
  teamId,
  accessToken,
  isSuperAdmin,
  canSeeAdminOnly,
  canReviewTrials,
}: {
  teamId: string | null;
  accessToken: string;
  isSuperAdmin: boolean;
  canSeeAdminOnly: boolean;
  canReviewTrials: boolean;
}) {
  const [tab, setTab] = useState<UsersTab>('members');
  const tabs: { id: UsersTab; label: string; adminOnly?: boolean }[] = [
    { id: 'members', label: 'Members' },
    { id: 'wallets', label: 'Wallets & grants', adminOnly: true },
    { id: 'staff', label: 'Staff' },
    { id: 'trials', label: 'Trials' },
    { id: 'requests', label: 'Requests' },
  ];
  const visible = tabs.filter((t) => !t.adminOnly || canSeeAdminOnly);
  const active = visible.some((t) => t.id === tab) ? tab : visible[0].id;
  return (
    <div>
      <div className="admin-console-section-tabs">
        {visible.map((t) => (
          <button
            key={t.id}
            type="button"
            className={active === t.id ? 'is-active' : ''}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      {active === 'members' ? <MembersHub accessToken={accessToken} isSuperAdmin={isSuperAdmin} /> : null}
      {active === 'wallets' ? <AllowancesTab accessToken={accessToken} /> : null}
      {active === 'staff' ? (
        teamId ? <StaffTab teamId={teamId} accessToken={accessToken} isSuperAdmin={isSuperAdmin} />
          : <div className="admin-console-card">No team is available for staff management.</div>
      ) : null}
      {active === 'trials' ? (
        <TrialsHub accessToken={accessToken} canReviewTrials={canReviewTrials} />
      ) : null}
      {active === 'requests' ? <RequestsHub accessToken={accessToken} /> : null}
    </div>
  );
}
