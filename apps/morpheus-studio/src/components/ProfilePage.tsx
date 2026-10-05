import { useEffect, useRef, useState } from 'react';
import {
  ArrowLeft,
  AtSign,
  CheckCircle2,
  Copy,
  Cpu,
  Loader2,
  Mail,
  Save,
  Sparkles,
  Trash2,
  Upload,
  UserCircle,
} from 'lucide-react';
import type { AuthViewerState, PrivacyPreferences, UserProfile } from '../types/auth';
import {
  deleteAvatar,
  fetchPrivacyPreferences,
  fetchProfile,
  updatePrivacyPreferences,
  updateProfile,
  uploadAvatar,
} from '../lib/profileApi';
import { formatRoleLabel } from '../lib/permissions';

const AVATAR_MAX_BYTES = 5 * 1024 * 1024;
const AVATAR_ACCEPT = 'image/png,image/jpeg,image/webp,image/gif';

interface ProfilePageProps {
  viewer: AuthViewerState;
  supportEmail: string;
  initialProfile?: UserProfile | null;
  initialPrivacyPreferences?: PrivacyPreferences | null;
  onBack(): void;
}

export function ProfilePage({
  viewer,
  supportEmail,
  initialProfile = null,
  initialPrivacyPreferences = null,
  onBack,
}: ProfilePageProps) {
  const [profile, setProfile] = useState<UserProfile | null>(initialProfile);
  const [displayName, setDisplayName] = useState(initialProfile?.display_name || '');
  const [socialHandle, setSocialHandle] = useState(initialProfile?.social_handle || '');
  const [newsletter, setNewsletter] = useState(initialProfile?.newsletter_opt_in || false);
  const [phaseEmails, setPhaseEmails] = useState(
    initialProfile?.phase_complete_email_opt_in ?? true,
  );
  const [privacyPreferences, setPrivacyPreferences] = useState<PrivacyPreferences | null>(
    initialPrivacyPreferences,
  );
  const [dataShare, setDataShare] = useState(
    initialPrivacyPreferences?.submitDataForImprovement || false,
  );
  const [loading, setLoading] = useState(!initialProfile);
  const [loadFailed, setLoadFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const [avatarUploading, setAvatarUploading] = useState(false);
  const [avatarError, setAvatarError] = useState<string | null>(null);
  const avatarInputRef = useRef<HTMLInputElement | null>(null);

  const [connectedApps, setConnectedApps] = useState<{
    claude: boolean;
    chatgpt: boolean;
    kimi: boolean;
  }>(() => {
    try {
      const raw = typeof window !== 'undefined' ? localStorage.getItem('morpheus.connected_ai_apps') : null;
      return raw ? JSON.parse(raw) : { claude: false, chatgpt: false, kimi: false };
    } catch {
      return { claude: false, chatgpt: false, kimi: false };
    }
  });
  const [copiedMcp, setCopiedMcp] = useState(false);

  const toggleConnectedApp = (key: 'claude' | 'chatgpt' | 'kimi') => {
    setConnectedApps((prev) => {
      const next = { ...prev, [key]: !prev[key] };
      try {
        if (typeof window !== 'undefined') {
          localStorage.setItem('morpheus.connected_ai_apps', JSON.stringify(next));
        }
      } catch {
        // best effort
      }
      return next;
    });
  };

  const copyMcpConfig = () => {
    const config = JSON.stringify(
      {
        mcpServers: {
          morpheus: {
            command: 'python',
            args: ['-m', 'mcp.morpheus_mcp_server'],
            env: {
              MORPHEUS_API_URL: typeof window !== 'undefined' ? window.location.origin : 'https://web-production-8fa2c.up.railway.app',
              MORPHEUS_ACCESS_TOKEN: '<YOUR_SESSION_TOKEN>',
            },
          },
        },
      },
      null,
      2,
    );
    if (typeof navigator !== 'undefined' && navigator.clipboard) {
      void navigator.clipboard.writeText(config);
      setCopiedMcp(true);
      setTimeout(() => setCopiedMcp(false), 3000);
    }
  };

  // Auto-expire the "Saved." toast. The old render-time Date.now() check
  // had no timer behind it, so the toast stuck around until an unrelated
  // re-render happened to occur.
  useEffect(() => {
    if (!savedAt) return;
    const timer = window.setTimeout(() => setSavedAt(null), 4000);
    return () => window.clearTimeout(timer);
  }, [savedAt]);

  const handleAvatarSelected = async (file: File | null) => {
    if (!file) return;
    setAvatarError(null);
    if (file.size > AVATAR_MAX_BYTES) {
      setAvatarError('Pick an image under 5 MB.');
      return;
    }
    setAvatarUploading(true);
    try {
      const next = await uploadAvatar(file);
      if (next) setProfile(next);
    } catch (error) {
      setAvatarError(error instanceof Error ? error.message : 'Could not upload avatar.');
    } finally {
      setAvatarUploading(false);
      if (avatarInputRef.current) avatarInputRef.current.value = '';
    }
  };

  const handleAvatarRemove = async () => {
    setAvatarError(null);
    setAvatarUploading(true);
    try {
      const next = await deleteAvatar();
      if (next) setProfile(next);
    } catch (error) {
      setAvatarError(error instanceof Error ? error.message : 'Could not remove avatar.');
    } finally {
      setAvatarUploading(false);
    }
  };

  useEffect(() => {
    if (initialProfile) return;
    const controller = new AbortController();
    let active = true;
    fetchProfile(controller.signal)
      .then((next) => {
        if (!active) return;
        if (!next) throw new Error('Profile unavailable');
        setProfile(next);
        setLoadFailed(false);
        setDisplayName(next.display_name || '');
        setSocialHandle(next.social_handle || '');
        setNewsletter(next.newsletter_opt_in);
        setPhaseEmails(next.phase_complete_email_opt_in ?? true);
      })
      .catch(() => {
        // Saving over a failed load would overwrite the user's real
        // stored values with the empty defaults — block Save instead.
        if (active) setLoadFailed(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [initialProfile]);

  useEffect(() => {
    if (initialPrivacyPreferences || viewer.role !== 'beta_user') return;
    const controller = new AbortController();
    let active = true;
    fetchPrivacyPreferences(controller.signal)
      .then((next) => {
        if (!active || !next) return;
        setPrivacyPreferences(next);
        setDataShare(next.submitDataForImprovement);
      })
      .catch(() => {
        // Optional capture fails closed; profile fields remain editable.
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [initialPrivacyPreferences, viewer.role]);

  const handleSave = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      const next = await updateProfile({
        display_name: displayName.trim(),
        social_handle: socialHandle.trim(),
        newsletter_opt_in: newsletter,
        phase_complete_email_opt_in: phaseEmails,
      });
      if (!next || (profile && next.user_id !== profile.user_id)) {
        throw new Error('Could not confirm your saved profile. Reload and try again.');
      }
      setProfile(next);
      if (
        privacyPreferences?.eligible
        && privacyPreferences.submitDataForImprovement !== dataShare
      ) {
        const updatedPrivacy = await updatePrivacyPreferences(dataShare, 'profile');
        setPrivacyPreferences(updatedPrivacy);
      }
      setSavedAt(Date.now());
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : 'Could not save profile.');
    } finally {
      setSaving(false);
    }
  };

  const initials = (displayName || viewer.email || '?')
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((segment) => segment[0]?.toUpperCase() ?? '')
    .join('');

  return (
    <main className="profile-shell">
      <header className="profile-header">
        <button type="button" className="profile-back" onClick={onBack}>
          <ArrowLeft size={16} />
          Back
        </button>
        <div className="profile-header-meta">
          <span className="profile-kicker">Account</span>
          <h1>Your profile</h1>
          <p>
            Profile details, avatar, opt-ins, and contact preferences.
          </p>
        </div>
      </header>

      <section className="profile-grid">
        <aside className="profile-identity-card glass-panel">
          <div className="profile-avatar">
            {profile?.avatar_url ? (
              <img src={profile.avatar_url} alt="Your avatar" />
            ) : (
              <span className="profile-avatar-initials" aria-hidden="true">
                {initials || <UserCircle size={48} />}
              </span>
            )}
            {avatarUploading ? (
              <span className="profile-avatar-uploading" aria-hidden="true">
                <Loader2 size={28} className="btn-spinner" />
              </span>
            ) : null}
          </div>

          <input
            ref={avatarInputRef}
            type="file"
            accept={AVATAR_ACCEPT}
            style={{ display: 'none' }}
            onChange={(event) => {
              const file = event.target.files?.[0] ?? null;
              void handleAvatarSelected(file);
            }}
          />
          <div className="profile-avatar-actions">
            <button
              type="button"
              className="profile-avatar-btn"
              onClick={() => avatarInputRef.current?.click()}
              disabled={avatarUploading}
            >
              <Upload size={12} />
              {profile?.avatar_url ? 'Change' : 'Upload'}
            </button>
            {profile?.avatar_url ? (
              <button
                type="button"
                className="profile-avatar-btn profile-avatar-btn-danger"
                onClick={() => void handleAvatarRemove()}
                disabled={avatarUploading}
              >
                <Trash2 size={12} />
                Remove
              </button>
            ) : null}
          </div>
          {avatarError ? (
            <span className="profile-avatar-error" role="alert">{avatarError}</span>
          ) : (
            <span className="profile-avatar-hint">PNG, JPG, WEBP or GIF. Up to 5 MB.</span>
          )}

          <strong className="profile-identity-name">
            {displayName || viewer.email}
          </strong>
          <span className="profile-identity-email">
            <Mail size={12} /> {viewer.email}
          </span>
          <span className="profile-identity-role">{formatRoleLabel(viewer.role)}</span>
          <a className="profile-identity-support" href={`mailto:${supportEmail}`}>
            Contact support
          </a>
        </aside>

        <div className="profile-form glass-panel">
          {loading ? (
            <div className="profile-loading">
              <Loader2 className="btn-spinner" size={16} />
              <span>Loading profile…</span>
            </div>
          ) : null}

          <fieldset className="profile-fieldset">
            <legend>Display</legend>
            <label className="profile-field">
              <span>Display name</span>
              <input
                type="text"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="What should we call you?"
                maxLength={120}
              />
            </label>
            <label className="profile-field">
              <span>
                <AtSign size={12} /> Social handle
              </span>
              <input
                type="text"
                value={socialHandle}
                onChange={(e) => setSocialHandle(e.target.value)}
                placeholder="@your-handle"
                maxLength={80}
              />
              <small>Shown on watermarks and share cards.</small>
            </label>
          </fieldset>

          <fieldset className="profile-fieldset">
            <legend>Permissions</legend>
            <label className="profile-toggle">
              <input
                type="checkbox"
                checked={newsletter}
                onChange={(e) => setNewsletter(e.target.checked)}
              />
              <span>
                <strong>Newsletter</strong>
                <em>What is new, about once a month.</em>
              </span>
            </label>
            <label className="profile-toggle">
              <input
                type="checkbox"
                checked={phaseEmails}
                onChange={(e) => setPhaseEmails(e.target.checked)}
              />
              <span>
                <strong>Phase completion emails</strong>
                <em>
                  Get an email when your project finishes a pipeline phase, so you can
                  come back and continue where it left off. Purchase receipts are always sent.
                </em>
              </span>
            </label>
            {viewer.role === 'beta_user' ? (
              <label className="profile-toggle">
                <input
                  type="checkbox"
                  checked={dataShare}
                  disabled={!privacyPreferences?.eligible}
                  onChange={(e) => setDataShare(e.target.checked)}
                />
                <span>
                  <strong>Share project data</strong>
                  <em>
                    Lets Morpheus Wire staff review the exact project prompts, provider inputs,
                    outputs, and quality artifacts from beta runs for up to
                    {' '}{privacyPreferences?.retentionDays ?? 7} days. Off by default; you can
                    turn it off at any time.
                  </em>
                </span>
              </label>
            ) : null}
          </fieldset>

          <fieldset className="profile-fieldset">
            <legend>
              <Cpu size={13} style={{ display: 'inline', marginRight: 6, verticalAlign: 'middle' }} />
              AI Engine &amp; Connected Subscriptions (BYO LLM · $0 Credit Cost)
            </legend>
            <p style={{ fontSize: 13, color: 'rgba(236, 242, 255, 0.7)', margin: 0, lineHeight: 1.5 }}>
              By default, Morpheus executes story atoms, scene outlines, and script beats via cloud-hosted{' '}
              <strong>xAI Grok 4.7</strong>, billed via account credits.
              Connect your personal subscription below to run LLM reasoning through your own accounts at{' '}
              <strong style={{ color: '#57f287' }}>$0 credit cost</strong>. All video and image rendering continues on Morpheus infrastructure.
            </p>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 12, marginTop: 4 }}>
              {/* Card 1: Default Grok */}
              <div style={{
                background: 'rgba(255, 255, 255, 0.03)',
                border: '1px solid rgba(255, 255, 255, 0.1)',
                borderRadius: 10,
                padding: '14px 16px',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                gap: 10,
              }}>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                    <strong style={{ fontSize: 14, color: '#fff', display: 'flex', alignItems: 'center', gap: 6 }}>
                      <Sparkles size={14} color="#ffd700" /> xAI Grok 4.7
                    </strong>
                    <span style={{ fontSize: 11, background: 'rgba(157, 231, 255, 0.15)', color: '#9de7ff', padding: '2px 8px', borderRadius: 12, fontWeight: 700 }}>
                      Morpheus Cloud
                    </span>
                  </div>
                  <p style={{ fontSize: 12, color: 'rgba(236, 242, 255, 0.6)', margin: 0, lineHeight: 1.4 }}>
                    Managed high-speed directing runtime. Billed per turn via project credits ($2/1M in, $6/1M out).
                  </p>
                </div>
                <div style={{ fontSize: 12, color: '#9de7ff', fontWeight: 600, display: 'flex', alignItems: 'center', gap: 4 }}>
                  <CheckCircle2 size={13} /> Active (Default fallback)
                </div>
              </div>

              {/* Card 2: Claude */}
              <div style={{
                background: connectedApps.claude ? 'rgba(87, 242, 135, 0.05)' : 'rgba(255, 255, 255, 0.03)',
                border: `1px solid ${connectedApps.claude ? 'rgba(87, 242, 135, 0.3)' : 'rgba(255, 255, 255, 0.1)'}`,
                borderRadius: 10,
                padding: '14px 16px',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                gap: 10,
              }}>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                    <strong style={{ fontSize: 14, color: '#fff', display: 'flex', alignItems: 'center', gap: 6 }}>
                      Claude 3.7 Sonnet
                    </strong>
                    <span style={{
                      fontSize: 11,
                      background: connectedApps.claude ? 'rgba(87, 242, 135, 0.2)' : 'rgba(255, 255, 255, 0.1)',
                      color: connectedApps.claude ? '#57f287' : 'rgba(236, 242, 255, 0.6)',
                      padding: '2px 8px',
                      borderRadius: 12,
                      fontWeight: 700,
                    }}>
                      {connectedApps.claude ? 'Connected ($0)' : 'BYO Subscription'}
                    </span>
                  </div>
                  <p style={{ fontSize: 12, color: 'rgba(236, 242, 255, 0.6)', margin: 0, lineHeight: 1.4 }}>
                    Route story atoms and dialogue via your personal Claude Pro/Team subscription over MCP.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => toggleConnectedApp('claude')}
                  style={{
                    padding: '6px 12px',
                    borderRadius: 6,
                    border: '1px solid rgba(255, 255, 255, 0.15)',
                    background: connectedApps.claude ? 'rgba(255, 75, 75, 0.2)' : 'rgba(255, 255, 255, 0.08)',
                    color: connectedApps.claude ? '#ff7b7b' : '#fff',
                    fontSize: 12,
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  {connectedApps.claude ? 'Disconnect' : 'Connect Claude Desktop'}
                </button>
              </div>

              {/* Card 3: ChatGPT */}
              <div style={{
                background: connectedApps.chatgpt ? 'rgba(87, 242, 135, 0.05)' : 'rgba(255, 255, 255, 0.03)',
                border: `1px solid ${connectedApps.chatgpt ? 'rgba(87, 242, 135, 0.3)' : 'rgba(255, 255, 255, 0.1)'}`,
                borderRadius: 10,
                padding: '14px 16px',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                gap: 10,
              }}>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                    <strong style={{ fontSize: 14, color: '#fff', display: 'flex', alignItems: 'center', gap: 6 }}>
                      ChatGPT (GPT-5.6 / 6)
                    </strong>
                    <span style={{
                      fontSize: 11,
                      background: connectedApps.chatgpt ? 'rgba(87, 242, 135, 0.2)' : 'rgba(255, 255, 255, 0.1)',
                      color: connectedApps.chatgpt ? '#57f287' : 'rgba(236, 242, 255, 0.6)',
                      padding: '2px 8px',
                      borderRadius: 12,
                      fontWeight: 700,
                    }}>
                      {connectedApps.chatgpt ? 'Connected ($0)' : 'BYO Subscription'}
                    </span>
                  </div>
                  <p style={{ fontSize: 12, color: 'rgba(236, 242, 255, 0.6)', margin: 0, lineHeight: 1.4 }}>
                    Use your personal ChatGPT Plus or Team subscription via standard OpenAI tools.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => toggleConnectedApp('chatgpt')}
                  style={{
                    padding: '6px 12px',
                    borderRadius: 6,
                    border: '1px solid rgba(255, 255, 255, 0.15)',
                    background: connectedApps.chatgpt ? 'rgba(255, 75, 75, 0.2)' : 'rgba(255, 255, 255, 0.08)',
                    color: connectedApps.chatgpt ? '#ff7b7b' : '#fff',
                    fontSize: 12,
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  {connectedApps.chatgpt ? 'Disconnect' : 'Connect ChatGPT'}
                </button>
              </div>

              {/* Card 4: Kimi */}
              <div style={{
                background: connectedApps.kimi ? 'rgba(87, 242, 135, 0.05)' : 'rgba(255, 255, 255, 0.03)',
                border: `1px solid ${connectedApps.kimi ? 'rgba(87, 242, 135, 0.3)' : 'rgba(255, 255, 255, 0.1)'}`,
                borderRadius: 10,
                padding: '14px 16px',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                gap: 10,
              }}>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                    <strong style={{ fontSize: 14, color: '#fff', display: 'flex', alignItems: 'center', gap: 6 }}>
                      Moonshot Kimi
                    </strong>
                    <span style={{
                      fontSize: 11,
                      background: connectedApps.kimi ? 'rgba(87, 242, 135, 0.2)' : 'rgba(255, 255, 255, 0.1)',
                      color: connectedApps.kimi ? '#57f287' : 'rgba(236, 242, 255, 0.6)',
                      padding: '2px 8px',
                      borderRadius: 12,
                      fontWeight: 700,
                    }}>
                      {connectedApps.kimi ? 'Connected ($0)' : 'BYO Subscription'}
                    </span>
                  </div>
                  <p style={{ fontSize: 12, color: 'rgba(236, 242, 255, 0.6)', margin: 0, lineHeight: 1.4 }}>
                    Long-context narrative analysis powered by Moonshot Kimi API/subscription.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => toggleConnectedApp('kimi')}
                  style={{
                    padding: '6px 12px',
                    borderRadius: 6,
                    border: '1px solid rgba(255, 255, 255, 0.15)',
                    background: connectedApps.kimi ? 'rgba(255, 75, 75, 0.2)' : 'rgba(255, 255, 255, 0.08)',
                    color: connectedApps.kimi ? '#ff7b7b' : '#fff',
                    fontSize: 12,
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  {connectedApps.kimi ? 'Disconnect' : 'Connect Kimi'}
                </button>
              </div>
            </div>

            {/* MCP Config Snippet Action */}
            <div style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              padding: '10px 14px',
              borderRadius: 8,
              background: 'rgba(255, 255, 255, 0.02)',
              border: '1px solid rgba(255, 255, 255, 0.08)',
              marginTop: 4,
            }}>
              <span style={{ fontSize: 12, color: 'rgba(236, 242, 255, 0.7)' }}>
                Using Claude Desktop or local MCP clients? Add Morpheus as a local server to drive story generation automatically.
              </span>
              <button
                type="button"
                onClick={copyMcpConfig}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '6px 12px',
                  borderRadius: 6,
                  border: '1px solid rgba(157, 231, 255, 0.3)',
                  background: 'rgba(157, 231, 255, 0.1)',
                  color: '#9de7ff',
                  fontSize: 12,
                  fontWeight: 600,
                  cursor: 'pointer',
                  whiteSpace: 'nowrap',
                }}
              >
                <Copy size={13} />
                {copiedMcp ? 'Config Copied!' : 'Copy MCP Config'}
              </button>
            </div>
          </fieldset>

          <div className="profile-actions">
            {loadFailed && !profile ? (
              <div className="profile-error" role="alert">
                Could not load your saved profile — saving is disabled so it is not overwritten. Reload to try again.
              </div>
            ) : null}
            {saveError ? <div className="profile-error" role="alert">{saveError}</div> : null}
            {!saveError && savedAt ? (
              <div className="profile-saved-toast" role="status">Saved.</div>
            ) : null}
            <button
              type="button"
              className="btn-accent"
              onClick={() => void handleSave()}
              disabled={saving || loading || (loadFailed && !profile)}
            >
              {saving ? (
                <>
                  <Loader2 size={14} className="btn-spinner" />
                  <span>Saving…</span>
                </>
              ) : (
                <>
                  <Save size={14} />
                  <span>Save profile</span>
                </>
              )}
            </button>
          </div>
        </div>
      </section>
    </main>
  );
}
