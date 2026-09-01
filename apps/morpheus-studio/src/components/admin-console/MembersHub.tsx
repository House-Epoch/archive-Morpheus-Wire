import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Info,
  Plus,
  RefreshCw,
  Shield,
  Trash2,
  UserPlus,
  X,
} from 'lucide-react';
import {
  addMember,
  fetchMembers,
  revokeMember,
  updateMember,
  listTeams,
  type MemberGrant,
  type TeamSummary,
} from '../../lib/adminConsoleApi';

interface MembersHubProps {
  accessToken: string | null;
  isSuperAdmin: boolean;
}

const ROLE_OPTIONS = [
  { value: 'super_admin', label: 'Super admin' },
  { value: 'admin', label: 'Admin' },
  { value: 'promoter', label: 'Promoter' },
  { value: 'premium', label: 'Premium' },
  { value: 'basic', label: 'Basic' },
  { value: 'member', label: 'Member' },
  { value: 'beta_user', label: 'Beta user' },
  { value: 'trial', label: 'Trial' },
];

const INTERNAL_ROLE_VALUES = new Set(['super_admin', 'admin', 'promoter']);

const PERMISSION_OPTIONS = [
  { id: 'view_directory', label: 'Project hub' },
  { id: 'view_beta_news', label: 'Beta access and news' },
  { id: 'manage_members', label: 'Manage members' },
  { id: 'front_house', label: 'Front house' },
  { id: 'manage_projects', label: 'Manage projects' },
  { id: 'review_requests', label: 'Review requests' },
  { id: 'advertising_trials', label: 'Advertising trials' },
];

const MEMBER_TIER_PERMISSION_IDS = new Set(['view_directory', 'view_beta_news']);

function roleColor(role: string): string {
  switch (role) {
    case 'super_admin': return '#f87171';
    case 'admin': return '#f59e0b';
    case 'promoter': return '#a855f7';
    case 'premium': return '#8b5cf6';
    case 'basic': return '#0ea5e9';
    case 'member': return '#22c55e';
    case 'beta_user': return '#14b8a6';
    case 'trial': return '#a4b5c8';
    default: return '#a4b5c8';
  }
}

function formatMemberDateTime(value: string | null | undefined, emptyLabel = 'No data'): string {
  if (!value) return emptyLabel;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Unknown';
  return date.toLocaleString([], {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

function formatMemberCurrency(value: number | null | undefined): string {
  const amount = Number(value || 0);
  const fractionDigits = amount > 0 && amount < 1 ? 4 : 2;
  return new Intl.NumberFormat(undefined, {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(amount);
}

export function MembersHub({ accessToken, isSuperAdmin }: MembersHubProps) {
  const [, setTeams] = useState<TeamSummary[]>([]);
  const [teamId, setTeamId] = useState<string | null>(null);
  const [members, setMembers] = useState<MemberGrant[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [roleFilter, setRoleFilter] = useState<string>('');

  const [showAddForm, setShowAddForm] = useState(false);
  const [addEmail, setAddEmail] = useState('');
  const [addRole, setAddRole] = useState('member');
  const [addNote, setAddNote] = useState('');
  const [addPermissions, setAddPermissions] = useState<string[]>([]);
  const [adding, setAdding] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editRole, setEditRole] = useState('');
  const [editPermissions, setEditPermissions] = useState<string[]>([]);
  const [editNote, setEditNote] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    (async () => {
      try {
        const list = await listTeams({ accessToken });
        if (cancelled) return;
        setTeams(list);
        if (list.length > 0) setTeamId(list[0].id);
      } catch (err) {
        if (!cancelled) setError((err as Error).message);
      }
    })();
    return () => { cancelled = true; };
  }, [accessToken]);

  const loadMembers = useCallback(async () => {
    if (!accessToken || !teamId) return;
    setLoading(true);
    setError(null);
    try {
      const result = await fetchMembers(teamId, {
        accessToken,
        limit: 200,
        role: roleFilter || undefined,
      });
      setMembers(result.members);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId, roleFilter]);

  useEffect(() => {
    if (teamId) void loadMembers();
  }, [teamId, loadMembers]);

  const handleAdd = useCallback(async () => {
    if (!accessToken || !teamId || !addEmail.trim()) return;
    // Normalize before write: trim + lowercase. The DB column is citext
    // so casing doesn't break the join, but consistent storage helps the
    // Members hub display + audit trails. Live audit caught a real
    // operator typo ('ashleyrico333@gmail.comi') that we couldn't have
    // detected here, so layer in a confirm() prompt that reads the
    // email + role back. Catches the most common slip — finger-fumble
    // on a domain extension or an extra letter — before it lands.
    const normalizedEmail = addEmail.trim().toLowerCase();
    const proceed =
      typeof window === 'undefined' ||
      window.confirm(
        `Grant ${addRole.toUpperCase()} access to:\n\n  ${normalizedEmail}\n\nLooks correct?`,
      );
    if (!proceed) return;
    setAdding(true);
    try {
      await addMember(teamId, {
        email: normalizedEmail,
        role: addRole,
        permissions: addPermissions.length > 0 ? addPermissions : undefined,
        note: addNote.trim() || undefined,
      }, { accessToken });
      setAddEmail('');
      setAddNote('');
      setAddPermissions([]);
      setShowAddForm(false);
      await loadMembers();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setAdding(false);
    }
  }, [accessToken, teamId, addEmail, addRole, addNote, addPermissions, loadMembers]);

  const handleUpdate = useCallback(async (grantId: string) => {
    if (!accessToken || !teamId) return;
    setSaving(true);
    try {
      await updateMember(teamId, grantId, {
        role: editRole,
        permissions: editPermissions,
        note: editNote || undefined,
      }, { accessToken });
      setEditingId(null);
      await loadMembers();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }, [accessToken, teamId, editRole, editPermissions, editNote, loadMembers]);

  const handleRevoke = useCallback(async (grantId: string) => {
    if (!accessToken || !teamId) return;
    try {
      await revokeMember(teamId, grantId, { accessToken });
      await loadMembers();
    } catch (err) {
      setError((err as Error).message);
    }
  }, [accessToken, teamId, loadMembers]);

  const startEdit = (member: MemberGrant) => {
    setEditingId(member.id);
    setEditRole(member.role);
    setEditPermissions(member.permissions);
    setEditNote(member.note || '');
  };

  const togglePermission = (perms: string[], perm: string, setter: (p: string[]) => void) => {
    setter(perms.includes(perm) ? perms.filter((p) => p !== perm) : [...perms, perm]);
  };

  if (!accessToken) {
    return (
      <div className="admin-console-usage-empty">
        <Info size={20} />
        <p>Sign in to manage members.</p>
      </div>
    );
  }

  const activeMembers = members.filter((m) => !m.revoked_at);
  const revokedMembers = members.filter((m) => m.revoked_at);
  const assignableRoleOptions = isSuperAdmin
    ? ROLE_OPTIONS
    : ROLE_OPTIONS.filter((role) => !INTERNAL_ROLE_VALUES.has(role.value));
  const assignablePermissionOptions = isSuperAdmin
    ? PERMISSION_OPTIONS
    : PERMISSION_OPTIONS.filter((permission) => MEMBER_TIER_PERMISSION_IDS.has(permission.id));

  return (
    <div className="admin-console-usage-hub">
      <div className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Full-site access</p>
          <h3>Member Access Grants</h3>
          <p>
            Email-based access for morpheuswire.io. Admins assign member tiers and control panel permissions;
            super admins assign promoter/admin staff roles.
          </p>
        </div>
        <div className="admin-console-usage-header-controls">
          <select
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            style={{ padding: '6px 10px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
          >
            <option value="">All roles</option>
            {ROLE_OPTIONS.map((r) => (
              <option key={r.value} value={r.value}>{r.label}</option>
            ))}
          </select>
          <button
            className="admin-console-usage-refresh"
            onClick={loadMembers}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
          </button>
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
            Add member
          </button>
        </div>
      </div>

      {error && (
        <div className="admin-console-usage-error">
          <AlertTriangle size={16} />
          <span>{error}</span>
          <button onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={14} />
          </button>
        </div>
      )}

      {showAddForm && (
        <section className="admin-console-card" style={{ marginBottom: 16 }}>
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">New whitelist entry</p>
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
              {assignableRoleOptions.map((r) => (
                <option key={r.value} value={r.value}>{r.label}</option>
              ))}
            </select>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {assignablePermissionOptions.map((perm) => (
                <label key={perm.id} style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12 }}>
                  <input
                    type="checkbox"
                    checked={addPermissions.includes(perm.id)}
                    onChange={() => togglePermission(addPermissions, perm.id, setAddPermissions)}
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
                {adding ? 'Adding…' : 'Add grant'}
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

      <section className="admin-console-card">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Active grants</p>
            <h3>
              {loading
                ? 'Loading members…'
                : `${activeMembers.length} whitelisted member${activeMembers.length !== 1 ? 's' : ''}`}
            </h3>
          </div>
        </div>
        {activeMembers.length === 0 && !loading ? (
          <div className="admin-console-usage-empty">
            <Shield size={20} />
            <p>No active grants found. Add a member to whitelist their email.</p>
          </div>
        ) : (
          <div className="admin-console-permission-table">
            {activeMembers.map((member) => {
              const canModifyGrant = isSuperAdmin || !INTERNAL_ROLE_VALUES.has(member.role);
              return (
              <div className="admin-console-permission-row" key={member.id}>
                {editingId === member.id ? (
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8 }}>
                      <strong>{member.email}</strong>
                      <select
                        value={editRole}
                        onChange={(e) => setEditRole(e.target.value)}
                        style={{ padding: '4px 8px', borderRadius: 4, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 12 }}
                      >
                        {assignableRoleOptions.map((r) => (
                          <option key={r.value} value={r.value}>{r.label}</option>
                        ))}
                      </select>
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 8 }}>
                      {assignablePermissionOptions.map((perm) => (
                        <label key={perm.id} style={{ display: 'flex', alignItems: 'center', gap: 3, fontSize: 11 }}>
                          <input
                            type="checkbox"
                            checked={editPermissions.includes(perm.id)}
                            onChange={() => togglePermission(editPermissions, perm.id, setEditPermissions)}
                          />
                          {perm.label}
                        </label>
                      ))}
                    </div>
                    <input
                      type="text"
                      placeholder="Note"
                      value={editNote}
                      onChange={(e) => setEditNote(e.target.value)}
                      style={{ padding: '4px 8px', borderRadius: 4, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 12, width: '100%', marginBottom: 8 }}
                    />
                    <div style={{ display: 'flex', gap: 6 }}>
                      <button
                        onClick={() => handleUpdate(member.id)}
                        disabled={saving}
                        style={{
                          padding: '6px 12px', borderRadius: 6, border: 'none',
                          background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: '#fff', fontSize: 12, cursor: 'pointer',
                        }}
                      >
                        {saving ? 'Saving…' : 'Save'}
                      </button>
                      <button
                        onClick={() => setEditingId(null)}
                        style={{
                          padding: '6px 12px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                          background: 'transparent', fontSize: 12, cursor: 'pointer',
                        }}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="admin-console-member-summary">
                      <strong>{member.email}</strong>
                      <span className="block text-sm text-gray-500">
                        Granted by {member.granted_by_email} · {new Date(member.created_at).toLocaleDateString()}
                        {member.expires_at && (
                          <> · Expires {new Date(member.expires_at).toLocaleDateString()}</>
                        )}
                      </span>
                      {member.note && (
                        <span className="block text-xs text-gray-400" style={{ marginTop: 2 }}>{member.note}</span>
                      )}
                      {member.permissions.length > 0 && (
                        <div style={{ display: 'flex', gap: 4, marginTop: 4, flexWrap: 'wrap' }}>
                          {member.permissions.map((p) => (
                            <span key={p} style={{
                              fontSize: 10, padding: '1px 6px', borderRadius: 4,
                              background: 'rgba(255,255,255,0.05)', color: 'var(--text-secondary, #a4b5c8)',
                            }}>
                              {p.replace(/_/g, ' ')}
                            </span>
                          ))}
                        </div>
                      )}
                      <div className="admin-console-member-metrics">
                        <span className="admin-console-member-metric">
                          <b>Last activity</b>
                          <em>{formatMemberDateTime(member.last_activity_at, 'No activity')}</em>
                        </span>
                        <span className="admin-console-member-metric">
                          <b>Last sign in</b>
                          <em>{formatMemberDateTime(member.last_sign_in_at, 'No sign-in')}</em>
                        </span>
                        <span className="admin-console-member-metric">
                          <b>Total spent</b>
                          <em>{formatMemberCurrency(member.total_spent_usd)}</em>
                        </span>
                        <span className="admin-console-member-metric">
                          <b>Total cost</b>
                          <em>{formatMemberCurrency(member.total_cost_usd)}</em>
                        </span>
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                      <span
                        className="admin-console-badge is-enabled"
                        style={{ background: `${roleColor(member.role)}18`, color: roleColor(member.role) }}
                      >
                        {member.role.replace(/_/g, ' ')}
                      </span>
                      {canModifyGrant ? (
                        <>
                          <button
                            onClick={() => startEdit(member)}
                            title="Edit"
                            style={{
                              padding: '4px 8px', borderRadius: 4, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                              background: 'transparent', fontSize: 11, cursor: 'pointer',
                            }}
                          >
                            Edit
                          </button>
                          <button
                            onClick={() => handleRevoke(member.id)}
                            title="Revoke"
                            style={{
                              padding: '4px', borderRadius: 4, border: 'none',
                              background: 'rgba(239,68,68,0.1)', color: '#f87171', cursor: 'pointer',
                            }}
                          >
                            <Trash2 size={14} />
                          </button>
                        </>
                      ) : null}
                    </div>
                  </>
                )}
              </div>
              );
            })}
          </div>
        )}
      </section>

      {revokedMembers.length > 0 && (
        <section className="admin-console-card" style={{ marginTop: 16, opacity: 0.7 }}>
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Revoked</p>
              <h3>{revokedMembers.length} revoked grant{revokedMembers.length !== 1 ? 's' : ''}</h3>
            </div>
          </div>
          <div className="admin-console-permission-table">
            {revokedMembers.map((member) => (
              <div className="admin-console-permission-row" key={member.id}>
                <div>
                  <strong style={{ textDecoration: 'line-through' }}>{member.email}</strong>
                  <span className="block text-sm text-gray-500">
                    {member.role.replace(/_/g, ' ')} · Revoked {member.revoked_at ? new Date(member.revoked_at).toLocaleDateString() : ''}
                  </span>
                </div>
                <span className="admin-console-badge is-disabled">Revoked</span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
