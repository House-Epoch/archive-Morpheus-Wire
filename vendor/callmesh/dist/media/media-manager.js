"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.MediaPathManager = void 0;
exports.inferMediaKind = inferMediaKind;
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
const crypto = __importStar(require("crypto"));
const IMAGE_EXTENSIONS = new Set(['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.svg', '.ico', '.tiff']);
const AUDIO_EXTENSIONS = new Set(['.mp3', '.wav', '.ogg', '.m4a', '.flac', '.aac']);
const VIDEO_EXTENSIONS = new Set(['.mp4', '.mov', '.webm', '.mkv', '.avi']);
const DOC_EXTENSIONS = new Set(['.pdf', '.md', '.txt', '.json', '.csv', '.doc', '.docx', '.html', '.xml', '.yaml', '.yml']);
function inferMediaKind(filePath, explicitKind) {
    if (explicitKind)
        return explicitKind;
    const ext = path.extname(filePath).toLowerCase();
    if (IMAGE_EXTENSIONS.has(ext))
        return 'image';
    if (AUDIO_EXTENSIONS.has(ext))
        return 'audio';
    if (VIDEO_EXTENSIONS.has(ext))
        return 'video';
    if (DOC_EXTENSIONS.has(ext))
        return 'document';
    return 'file';
}
class MediaPathManager {
    stagingRoot;
    constructor(stagingRoot) {
        this.stagingRoot = stagingRoot || path.join(os.tmpdir(), 'callmesh-media-staging');
    }
    /**
     * Resolves all media inputs (file path strings, MediaAttachment objects with filePath,
     * or raw Buffers/base64 data) into real local filesystem paths and extracts their parent
     * directories so provider drivers can automatically grant read/workspace permissions.
     */
    resolveMediaAttachments(attachments, scopeId, cwd = process.cwd()) {
        if (!attachments || attachments.length === 0) {
            return [];
        }
        const resolved = [];
        for (let i = 0; i < attachments.length; i++) {
            const item = attachments[i];
            if (typeof item === 'string') {
                const absPath = path.isAbsolute(item) ? path.normalize(item) : path.resolve(cwd, item);
                if (!fs.existsSync(absPath)) {
                    throw new Error(`Attached media file does not exist at path: ${absPath}`);
                }
                resolved.push({
                    absolutePath: absPath,
                    parentDir: path.dirname(absPath),
                    kind: inferMediaKind(absPath),
                    stagedByRouter: false,
                });
                continue;
            }
            if (item.filePath) {
                const absPath = path.isAbsolute(item.filePath)
                    ? path.normalize(item.filePath)
                    : path.resolve(cwd, item.filePath);
                if (!fs.existsSync(absPath)) {
                    throw new Error(`Attached media file does not exist at path: ${absPath}`);
                }
                resolved.push({
                    absolutePath: absPath,
                    parentDir: path.dirname(absPath),
                    kind: inferMediaKind(absPath, item.kind),
                    label: item.label,
                    stagedByRouter: false,
                });
                continue;
            }
            if (item.data !== undefined) {
                const stagedPath = this.stageDataToFile(item, scopeId, i);
                resolved.push({
                    absolutePath: stagedPath,
                    parentDir: path.dirname(stagedPath),
                    kind: inferMediaKind(stagedPath, item.kind || 'image'),
                    label: item.label,
                    stagedByRouter: true,
                });
                continue;
            }
            throw new Error(`MediaAttachment at index ${i} must provide either 'filePath' or 'data'.`);
        }
        return resolved;
    }
    /**
     * Computes a deduplicated list of absolute directories that must be unlocked
     * for the CLI agent to access all media files and configured workspace directories.
     */
    computeAllowedDirectories(mediaFiles, buildAllowedDirs = [], turnExtraDirs = [], cwd = process.cwd()) {
        const dirSet = new Set();
        for (const dir of [...buildAllowedDirs, ...turnExtraDirs]) {
            const abs = path.isAbsolute(dir) ? path.normalize(dir) : path.resolve(cwd, dir);
            dirSet.add(abs);
        }
        for (const media of mediaFiles) {
            dirSet.add(media.parentDir);
        }
        return Array.from(dirSet);
    }
    /**
     * Formats a clear file-path reference section for the agent prompt so the agent
     * knows the exact local disk paths to inspect/read.
     */
    formatMediaManifestForPrompt(mediaFiles) {
        if (mediaFiles.length === 0) {
            return '';
        }
        const lines = [
            '[Attached Media & Files - Local File Path Access Permitted]',
            'You have direct read permission to inspect the following local file path(s):',
        ];
        for (const file of mediaFiles) {
            const labelPart = file.label ? ` — ${file.label}` : '';
            lines.push(`- [${file.kind.toUpperCase()}] ${file.absolutePath}${labelPart}`);
        }
        return lines.join('\n');
    }
    /**
     * Cleans up any temporary files that were staged by callmesh for a completed call or closed session.
     */
    cleanupStagedFiles(mediaFiles, scopeId) {
        for (const file of mediaFiles) {
            if (file.stagedByRouter && fs.existsSync(file.absolutePath)) {
                try {
                    fs.unlinkSync(file.absolutePath);
                }
                catch {
                    // Ignore cleanup errors
                }
            }
        }
        if (scopeId) {
            const scopeDir = path.join(this.stagingRoot, scopeId);
            if (fs.existsSync(scopeDir)) {
                try {
                    fs.rmSync(scopeDir, { recursive: true, force: true });
                }
                catch {
                    // Ignore cleanup errors
                }
            }
        }
    }
    stageDataToFile(item, scopeId, index) {
        const scopeDir = path.join(this.stagingRoot, scopeId);
        fs.mkdirSync(scopeDir, { recursive: true });
        let ext = '.png';
        let buffer;
        if (Buffer.isBuffer(item.data)) {
            buffer = item.data;
            if (item.fileName && path.extname(item.fileName)) {
                ext = path.extname(item.fileName);
            }
        }
        else if (typeof item.data === 'string') {
            const dataUrlMatch = item.data.match(/^data:([a-zA-Z0-9/+.-]+);base64,(.+)$/);
            if (dataUrlMatch) {
                const mime = dataUrlMatch[1].toLowerCase();
                if (mime.includes('jpeg') || mime.includes('jpg'))
                    ext = '.jpg';
                else if (mime.includes('webp'))
                    ext = '.webp';
                else if (mime.includes('gif'))
                    ext = '.gif';
                else if (mime.includes('pdf'))
                    ext = '.pdf';
                buffer = Buffer.from(dataUrlMatch[2], 'base64');
            }
            else {
                buffer = Buffer.from(item.data, 'base64');
            }
        }
        else {
            throw new Error('Unsupported MediaAttachment data format');
        }
        const safeName = item.fileName
            ? path.basename(item.fileName)
            : `media-${index + 1}-${crypto.randomBytes(4).toString('hex')}${ext}`;
        const fullPath = path.join(scopeDir, safeName);
        fs.writeFileSync(fullPath, buffer);
        return fullPath;
    }
}
exports.MediaPathManager = MediaPathManager;
//# sourceMappingURL=media-manager.js.map