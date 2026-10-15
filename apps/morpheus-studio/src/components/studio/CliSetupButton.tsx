import { useEffect, useState } from 'react';
import { Download, LogIn, RefreshCw } from 'lucide-react';

type Recipes = Awaited<ReturnType<ElectronAPI['cliSetupRecipes']>>;
const FALLBACK_RECIPES: Recipes = {
  claude: {
    label: 'Claude Code',
    installCommand: 'curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd',
    updateCommand: 'claude update',
    launchCommand: 'claude --dangerously-skip-permissions',
    loginCommand: 'claude auth login',
    canInstall: true,
    canUpdate: true,
    canLogin: true,
    canToken: true,
  },
  codex: {
    label: 'Codex',
    installCommand: 'npm install -g @openai/codex@latest',
    updateCommand: 'npm install -g @openai/codex@latest',
    launchCommand: 'codex --sandbox danger-full-access',
    loginCommand: 'codex login',
    canInstall: true,
    canUpdate: true,
    canLogin: true,
    canToken: false,
  },
  agy: {
    label: 'Gemini CLI (Antigravity)',
    installCommand: 'npm install -g @google/gemini-cli@latest',
    updateCommand: 'npm install -g @google/gemini-cli@latest',
    launchCommand: 'agy',
    loginCommand: 'agy',
    canInstall: true,
    canUpdate: true,
    canLogin: true,
    canToken: false,
  },
  grok: {
    label: 'Grok CLI',
    installCommand: 'powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "irm https://x.ai/cli/install.ps1 | iex"',
    updateCommand: 'grok update',
    launchCommand: 'grok',
    loginCommand: 'grok login --oauth',
    canInstall: true,
    canUpdate: true,
    canLogin: true,
    canToken: false,
    canPasteCode: true,
  },
  kimi: {
    label: 'Kimi Code',
    installCommand: 'where uv >nul 2>nul && uv tool install --upgrade kimi-cli || powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "irm https://code.kimi.com/install.ps1 | iex"',
    updateCommand: 'kimi upgrade -y',
    launchCommand: 'kimi --yolo',
    loginCommand: 'kimi login --region global',
    canInstall: true,
    canUpdate: true,
    canLogin: true,
    canToken: false,
  },
  higgsfield: {
    label: 'Higgsfield CLI',
    installCommand: 'npm install -g @higgsfield/cli@latest',
    updateCommand: 'npm install -g @higgsfield/cli@latest',
    launchCommand: 'higgsfield',
    loginCommand: 'higgsfield auth login',
    canInstall: true,
    canUpdate: true,
    canLogin: true,
    canToken: false,
  },
};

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
 * 1-click connector setup button: stores the persistent CLI install command
 * for native CMD, launches it in an invisible terminal orchestrating download/update
 * and browser page authentication.
 */
const RUNNING_LABEL = { install: 'Installing…', update: 'Updating…', login: 'Signing in…' } as const;

export function CliSetupButton({ id, installed, signedIn, onDone, onStatus, compact = false }: {
  id: string;
  installed: boolean;
  signedIn?: boolean | null;
  onDone?: () => void;
  /** Report progress and the outcome to the host row's text column instead of below the buttons. */
  onStatus?: (text: string | null) => void;
  compact?: boolean;
}) {
  const [recipes, setRecipes] = useState<Recipes | null>(null);
  const [running, setRunning] = useState<null | 'install' | 'update' | 'login'>(null);
  const [result, setResult] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [codeNote, setCodeNote] = useState<string | null>(null);

  useEffect(() => { void loadRecipes().then(setRecipes); }, []);
  const takesCode = Boolean(recipes?.[id]?.canPasteCode ?? FALLBACK_RECIPES[id]?.canPasteCode);
  useEffect(() => {
    const waiting = running === 'install' ? 'Installing in the background, then opening browser sign-in…'
      : takesCode ? 'Finish in the browser; if it shows a code, paste it here →' : 'Waiting for browser sign-in…';
    onStatus?.(running ? (codeNote ?? waiting) : result);
  }, [onStatus, running, result, takesCode, codeNote]);
  const recipe = recipes?.[id] ?? FALLBACK_RECIPES[id];
  if (!recipe || !window.electronAPI?.runCliSetup) return null;

  // The code goes straight into the hidden sign-in; the person never sees a terminal.
  const sendCode = async () => {
    try {
      await window.electronAPI!.sendCliSetupInput!(id, code);
      setCode('');
      setCodeNote('Code sent — finishing sign-in…');
    } catch (error) {
      setCodeNote(error instanceof Error ? error.message.replace(/^Error invoking remote method '[^']+': (Error: )?/, '') : String(error));
    }
  };

  const run = async (step: 'install' | 'update' | 'login') => {
    setRunning(step);
    setResult(null);
    setCode('');
    setCodeNote(null);
    try {
      const outcome = await window.electronAPI!.runCliSetup(id, step);
      // Only what was verified afterwards is reported: the binary on disk, then the CLI's own sign-in state.
      const log = outcome.logPath ? ` Log: ${outcome.logPath}` : '';
      if (outcome.timedOut) {
        setResult(`${outcome.message ?? 'Setup timed out.'}${log}`);
      } else if (outcome.installed === false) {
        setResult(`${outcome.message ?? 'Not installed.'}${log}`);
      } else if (outcome.signedIn === true) {
        setResult(`Installed at ${outcome.binaryPath} · signed in${outcome.authDetail ? ` (${outcome.authDetail})` : ''}.`);
      } else if (outcome.signedIn === false) {
        setResult(`Installed at ${outcome.binaryPath}, but not signed in yet — finish in the browser, or press Sign in again.${log}`);
      } else {
        setResult(`${outcome.message ?? 'Finished.'}${outcome.ok ? '' : log}`);
      }
    } catch (error) {
      setResult(error instanceof Error ? error.message : String(error));
    } finally {
      setRunning(null);
      onDone?.();
    }
  };

  const needsSignInOnly = installed && signedIn === false && Boolean(recipe.canLogin);
  const primary: { step: 'install' | 'update' | 'login'; label: string; icon: typeof Download; command?: string } | null = !installed
    ? (recipe.canInstall ? { step: 'install', label: 'Install & sign in', icon: Download, command: recipe.installCommand } : null)
    : needsSignInOnly
      ? { step: 'login', label: 'Connect & sign in', icon: LogIn, command: recipe.loginCommand || recipe.launchCommand }
      : (recipe.canUpdate ? { step: 'update', label: 'Update & sign in', icon: RefreshCw, command: recipe.updateCommand } : null);

  const secondary: { step: 'update' | 'login'; label: string; icon: typeof Download; command?: string } | null =
    installed && needsSignInOnly && recipe.canUpdate ? { step: 'update', label: 'Update', icon: RefreshCw, command: recipe.updateCommand }
      : installed && !needsSignInOnly && recipe.canLogin ? { step: 'login', label: 'Sign in', icon: LogIn, command: recipe.loginCommand }
        : null;

  const activeCommand = primary?.command || recipe.installCommand || '';

  return (
    <span
      className={`studio-setup${compact ? ' is-compact' : ''}`}
      data-testid={`cli-setup-${id}`}
      data-install-command={recipe.installCommand}
      data-launch-command={recipe.launchCommand}
      data-active-command={activeCommand}
    >
      {/* Buttons keep their shape while a step runs: the clicked one shows a spinner and a short label. */}
      {primary ? (
        <button
          type="button"
          className="studio-btn-primary"
          disabled={Boolean(running)}
          title={activeCommand ? `Runs in invisible terminal: ${activeCommand}` : undefined}
          onClick={() => void run(primary.step)}
        >
          {running === primary.step
            ? <span className="studio-spinner is-sm" aria-hidden="true" />
            : <primary.icon size={14} aria-hidden="true" />}
          {running === primary.step ? RUNNING_LABEL[primary.step] : primary.label}
        </button>
      ) : !installed ? (
        <span className="studio-faint studio-setup-note">Install from vendor, then Rescan</span>
      ) : null}
      {running && takesCode && window.electronAPI?.sendCliSetupInput ? (
        <form className="studio-setup-code" onSubmit={(e) => { e.preventDefault(); if (code.trim()) void sendCode(); }}>
          <input type="text" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" spellCheck={false}
            placeholder="Paste sign-in code" aria-label={`${recipe.label} sign-in code`} data-testid={`cli-setup-code-${id}`} />
          <button type="submit" className="studio-btn-ghost" disabled={!code.trim()}>Send</button>
        </form>
      ) : secondary ? (
        <button
          type="button"
          className="studio-btn-ghost"
          disabled={Boolean(running)}
          title={secondary.command ? `Runs: ${secondary.command}` : undefined}
          onClick={() => void run(secondary.step)}
        >
          {running === secondary.step
            ? <span className="studio-spinner is-sm" aria-hidden="true" />
            : <secondary.icon size={14} aria-hidden="true" />}
          {running === secondary.step ? RUNNING_LABEL[secondary.step] : secondary.label}
        </button>
      ) : null}
      {/* Without a host line to report to, the outcome stays on one line; hover shows all of it. */}
      {result && !onStatus ? <small className="studio-setup-result" role="status" title={result}>{result}</small> : null}
    </span>
  );
}
