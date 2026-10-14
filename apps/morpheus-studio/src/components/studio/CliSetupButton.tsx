import { useEffect, useState } from 'react';
import { Download, LogIn, RefreshCw } from 'lucide-react';

type Recipes = Awaited<ReturnType<ElectronAPI['cliSetupRecipes']>>;
const FALLBACK_RECIPES = {
  claude: { label: 'Claude Code', canInstall: true, canUpdate: true, canLogin: true, canToken: true },
  codex: { label: 'Codex', canInstall: true, canUpdate: true, canLogin: true, canToken: false },
  agy: { label: 'Gemini CLI (Antigravity)', canInstall: true, canUpdate: true, canLogin: true, canToken: false },
  grok: { label: 'Grok CLI', canInstall: true, canUpdate: true, canLogin: true, canToken: false },
  kimi: { label: 'Kimi Code', canInstall: true, canUpdate: true, canLogin: true, canToken: false },
  higgsfield: { label: 'Higgsfield CLI', canInstall: true, canUpdate: true, canLogin: true, canToken: false },
} as Recipes;
let recipesCache: Promise<Recipes> | null = null;
function loadRecipes(): Promise<Recipes> {
  if (!recipesCache) {
    const request = window.electronAPI?.cliSetupRecipes?.();
    recipesCache = request
      ? request.catch(() => { recipesCache = null; return FALLBACK_RECIPES; })
      : Promise.resolve(FALLBACK_RECIPES);
  }
  return recipesCache;
}

/**
 * One click: install (or update) the CLI with its vendor's own command, then
 * start its browser sign-in. Runs in a terminal window the person can see.
 */
export function CliSetupButton({ id, installed, signedIn, onDone, compact = false }: {
  id: string;
  installed: boolean;
  signedIn?: boolean | null;
  onDone?: () => void;
  compact?: boolean;
}) {
  const [recipes, setRecipes] = useState<Recipes | null>(null);
  const [running, setRunning] = useState<null | 'install' | 'update' | 'login'>(null);
  const [result, setResult] = useState<string | null>(null);
  useEffect(() => { void loadRecipes().then(setRecipes); }, []);
  const recipe = recipes?.[id] ?? FALLBACK_RECIPES[id];
  if (!recipe || !window.electronAPI?.runCliSetup) return null;

  const run = async (step: 'install' | 'update' | 'login') => {
    setRunning(step);
    setResult(null);
    try {
      const outcome = await window.electronAPI!.runCliSetup(id, step);
      setResult(outcome.timedOut ? 'Still running in the terminal window.' : outcome.ok ? 'Done — rechecking.' : 'The terminal reported a problem. Check that window.');
    } catch (error) {
      setResult(error instanceof Error ? error.message : String(error));
    } finally {
      setRunning(null);
      onDone?.();
    }
  };

  const needsSignInOnly = installed && signedIn === false && recipe.canLogin;
  const primary: { step: 'install' | 'update' | 'login'; label: string; icon: typeof Download } | null = !installed
    ? (recipe.canInstall ? { step: 'install', label: 'Install & sign in', icon: Download } : null)
    : needsSignInOnly
      ? { step: 'login', label: 'Connect & sign in', icon: LogIn }
      : (recipe.canUpdate ? { step: 'update', label: 'Update & sign in', icon: RefreshCw } : null);

  return (
    <span className={`studio-setup${compact ? ' is-compact' : ''}`} data-testid={`cli-setup-${id}`}>
      {running ? (
        <span className="studio-setup-running" role="status"><span className="studio-spinner is-sm" aria-hidden="true" />Finish in your browser…</span>
      ) : (
        <>
          {primary ? (
            <button type="button" className="studio-btn-primary" onClick={() => void run(primary.step)}>
              <primary.icon size={14} aria-hidden="true" />{primary.label}
            </button>
          ) : !installed ? <span className="studio-faint studio-setup-note">Install it from its vendor, then Rescan</span> : null}
          {installed && needsSignInOnly && recipe.canUpdate ? (
            <button type="button" className="studio-btn-ghost" onClick={() => void run('update')}><RefreshCw size={14} aria-hidden="true" />Update</button>
          ) : installed && !needsSignInOnly && recipe.canLogin ? (
            <button type="button" className="studio-btn-ghost" onClick={() => void run('login')}><LogIn size={14} aria-hidden="true" />Sign in</button>
          ) : null}
        </>
      )}
      {result ? <small className="studio-setup-result" role="status">{result}</small> : null}
    </span>
  );
}
