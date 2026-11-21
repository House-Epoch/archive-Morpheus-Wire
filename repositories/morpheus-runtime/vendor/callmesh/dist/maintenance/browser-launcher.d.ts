import { ProviderId } from '../types/interaction';
/**
 * Opens a URL in the user's default system browser on Windows, macOS, or Linux.
 */
export declare function openSystemBrowser(url: string): Promise<boolean>;
/**
 * Extracts verification/OAuth URLs and device codes from CLI login stdout/stderr streams.
 */
export declare function extractAuthInfoFromOutput(text: string): {
    url?: string;
    deviceCode?: string;
};
export interface BrowserLoginRunOptions {
    provider: ProviderId;
    executable: string;
    args: string[];
    timeoutMs?: number;
    openBrowser?: boolean;
    onAuthPrompt?: (info: {
        provider: ProviderId;
        url?: string;
        deviceCode?: string;
        rawOutput: string;
    }) => void;
    onProgress?: (msg: string) => void;
}
/**
 * Runs a CLI login command, watches stdout/stderr for verification URLs or device codes,
 * launches the default browser if needed, and awaits confirmation completion.
 */
export declare function runScriptedBrowserLogin(options: BrowserLoginRunOptions): Promise<{
    success: boolean;
    authUrl?: string;
    deviceCode?: string;
    output: string;
}>;
//# sourceMappingURL=browser-launcher.d.ts.map