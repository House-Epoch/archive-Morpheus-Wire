import { useCallback, useEffect, useState } from 'react';
import { ShieldCheck, UserPlus, Plus } from 'lucide-react';
import { fetchStaff, addMember, type StaffMember, type StaffAuditEntry } from '../../lib/adminConsoleApi';

const STAFF_ROLE_OPTIONS = [
  { value: 'admin', label: 'Admin' },
  { value: 'promoter', label: 'Promoter' },
];

const SUPER_ADMIN_ROLE_OPTIONS = [
  { value: 'super_admin', label: 'Super admin' },
  { value: 'admin', label: 'Admin' },
  { value: 'promoter', label: 'Promoter' },
];

const PERMISSION_OPTIONS = [
  { id: 'view_directory', label: 'Project hub' },
  { id: 'view_beta_news', label: 'Beta access and news' },
  { id: 'manage_members', label: 'Manage members' },
  { id: 'front_house', label: 'Front house' },
  { id: 'manage_projects', label: 'Manage projects' },
  { id: 'review_requests', label: 'Review requests' },
  { id: 'advertising_trials', label: 'Advertising trials' },
];

export function StaffTab({ teamId, accessToken, isSuperAdmin }: { teamId: string; accessToken: string; isSuperAdmin?: boolean }) {
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [audit, setAudit] = useState<StaffAuditEntry[]>([]);
  const [loading, setLoading] = useState(false);

  const [showAddForm, setShowAddForm] = useState(false);
  const [addEmail, setAddEmail] = useState('');
  const [addRole, setAddRole] = useState('admin');
  const [addPermissions, setAddPermissions] = useState<string[]>([]);
  const [addNote, setAddNote] = useState('');
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchStaff(teamId, { accessToken, limit: 200 });
      setStaff(data.staff);
      setAudit(data.audit_log);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId]);

  useEffect(() => {
    load();
  }, [load]);

  const roleOptions = isSuperAdmin ? SUPER_ADMIN_ROLE_OPTIONS : STAFF_ROLE_OPTIONS;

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
    setAddError(null);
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
      setAddRole('admin');
      setAddPermissions([]);
      setAddNote('');
      setShowAddForm(false);
      await load();
    } catch (err) {
      setAddError((err as Error)?.message || 'Unable to add staff member.');
    } finally {
      setAdding(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <p className="admin-console-eyebrow">Internal team</p>
          <h3>Staff roster</h3>
        </div>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <span className="admin-console-badge" style={{ background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: 'var(--accent, #65d3ff)' }}>
            <ShieldCheck size={12} />
            {staff.length} staff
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
            Add Staff
          </button>
        </div>
      </div>

      {showAddForm && (
        <section className="admin-console-card" style={{ marginBottom: 0 }}>
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">New staff entry</p>
              <h3>Add staff member</h3>
            </div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, maxWidth: 480 }}>
            {addError && (
              <div style={{ color: '#f87171', fontSize: 13, lineHeight: 1.4 }}>
                {addError}
              </div>
            )}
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
              {roleOptions.map((r) => (
                <option key={r.value} value={r.value}>{r.label}</option>
              ))}
            </select>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {PERMISSION_OPTIONS.map((perm) => (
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
                {adding ? 'Adding\u2026' : 'Add staff'}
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
                <th style={{ padding: '10px 14px' }}>Permissions</th>
                <th style={{ padding: '10px 14px' }}>Expires</th>
                <th style={{ padding: '10px 14px' }}>Granted by</th>
              </tr>
            </thead>
            <tbody>
              {staff.map((s) => (
                <tr key={s.id} style={{ borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                  <td style={{ padding: '8px 14px', fontWeight: 600 }}>{s.email}</td>
                  <td style={{ padding: '8px 14px' }}>
                    <RoleBadge role={s.role} />
                  </td>
                  <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>
                    {(s.permissions || []).join(', ') || '\u2014'}
                  </td>
                  <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12, whiteSpace: 'nowrap' }}>
                    {s.expires_at ? new Date(s.expires_at).toLocaleDateString() : 'Never'}
                  </td>
                  <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{s.granted_by_email}</td>
                </tr>
              ))}
              {staff.length === 0 && !loading && (
                <tr><td colSpan={5} style={{ padding: 24, textAlign: 'center', color: 'var(--text-secondary, #a4b5c8)' }}>No staff found.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Audit log */}
      <div className="admin-console-card">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Audit trail</p>
            <h3>Permission changes</h3>
          </div>
        </div>
        {audit.length > 0 ? (
          <div style={{ display: 'grid', gap: 8 }}>
            {audit.slice(0, 20).map((a) => (
              <div key={a.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', fontSize: 12 }}>
                <div style={{ display: 'grid', gap: 2 }}>
                  <span style={{ fontWeight: 500 }}>{a.actor_email} <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{'\u2192'}</span> {a.action}</span>
                  <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{a.resource_type} {a.resource_id ? a.resource_id.slice(0, 16) + '\u2026' : ''}</span>
                </div>
                <span style={{ color: 'var(--text-secondary, #a4b5c8)', whiteSpace: 'nowrap' }}>{new Date(a.created_at).toLocaleString()}</span>
              </div>
            ))}
          </div>
        ) : (
          <p style={{ color: 'var(--text-secondary, #a4b5c8)', fontSize: 13 }}>No audit entries.</p>
        )}
      </div>
    </div>
  );
}

function RoleBadge({ role }: { role: string }) {
  const color = role === 'super_admin' ? '#a78bfa' : role === 'admin' ? '#65d3ff' : '#34d399';
  const bg = color + '14';
  return (
    <span style={{ fontSize: 11, fontWeight: 800, color, background: bg, padding: '2px 10px', borderRadius: 999, textTransform: 'capitalize' }}>
      {role.replace('_', ' ')}
    </span>
  );
}
