import {useState} from 'react';
import {ArrowLeft, ArrowUpRight, Check, LoaderCircle} from 'lucide-react';
import {supabase} from './client';

export function AuthPanel({recovery = false, onRecovered}: {recovery?: boolean; onRecovered?: () => void}) {
  const [step, setStep] = useState<'email'|'password'|'signup'|'reset'>(recovery ? 'password' : 'email');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError(''); setNotice('');
    if (step === 'email') {
      setBusy(true);
      try {
        const response = await fetch('/api/auth/email-check', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({email})});
        const body = await response.json().catch(()=>({}));
        setStep(body.next === 'signup' ? 'signup' : 'password');
      } catch {
        setStep('password');
      } finally {setBusy(false);}
      return;
    }
    setBusy(true);
    try {
      if (recovery) {
        const {error} = await supabase.auth.updateUser({password});
        if (error) throw error;
        setPassword(''); onRecovered?.();
      } else if (step === 'reset') {
        const {error} = await supabase.auth.resetPasswordForEmail(email, {redirectTo: window.location.origin + '/'});
        if (error) throw error;
        setNotice('If this address is registered, a recovery link will arrive in your inbox.');
      } else if (step === 'signup') {
        const {error, data} = await supabase.auth.signUp({email, password, options:{emailRedirectTo:window.location.origin + '/'}});
        if (error) throw error;
        if (!data.session) setNotice('Check your inbox to confirm your email, then return to sign in.');
      } else {
        const {error} = await supabase.auth.signInWithPassword({email, password});
        if (error) throw error;
      }
    } catch {
      setError(recovery ? 'Could not update your password. Open a fresh recovery link and try again.' : step === 'reset' ? 'Could not request recovery right now. Please try again shortly.' : 'Unable to continue. Check your details and email verification, then try again.');
    } finally {setBusy(false);}
  }
  function change(next: typeof step) {setStep(next); setPassword(''); setError(''); setNotice('');}
  return <main className="auth">
    <section className="auth-art">
      <div className="wordmark">M<span>W</span><small>MORPHEUS WIRE</small></div>
      <div className="orbit one"/><div className="orbit two"/>
      <div className="auth-copy"><p className="eyebrow">FROM THE FIRST WORD TO THE FINAL FRAME</p><h1>Every world starts<br/>with a story.</h1><p>A place for your ideas, your characters,<br/>and everything they become.</p></div>
      <footer>YOUR IMAGINATION. ONE CONNECTED STUDIO.</footer>
    </section>
    <section className="auth-form">
      <div className="mobile-brand">Morpheus Wire</div>
      <p className="eyebrow">WELCOME TO MORPHEUS WIRE</p>
      <h2>{recovery ? 'Choose a new password' : step === 'signup' ? 'Start your story.' : step === 'reset' ? 'Back to your account.' : 'Back to your world.'}</h2>
      <p className="muted">{recovery ? 'Use a strong password you haven’t used elsewhere.' : step === 'email' ? 'Enter your email to get started.' : step === 'reset' ? 'We’ll send a secure link to your email.' : step === 'signup' ? 'Create your personal creative workspace.' : 'Sign in to continue where you left off.'}</p>
      {error && <p role="alert" className="feedback error">{error}</p>}
      {notice && <p role="status" className="feedback"><Check size={16}/>{notice}</p>}
      <form onSubmit={submit}>
        {!recovery && <label>Email<input type="email" autoComplete="email" required readOnly={step === 'password'} value={email} onChange={e=>setEmail(e.target.value.trim())} placeholder="you@example.com"/></label>}
        {(recovery || step === 'password' || step === 'signup') && <label>{recovery ? 'New password' : 'Password'}<input type="password" minLength={step === 'signup' || recovery ? 12 : 1} maxLength={256} autoComplete={step === 'signup' || recovery ? 'new-password' : 'current-password'} required value={password} onChange={e=>setPassword(e.target.value)}/>{(step === 'signup' || recovery) && <small className="muted">At least 12 characters.</small>}</label>}
        <button className="primary wide" disabled={busy}>{busy && <LoaderCircle className="spin" size={18}/>} {recovery ? 'Save new password' : step === 'email' ? 'Continue' : step === 'reset' ? 'Send recovery link' : step === 'signup' ? 'Create account' : 'Sign in'}<ArrowUpRight size={18}/></button>
      </form>
      {!recovery && <div className="auth-actions">{step === 'password' && <button className="text-button" disabled={busy} onClick={()=>change('reset')}>Forgot password?</button>}<button className="text-button" disabled={busy} onClick={()=>change(step === 'signup' || step === 'reset' ? 'password' : 'signup')}>{step === 'signup' || step === 'reset' ? 'Back to sign in' : 'Create an account'}</button>{step !== 'email' && <button className="text-button" disabled={busy} onClick={()=>change('email')}><ArrowLeft size={14}/> Change email</button>}</div>}
      <p className="dev-note">Private development preview</p>
    </section>
  </main>;
}
