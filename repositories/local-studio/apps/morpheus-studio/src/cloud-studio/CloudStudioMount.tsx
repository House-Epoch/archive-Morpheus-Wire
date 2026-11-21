import { useCallback, useEffect, useRef, useState } from 'react';
import { studio } from './studio/api';
import { landingHash, pickProject, routeProject } from './studio/landing';
import { StudioPage } from './studio/StudioPage';
import './styles.css';
import './local-overrides.css';

/** The local operator runs on this machine and ignores the token; StudioPage only needs a non-empty one. */
export const LOCAL_STUDIO_TOKEN = 'local';

/** The Studio hash route (#/studio, #/studio/<project_id>), read the same way the cloud App reads it. */
function useStudioRoute() {
  // Local: a direct or reloaded room URL for a project that exists here is a pick (cloud sends it to the shelf).
  const verifying = useRef(0);
  const read = (): string => {
    const hash = landingHash(window.location.hash);
    if (hash !== window.location.hash) {
      const id = routeProject(window.location.hash.replace(/^#\/?/, '').split('?')[0]);
      if (id) {
        const ticket = ++verifying.current;
        studio(LOCAL_STUDIO_TOKEN, '/projects/' + encodeURIComponent(id)).then(() => {
          if (ticket === verifying.current) { pickProject(id); setRoute(read()); }
        }).catch(() => {
          if (ticket === verifying.current) history.replaceState(null, '', window.location.pathname + window.location.search + hash);
          if (ticket === verifying.current) setRoute(hash.replace(/^#\/?/, ''));
        });
        return 'studio'; // shelf shows only until the project is confirmed
      }
      history.replaceState(null, '', window.location.pathname + window.location.search + hash);
    }
    return hash.replace(/^#\/?/, '');
  };
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const onHash = () => setRoute(read());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  const go = useCallback((to: string) => { window.location.hash = to ? `/${to}` : '/studio'; }, []);
  return [route, go] as const;
}

/** The cloud Studio, as-is, filling the area under the local top bar. */
export function CloudStudioMount() {
  const [route, go] = useStudioRoute();
  const page = route.split('?')[0];
  return (
    <div className="cloud-studio-root" data-testid="cloud-studio">
      <StudioPage token={LOCAL_STUDIO_TOKEN} project={routeProject(page)} onGo={go} />
    </div>
  );
}
