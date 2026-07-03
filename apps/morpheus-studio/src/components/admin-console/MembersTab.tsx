import { useCallback, useEffect, useState } from 'react';
import { Users, UserPlus, Plus, X, AlertTriangle } from 'lucide-react';
import { fetchExternalMembers, addMember, type ExternalMember, type AccessRequest } from '../../lib/adminConsoleApi';

const MEMBER_ROLE_OPTIONS = [
  { value: 'basic', label: 'Basic' },
  { value: 'beta_user', label: 'Beta user' },
  { value: 'premium', label: 'Premium' },
  { value: 'member', label: 'Member' },
  { value: 'trial', label: 'Trial' },
];

const MEMBER_PERMISSION_OPTIONS = [
  { id: 'view_directory', label: 'Project hub' },
  { id: 'view_beta_news', label: 'Beta access and news' },
];

export function MembersTab({ teamId, accessToken }: { teamId: string; accessToken: string; isSuperAdmin?: boolean }) {
  const [members, setMembers] = useState<ExternalMember[]>([]);
  const [requests, setRequests] = useState<AccessRequest[]>([]);
  const [loading, setLoading] = useState(false);
  const [roleFilter, setRoleFilter] = useState('');

  const [showAddForm, setShowAddForm] = useState(false);
  const [addEmail, setAddEmail] = useState('');
  const [addRole, setAddRole] = useState('member');
  const [addPermissions, setAddPermissions] = useState<string[]>([]);
  const [addNote, setAddNote] = useState('');
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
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
  }, [accessToken, roleFilter, teamId]);

  useEffect(() => {
    load();
  }, [load]);

  const togglePermission = (perm: string) => {
    setAddPermissions((prev) =>
      prev.includes(perm) ? prev.filter((p) => p !== perm) : [...prev, perm],
    );
  };

  const handleAdd = async () => {
    if (!addEmail.trim()) return;
    const normalizedEmail = addEmail.trim().toLowerCase();
    const proceed =
      typeof window === 'undefined' ||
      window.confirm(
        `Grant ${addRole.toUpperCase()} access to:\n\n  ${normalizedEmail}\n\nLooks correct?`,
      );
    if (!proceed) return;
    setAdding(true);
    setError(null);
    try {
      await addMember(
        teamId,
        {
          email: normalizedEmail,
          role: addRole,
          permissions: addPermissions.length > 0 ? addPermissions : undefined,
          note: addNote.trim() || undefined,
        },
        { accessToken },
      );
      setAddEmail('');
      setAddRole('member');
      setAddPermissions([]);
      setAddNote('');
      setShowAddForm(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setAdding(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <p className="admin-console-eyebrow">External members</p>
          <h3>Member directory</h3>
        </div>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} style={{ padding: '8px 12px', borderRadius: 10, border: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', fontSize: 13 }}>
            <option value="">All roles</option>
            <option value="basic">Basic</option>
            <option value="beta_user">Beta</option>
            <option value="premium">Premium</option>
            <option value="member">Member</option>
            <option value="trial">Trial</option>
          </select>
          <span className="admin-console-badge" style={{ background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: 'var(--accent, #65d3ff)' }}>
            <Users size={12} />
            {members.length} members
          </span>
          <button
            onClick={() => setShowAddForm(!showAddForm)}
            style={{
              display: 'flex', alignItems: 'center', gap: 6,
              padding: '8px 14px', borderRadius: 8, border: 'none',
              background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: '#fff', fontSize: 13,
              fontWeight: 600, cursor: 'pointer',
            }}
          >
            <UserPlus size={14} />
            Grant Access
          </button>
        </div>
      </div>

      {error && (
        <div className="admin-console-card" style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#f87171', fontSize: 13 }}>
          <AlertTriangle size={16} />
          <span style={{ flex: 1 }}>{error}</span>
          <button onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={14} />
          </button>
        </div>
      )}

      {showAddForm && (
        <section className="admin-console-card" style={{ marginBottom: 0 }}>
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">New member entry</p>
              <h3>Grant access by email</h3>
            </div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, maxWidth: 480 }}>
            <input
              type="email"
              placeholder="user@example.com"
              value={addEmail}
              onChange={(e) => setAddEmail(e.target.value)}
              style={{ padding: '8px 12px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
            />
            <select
              value={addRole}
              onChange={(e) => setAddRole(e.target.value)}
              style={{ padding: '8px 12px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
            >
              {MEMBER_ROLE_OPTIONS.map((r) => (
                <option key={r.value} value={r.value}>{r.label}</option>
              ))}
            </select>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {MEMBER_PERMISSION_OPTIONS.map((perm) => (
                <label key={perm.id} style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12 }}>
                  <input
                    type="checkbox"
                    checked={addPermissions.includes(perm.id)}
                    onChange={() => togglePermission(perm.id)}
                  />
                  {perm.label}
                </label>
              ))}
            </div>
            <input
              type="text"
              placeholder="Note (optional)"
              value={addNote}
              onChange={(e) => setAddNote(e.target.value)}
              style={{ padding: '8px 12px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
            />
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                onClick={handleAdd}
                disabled={adding || !addEmail.trim()}
                style={{
                  display: 'flex', alignItems: 'center', gap: 6,
                  padding: '8px 16px', borderRadius: 8, border: 'none',
                  background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: '#fff', fontSize: 13,
                  fontWeight: 600, cursor: 'pointer', opacity: adding ? 0.6 : 1,
                }}
              >
                <Plus size={14} />
                {adding ? 'Granting\u2026' : 'Grant access'}
              </button>
              <button
                onClick={() => setShowAddForm(false)}
                style={{
                  padding: '8px 16px', borderRadius: 8, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                  background: 'transparent', fontSize: 13, cursor: 'pointer',
                }}
              >
                Cancel
              </button>
            </div>
          </div>
        </section>
      )}

      <div className="admin-console-card" style={{ padding: 0, overflow: 'hidden' }}>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ color: 'var(--text-secondary, #a4b5c8)', textAlign: 'left', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))' }}>
                <th style={{ padding: '10px 14px' }}>Email</th>
                <th style={{ padding: '10px 14px' }}>Role</th>
                <th style={{ padding: '10px 14px' }}>Granted by</th>
                <th style={{ padding: '10px 14px' }}>Expires</th>
                <th style={{ padding: '10px 14px' }}>Status</th>
              </tr>
            </thead>
            <tbody>
              {members.map((m) => (
                <tr key={m.id} style={{ borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                  <td style={{ padding: '8px 14px', fontWeight: 600 }}>{m.email}</td>
                  <td style={{ padding: '8px 14px' }}>
                    <RoleBadge role={m.role} />
                  </td>
                  <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{m.granted_by_email}</td>
                  <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12, whiteSpace: 'nowrap' }}>
                    {m.expires_at ? new Date(m.expires_at).toLocaleDateString() : 'Never'}
                  </td>
                  <td style={{ padding: '8px 14px' }}>
                    <span style={{ fontSize: 11, fontWeight: 800, color: m.revoked_at ? '#f87171' : '#34d399', background: (m.revoked_at ? '#f87171' : '#34d399') + '14', padding: '2px 10px', borderRadius: 999 }}>
                      {m.revoked_at ? 'Revoked' : 'Active'}
                    </span>
                  </td>
                </tr>
              ))}
              {members.length === 0 && !loading && (
                <tr><td colSpan={5} style={{ padding: 24, textAlign: 'center', color: 'var(--text-secondary, #a4b5c8)' }}>No members found.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Access requests */}
      {requests.length > 0 && (
        <div className="admin-console-card">
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Beta signups</p>
              <h3>Access requests</h3>
            </div>
          </div>
          <div style={{ display: 'grid', gap: 8 }}>
            {requests.map((r) => (
              <div key={r.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 0', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                <div style={{ display: 'grid', gap: 2 }}>
                  <span style={{ fontWeight: 600, fontSize: 13 }}>{r.requester_email}</span>
                  <span style={{ color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{r.name} {'\u00b7'} {r.company} {'\u00b7'} {r.interest}</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  <StatusBadge status={r.status} />
                  <span style={{ color: 'var(--text-secondary, #a4b5c8)', fontSize: 12, whiteSpace: 'nowrap' }}>{new Date(r.created_at).toLocaleDateString()}</span>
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
    basic: 'var(--text-secondary, #a4b5c8)',
    beta_user: 'var(--accent, #65d3ff)',
    premium: '#a78bfa',
    member: '#34d399',
    trial: '#fbbf24',
  };
  const color = colors[role] || 'var(--text-secondary, #a4b5c8)';
  return (
    <span style={{ fontSize: 11, fontWeight: 800, color, background: color + '14', padding: '2px 10px', borderRadius: 999, textTransform: 'capitalize' }}>
      {role.replace('_', ' ')}
    </span>
  );
}

function StatusBadge({ status }: { status: string }) {
  const color = status === 'open' ? '#fbbf24' : '#34d399';
  return (
    <span style={{ fontSize: 11, fontWeight: 800, color, background: color + '14', padding: '2px 10px', borderRadius: 999, textTransform: 'capitalize' }}>
      {status}
    </span>
  );
}
