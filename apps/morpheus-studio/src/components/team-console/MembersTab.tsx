import { useEffect, useState } from 'react';
import { Users } from 'lucide-react';
import { fetchExternalMembers, type ExternalMember, type AccessRequest } from '../../lib/teamConsoleApi';

export function MembersTab({ teamId, accessToken }: { teamId: string; accessToken: string }) {
  const [members, setMembers] = useState<ExternalMember[]>([]);
  const [requests, setRequests] = useState<AccessRequest[]>([]);
  const [loading, setLoading] = useState(false);
  const [roleFilter, setRoleFilter] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const data = await fetchExternalMembers(teamId, { accessToken, limit: 200, role: roleFilter || undefined });
      setMembers(data.members);
      setRequests(data.access_requests);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [teamId, accessToken, roleFilter]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="team-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <p className="team-console-eyebrow">External members</p>
          <h3>Member directory</h3>
        </div>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} style={{ padding: '8px 12px', borderRadius: 10, border: '1px solid rgba(15,23,42,0.1)', fontSize: 13 }}>
            <option value="">All roles</option>
            <option value="basic">Basic</option>
            <option value="beta_user">Beta</option>
            <option value="premium">Premium</option>
            <option value="member">Member</option>
            <option value="trial">Trial</option>
          </select>
          <span className="team-console-badge" style={{ background: 'rgba(15,98,254,0.1)', color: '#0f62fe' }}>
            <Users size={12} />
            {members.length} members
          </span>
        </div>
      </div>

      <div className="team-console-card" style={{ padding: 0, overflow: 'hidden' }}>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ color: '#5f6b7a', textAlign: 'left', borderBottom: '1px solid rgba(15,23,42,0.08)', background: '#f7f9fc' }}>
                <th style={{ padding: '10px 14px' }}>Email</th>
                <th style={{ padding: '10px 14px' }}>Role</th>
                <th style={{ padding: '10px 14px' }}>Granted by</th>
                <th style={{ padding: '10px 14px' }}>Expires</th>
                <th style={{ padding: '10px 14px' }}>Status</th>
              </tr>
            </thead>
            <tbody>
              {members.map((m) => (
                <tr key={m.id} style={{ borderBottom: '1px solid rgba(15,23,42,0.04)' }}>
                  <td style={{ padding: '8px 14px', fontWeight: 600 }}>{m.email}</td>
                  <td style={{ padding: '8px 14px' }}>
                    <RoleBadge role={m.role} />
                  </td>
                  <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12 }}>{m.granted_by_email}</td>
                  <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12, whiteSpace: 'nowrap' }}>
                    {m.expires_at ? new Date(m.expires_at).toLocaleDateString() : 'Never'}
                  </td>
                  <td style={{ padding: '8px 14px' }}>
                    <span style={{ fontSize: 11, fontWeight: 800, color: m.revoked_at ? '#dc2626' : '#059669', background: (m.revoked_at ? '#dc2626' : '#059669') + '14', padding: '2px 10px', borderRadius: 999 }}>
                      {m.revoked_at ? 'Revoked' : 'Active'}
                    </span>
                  </td>
                </tr>
              ))}
              {members.length === 0 && !loading && (
                <tr><td colSpan={5} style={{ padding: 24, textAlign: 'center', color: '#94a3b8' }}>No members found.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Access requests */}
      {requests.length > 0 && (
        <div className="team-console-card">
          <div className="team-console-section-heading">
            <div>
              <p className="team-console-eyebrow">Beta signups</p>
              <h3>Access requests</h3>
            </div>
          </div>
          <div style={{ display: 'grid', gap: 8 }}>
            {requests.map((r) => (
              <div key={r.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 0', borderBottom: '1px solid rgba(15,23,42,0.04)' }}>
                <div style={{ display: 'grid', gap: 2 }}>
                  <span style={{ fontWeight: 600, fontSize: 13 }}>{r.requester_email}</span>
                  <span style={{ color: '#94a3b8', fontSize: 12 }}>{r.name} · {r.company} · {r.interest}</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  <StatusBadge status={r.status} />
                  <span style={{ color: '#94a3b8', fontSize: 12, whiteSpace: 'nowrap' }}>{new Date(r.created_at).toLocaleDateString()}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function RoleBadge({ role }: { role: string }) {
  const colors: Record<string, string> = {
    basic: '#64748b',
    beta_user: '#0f62fe',
    premium: '#7c3aed',
    member: '#059669',
    trial: '#d97706',
  };
  const color = colors[role] || '#64748b';
  return (
    <span style={{ fontSize: 11, fontWeight: 800, color, background: color + '14', padding: '2px 10px', borderRadius: 999, textTransform: 'capitalize' }}>
      {role.replace('_', ' ')}
    </span>
  );
}

function StatusBadge({ status }: { status: string }) {
  const color = status === 'open' ? '#d97706' : '#059669';
  return (
    <span style={{ fontSize: 11, fontWeight: 800, color, background: color + '14', padding: '2px 10px', borderRadius: 999, textTransform: 'capitalize' }}>
      {status}
    </span>
  );
}
