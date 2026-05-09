import { useEffect, useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { fetchStaff, type StaffMember, type StaffAuditEntry } from '../../lib/teamConsoleApi';

export function StaffTab({ teamId, accessToken }: { teamId: string; accessToken: string; isSuperAdmin?: boolean }) {
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [audit, setAudit] = useState<StaffAuditEntry[]>([]);
  const [loading, setLoading] = useState(false);

  const load = async () => {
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
  };

  useEffect(() => {
    load();
  }, [teamId, accessToken]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="team-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <p className="team-console-eyebrow">Internal team</p>
          <h3>Staff roster</h3>
        </div>
        <span className="team-console-badge" style={{ background: 'rgba(15,98,254,0.1)', color: '#0f62fe' }}>
          <ShieldCheck size={12} />
          {staff.length} staff
        </span>
      </div>

      <div className="team-console-card" style={{ padding: 0, overflow: 'hidden' }}>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ color: '#5f6b7a', textAlign: 'left', borderBottom: '1px solid rgba(15,23,42,0.08)', background: '#f7f9fc' }}>
                <th style={{ padding: '10px 14px' }}>Email</th>
                <th style={{ padding: '10px 14px' }}>Role</th>
                <th style={{ padding: '10px 14px' }}>Permissions</th>
                <th style={{ padding: '10px 14px' }}>Expires</th>
                <th style={{ padding: '10px 14px' }}>Granted by</th>
              </tr>
            </thead>
            <tbody>
              {staff.map((s) => (
                <tr key={s.id} style={{ borderBottom: '1px solid rgba(15,23,42,0.04)' }}>
                  <td style={{ padding: '8px 14px', fontWeight: 600 }}>{s.email}</td>
                  <td style={{ padding: '8px 14px' }}>
                    <RoleBadge role={s.role} />
                  </td>
                  <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12 }}>
                    {(s.permissions || []).join(', ') || '—'}
                  </td>
                  <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12, whiteSpace: 'nowrap' }}>
                    {s.expires_at ? new Date(s.expires_at).toLocaleDateString() : 'Never'}
                  </td>
                  <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12 }}>{s.granted_by_email}</td>
                </tr>
              ))}
              {staff.length === 0 && !loading && (
                <tr><td colSpan={5} style={{ padding: 24, textAlign: 'center', color: '#94a3b8' }}>No staff found.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Audit log */}
      <div className="team-console-card">
        <div className="team-console-section-heading">
          <div>
            <p className="team-console-eyebrow">Audit trail</p>
            <h3>Permission changes</h3>
          </div>
        </div>
        {audit.length > 0 ? (
          <div style={{ display: 'grid', gap: 8 }}>
            {audit.slice(0, 20).map((a) => (
              <div key={a.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid rgba(15,23,42,0.04)', fontSize: 12 }}>
                <div style={{ display: 'grid', gap: 2 }}>
                  <span style={{ fontWeight: 500 }}>{a.actor_email} <span style={{ color: '#94a3b8' }}>→</span> {a.action}</span>
                  <span style={{ color: '#94a3b8' }}>{a.resource_type} {a.resource_id ? a.resource_id.slice(0, 16) + '…' : ''}</span>
                </div>
                <span style={{ color: '#94a3b8', whiteSpace: 'nowrap' }}>{new Date(a.created_at).toLocaleString()}</span>
              </div>
            ))}
          </div>
        ) : (
          <p style={{ color: '#94a3b8', fontSize: 13 }}>No audit entries.</p>
        )}
      </div>
    </div>
  );
}

function RoleBadge({ role }: { role: string }) {
  const color = role === 'super_admin' ? '#7c3aed' : role === 'admin' ? '#0f62fe' : '#059669';
  const bg = color + '14';
  return (
    <span style={{ fontSize: 11, fontWeight: 800, color, background: bg, padding: '2px 10px', borderRadius: 999, textTransform: 'capitalize' }}>
      {role.replace('_', ' ')}
    </span>
  );
}
