interface LoginScreenProps {
  email: string;
  busy: boolean;
  message: string | null;
  onEmailChange(value: string): void;
  onSubmit(event: React.FormEvent<HTMLFormElement>): void;
}

export function LoginScreen({ email, busy, message, onEmailChange, onSubmit }: LoginScreenProps) {
  return (
    <section className="screen login-screen">
      <div className="screen-backdrop">
        <img src="/hero-lighthouse.jpg" alt="Morpheuse Wire background" />
      </div>
      <div className="screen-shell">
        <div className="hero-copy">
          <p className="eyebrow">Invite-only creative operations</p>
          <h1>Morpheuse Wire keeps project access on a hard whitelist.</h1>
          <p className="body-copy">
            Sign in with your work email. Approved members enter the project directory immediately.
            Everyone else lands in a locked review state with a request channel for admin follow-up.
          </p>
        </div>
        <form className="glass-card auth-card" onSubmit={onSubmit}>
          <label className="field">
            <span>Email address</span>
            <input
              autoComplete="email"
              placeholder="you@company.com"
              type="email"
              value={email}
              onChange={(event) => onEmailChange(event.target.value)}
            />
          </label>
          <button className="primary-button" disabled={busy} type="submit">
            {busy ? 'Sending sign-in link...' : 'Email me a secure sign-in link'}
          </button>
          <p className="meta-copy">
            Supabase Auth handles the email link delivery. Your access still depends on an active grant.
          </p>
          {message ? <p className="inline-message">{message}</p> : null}
        </form>
      </div>
    </section>
  );
}
