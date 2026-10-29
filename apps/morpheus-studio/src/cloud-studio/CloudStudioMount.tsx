import { useCallback, useEffect, useState } from 'react';
import { landingHash, routeProject } from './studio/landing';
import { StudioPage } from './studio/StudioPage';
import './styles.css';

/** The local operator runs on this machine and ignores the token; StudioPage only needs a non-empty one. */
export const LOCAL_STUDIO_TOKEN = 'local';

/** The Studio hash route (#/studio, #/studio/<project_id>), read the same way the cloud App reads it. */
function useStudioRoute() {
  const read = () => {
    // A project room opens only from a pick on this page; any other project address shows the shelf.
    const hash = landingHash(window.location.hash);
    if (hash !== window.location.hash) history.replaceState(null, '', window.location.pathname + window.location.search + hash);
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
