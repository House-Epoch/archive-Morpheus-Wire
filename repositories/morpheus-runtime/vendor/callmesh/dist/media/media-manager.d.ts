import { MediaAttachment, MediaKind, ResolvedMediaFile } from '../types/interaction';
export declare function inferMediaKind(filePath: string, explicitKind?: MediaKind): MediaKind;
export declare class MediaPathManager {
    private readonly stagingRoot;
    constructor(stagingRoot?: string);
    /**
     * Resolves all media inputs (file path strings, MediaAttachment objects with filePath,
     * or raw Buffers/base64 data) into real local filesystem paths and extracts their parent
     * directories so provider drivers can automatically grant read/workspace permissions.
     */
    resolveMediaAttachments(attachments: (string | MediaAttachment)[] | undefined, scopeId: string, cwd?: string): ResolvedMediaFile[];
    /**
     * Computes a deduplicated list of absolute directories that must be unlocked
     * for the CLI agent to access all media files and configured workspace directories.
     */
    computeAllowedDirectories(mediaFiles: ResolvedMediaFile[], buildAllowedDirs?: string[], turnExtraDirs?: string[], cwd?: string): string[];
    /**
     * Formats a clear file-path reference section for the agent prompt so the agent
     * knows the exact local disk paths to inspect/read.
     */
    formatMediaManifestForPrompt(mediaFiles: ResolvedMediaFile[]): string;
    /**
     * Cleans up any temporary files that were staged by callmesh for a completed call or closed session.
     */
    cleanupStagedFiles(mediaFiles: ResolvedMediaFile[], scopeId?: string): void;
    private stageDataToFile;
}
//# sourceMappingURL=media-manager.d.ts.map