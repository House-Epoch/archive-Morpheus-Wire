import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, AtSign, Loader2, Mail, Save, Trash2, Upload, UserCircle } from 'lucide-react';
import type { AuthViewerState, UserProfile } from '../types/auth';
import { deleteAvatar, fetchProfile, updateProfile, uploadAvatar } from '../lib/profileApi';
import { formatRoleLabel } from '../lib/permissions';

const AVATAR_MAX_BYTES = 5 * 1024 * 1024;
const AVATAR_ACCEPT = 'image/png,image/jpeg,image/webp,image/gif';

interface ProfilePageProps {
  viewer: AuthViewerState;
  supportEmail: string;
  initialProfile?: UserProfile | null;
  onBack(): void;
}

export function ProfilePage({ viewer, supportEmail, initialProfile = null, onBack }: ProfilePageProps) {
  const [profile, setProfile] = useState<UserProfile | null>(initialProfile);
  const [displayName, setDisplayName] = useState(initialProfile?.display_name || '');
  const [socialHandle, setSocialHandle] = useState(initialProfile?.social_handle || '');
  const [newsletter, setNewsletter] = useState(initialProfile?.newsletter_opt_in || false);
  const [dataShare, setDataShare] = useState(initialProfile?.data_share_opt_in || false);
  const [loading, setLoading] = useState(!initialProfile);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const [avatarUploading, setAvatarUploading] = useState(false);
  const [avatarError, setAvatarError] = useState<string | null>(null);
  const avatarInputRef = useRef<HTMLInputElement | null>(null);

  const handleAvatarSelected = async (file: File | null) => {
    if (!file) return;
    setAvatarError(null);
    if (file.size > AVATAR_MAX_BYTES) {
      setAvatarError('Image must be 5 MB or smaller.');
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
        if (!active || !next) return;
        setProfile(next);
        setDisplayName(next.display_name || '');
        setSocialHandle(next.social_handle || '');
        setNewsletter(next.newsletter_opt_in);
        setDataShare(next.data_share_opt_in);
      })
      .catch(() => {
        // swallow — the form is still editable with empty defaults
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [initialProfile]);

  const handleSave = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      const next = await updateProfile({
        display_name: displayName.trim(),
        social_handle: socialHandle.trim(),
        newsletter_opt_in: newsletter,
        data_share_opt_in: dataShare,
      });
      if (next) setProfile(next);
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
            Profile details, opt-ins, and contact preferences. Avatar uploads ship in the
            next release.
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
                placeholder="How should we show you in the studio?"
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
              <small>Used on watermark + share cards.</small>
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
                <em>Product updates + roadmap notes. About one email per month.</em>
              </span>
            </label>
            <label className="profile-toggle">
              <input
                type="checkbox"
                checked={dataShare}
                onChange={(e) => setDataShare(e.target.checked)}
              />
              <span>
                <strong>Data share for improvements</strong>
                <em>
                  Lets the team review anonymized projects to improve pipeline quality. You
                  can opt out at any time.
                </em>
              </span>
            </label>
          </fieldset>

          <div className="profile-actions">
            {saveError ? <div className="profile-error" role="alert">{saveError}</div> : null}
            {!saveError && savedAt && Date.now() - savedAt < 4000 ? (
              <div className="profile-saved-toast" role="status">Saved.</div>
            ) : null}
            <button
              type="button"
              className="btn-accent"
              onClick={() => void handleSave()}
              disabled={saving}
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
