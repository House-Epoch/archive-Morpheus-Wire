import { useEffect, useState } from 'react';
import { AnimatedLogo } from './MorpheusLogo';

// The launch window Electron opens before the studio has loaded: the animated ribbon, the
// wordmark, and a line that says what is happening. Fonts are local so it paints offline.
const STEPS = ['Waking the studio', 'Loading the engine', 'Opening your projects'];

export function LaunchSplash() {
  const [step, setStep] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 1100);
    return () => window.clearInterval(timer);
  }, []);
  const version = new URLSearchParams(window.location.search).get('v');
  return (
    <main className="mw-splash" role="status" aria-label="Morpheus Wire is starting">
      <div className="mw-splash-glow" aria-hidden="true" />
      <div className="mw-splash-mark"><AnimatedLogo size={184} density="high" strokeMul={1.25} /></div>
      <h1 className="mw-splash-name">
        <span>MORPHEUS</span>
        <em>WIRE</em>
      </h1>
      <p className="mw-splash-step" key={step}>{STEPS[step]}…</p>
      <div className="mw-splash-bar" aria-hidden="true"><span /></div>
      <footer className="mw-splash-foot">{version ? `Experimental · v${version}` : 'Experimental build'}</footer>
    </main>
  );
}
