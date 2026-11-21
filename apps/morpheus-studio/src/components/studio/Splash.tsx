import { AnimatedLogo } from '../MorpheusLogo';

/** Launch splash: the original animated ribbon and a quiet loading line. */
export function Splash() {
  return (
    <div className="studio-splash" role="status" aria-label="Morpheus is starting" data-testid="studio-splash">
      <div className="studio-splash-mark"><AnimatedLogo size={260} density="high" strokeMul={1.2} /></div>
      <div className="studio-splash-bar" aria-hidden="true"><span /></div>
    </div>
  );
}
