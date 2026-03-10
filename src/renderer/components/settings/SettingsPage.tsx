/**
 * SettingsPage — user preferences and account settings.
 */
import { useState, useEffect } from 'react';
import { api } from '../../ipc/renderer-api';
import { cn } from '../../lib/utils';

const SECTIONS = ['General', 'Editor', 'AI', 'About'] as const;
type Section = (typeof SECTIONS)[number];

export function SettingsPage() {
  const [section, setSection] = useState<Section>('General');
  const [prefs, setPrefs] = useState<Record<string, unknown>>({});

  useEffect(() => {
    api.account.getPreferences().then((p) => {
      if (p) setPrefs(p);
    });
  }, []);

  const updatePref = async (key: string, value: unknown) => {
    setPrefs((prev) => ({ ...prev, [key]: value }));
    await api.account.setPreference(key, value);
  };

  return (
    <div className="h-full flex">
      {/* Section nav */}
      <nav className="w-44 border-r border-border bg-bg-secondary p-3 shrink-0">
        <h2 className="text-sm font-semibold text-text-primary mb-3">Settings</h2>
        <div className="flex flex-col gap-0.5">
          {SECTIONS.map((s) => (
            <button
              key={s}
              onClick={() => setSection(s)}
              className={cn(
                'text-left px-3 py-1.5 text-xs rounded-md transition-colors',
                section === s
                  ? 'bg-accent/10 text-accent font-medium'
                  : 'text-text-muted hover:text-text-secondary hover:bg-bg-tertiary',
              )}
            >
              {s}
            </button>
          ))}
        </div>
      </nav>

      {/* Content */}
      <div className="flex-1 p-6 overflow-y-auto">
        {section === 'General' && (
          <div className="space-y-6 max-w-lg">
            <h3 className="text-sm font-semibold text-text-primary">General</h3>

            <SettingRow label="Theme" description="Application color theme">
              <select
                value={String(prefs.theme ?? 'dark')}
                onChange={(e) => updatePref('theme', e.target.value)}
                className="px-3 py-1.5 bg-bg-primary border border-border rounded-lg text-xs text-text-primary focus:border-accent focus:outline-none"
              >
                <option value="dark">Dark</option>
                <option value="light">Light (coming soon)</option>
              </select>
            </SettingRow>

            <SettingRow label="Auto-save" description="Automatically save changes">
              <ToggleSwitch
                checked={prefs.autoSave !== false}
                onChange={(v) => updatePref('autoSave', v)}
              />
            </SettingRow>

            <SettingRow label="Show sidebar" description="Show right sidebar by default">
              <ToggleSwitch
                checked={prefs.showRightSidebar !== false}
                onChange={(v) => updatePref('showRightSidebar', v)}
              />
            </SettingRow>
          </div>
        )}

        {section === 'Editor' && (
          <div className="space-y-6 max-w-lg">
            <h3 className="text-sm font-semibold text-text-primary">Editor</h3>

            <SettingRow label="Font size" description="Editor text size">
              <select
                value={String(prefs.fontSize ?? '14')}
                onChange={(e) => updatePref('fontSize', e.target.value)}
                className="px-3 py-1.5 bg-bg-primary border border-border rounded-lg text-xs text-text-primary focus:border-accent focus:outline-none"
              >
                <option value="12">12px</option>
                <option value="14">14px</option>
                <option value="16">16px</option>
                <option value="18">18px</option>
              </select>
            </SettingRow>

            <SettingRow label="Word wrap" description="Wrap long lines in the editor">
              <ToggleSwitch
                checked={prefs.wordWrap !== false}
                onChange={(v) => updatePref('wordWrap', v)}
              />
            </SettingRow>

            <SettingRow label="Spell check" description="Enable spell checking">
              <ToggleSwitch
                checked={prefs.spellCheck !== false}
                onChange={(v) => updatePref('spellCheck', v)}
              />
            </SettingRow>
          </div>
        )}

        {section === 'AI' && (
          <div className="space-y-6 max-w-lg">
            <h3 className="text-sm font-semibold text-text-primary">AI Settings</h3>

            <SettingRow label="Model tier" description="Default AI model for suggestions">
              <select
                value={String(prefs.modelTier ?? 'sonnet')}
                onChange={(e) => updatePref('modelTier', e.target.value)}
                className="px-3 py-1.5 bg-bg-primary border border-border rounded-lg text-xs text-text-primary focus:border-accent focus:outline-none"
              >
                <option value="haiku">Haiku (fast, cheap)</option>
                <option value="sonnet">Sonnet (balanced)</option>
                <option value="opus">Opus (highest quality)</option>
              </select>
            </SettingRow>

            <SettingRow label="Max response tokens" description="Limit AI response length">
              <select
                value={String(prefs.maxResponseTokens ?? '1024')}
                onChange={(e) => updatePref('maxResponseTokens', e.target.value)}
                className="px-3 py-1.5 bg-bg-primary border border-border rounded-lg text-xs text-text-primary focus:border-accent focus:outline-none"
              >
                <option value="512">512 tokens</option>
                <option value="1024">1024 tokens</option>
                <option value="2048">2048 tokens</option>
                <option value="4096">4096 tokens</option>
              </select>
            </SettingRow>

            <SettingRow label="Auto-continuity" description="Check continuity on every save">
              <ToggleSwitch
                checked={prefs.autoContinuity === true}
                onChange={(v) => updatePref('autoContinuity', v)}
              />
            </SettingRow>
          </div>
        )}

        {section === 'About' && (
          <div className="space-y-4 max-w-lg">
            <h3 className="text-sm font-semibold text-text-primary">About LucidLines</h3>
            <div className="border border-border rounded-lg p-4 bg-bg-secondary">
              <p className="text-xs text-text-primary font-medium mb-1">LucidLines AI</p>
              <p className="text-xs text-text-muted">v0.1.0</p>
              <p className="text-xs text-text-muted mt-2">
                AI-powered story graph context engine for screenwriters, novelists, and comic creators.
              </p>
              <p className="text-xs text-text-muted mt-2">
                Built with Electron, React, SQLite, and Claude AI.
              </p>
            </div>

            <div className="text-xs text-text-muted space-y-1">
              <p>Keyboard shortcuts:</p>
              <div className="grid grid-cols-2 gap-1 pl-2">
                <span>Ctrl+S</span><span className="text-text-secondary">Save</span>
                <span>Ctrl+N</span><span className="text-text-secondary">New point</span>
                <span>Ctrl+K</span><span className="text-text-secondary">Command palette</span>
                <span>Ctrl+B</span><span className="text-text-secondary">Toggle sidebar</span>
                <span>Ctrl+/</span><span className="text-text-secondary">Ask Morpheus</span>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

// ─── Sub-components ─────────────────────────────

function SettingRow({ label, description, children }: { label: string; description: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div>
        <p className="text-xs font-medium text-text-primary">{label}</p>
        <p className="text-[10px] text-text-muted">{description}</p>
      </div>
      {children}
    </div>
  );
}

function ToggleSwitch({ checked, onChange }: { checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <button
      onClick={() => onChange(!checked)}
      className={cn(
        'relative w-9 h-5 rounded-full transition-colors shrink-0',
        checked ? 'bg-accent' : 'bg-bg-tertiary border border-border',
      )}
    >
      <span
        className={cn(
          'absolute top-0.5 w-4 h-4 rounded-full bg-white transition-transform',
          checked ? 'translate-x-4' : 'translate-x-0.5',
        )}
      />
    </button>
  );
}
