// Short, friendly names for the CLIs (the drivers report their full product names).
const SHORT: Record<string, string> = { codex: 'Codex', claude: 'Claude Code', kimi: 'Kimi' };
/** Every reasoning effort a CLI can be given, lowest first (low / minimal are offered like the rest). */
export const EFFORTS = ['minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra'];
export const shortName = (provider: string, fallback?: string) => SHORT[provider] ?? fallback ?? provider;
/** "0.163.0" -> "v0.163.0"; strings that already carry a name or a v are shown as given. */
export const versionLabel = (v?: string) => (!v ? '' : /^\d/.test(v) ? 'v' + v.replace(/[:\s]+$/, '') : v.replace(/[:\s]+$/, ''));
