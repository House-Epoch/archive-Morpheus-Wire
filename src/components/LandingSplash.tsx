import { formatRoleLabel } from '../permissions';
import type { ViewerState } from '../types';

interface LandingSplashProps {
  projectCount: number;
  viewer: ViewerState;
}

export function LandingSplash({ projectCount, viewer }: LandingSplashProps) {
  return (
    <section className="home-splash">
      <div className="home-splash-background">
        <img src="/hero-lighthouse.jpg" alt="Morpheuse Wire splash" />
      </div>
      <div className="home-splash-vignette" />
      <div className="home-splash-copy">
        <span className="hero-eyebrow">Morpheuse Wire</span>
        <h1 className="home-splash-title">Build the access layer before the first project handoff.</h1>
        <p className="home-splash-subtitle">
          Loading your project directory, recent work, and granted internal controls for {projectCount}{' '}
          published project{projectCount === 1 ? '' : 's'}.
        </p>
        <span className="role-pill landing-splash-role">{formatRoleLabel(viewer.role)}</span>
        <div className="home-splash-progress" aria-hidden="true">
          <span className="home-splash-progress-bar" />
        </div>
      </div>
    </section>
  );
}
