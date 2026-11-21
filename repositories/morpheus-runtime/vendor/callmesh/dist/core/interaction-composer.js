"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.InteractionComposer = void 0;
const access_1 = require("../process/access");
const workspace_trust_1 = require("../workspace/workspace-trust");
/**
 * Composes the 3-part interaction structure:
 * 1. System Instruction (role/behavior)
 * 2. Operation Framing (session/task operation rules & schema)
 * 3. User Input (+ local media file paths)
 *
 * Also resolves the session/call working directory (`cd` / `cwd`) via `WorkspaceTrustManager`
 * and automatically adds the target `cd` directory to `allowedDirs` so workspace trust and
 * file access permissions are unlocked automatically.
 */
class InteractionComposer {
    mediaManager;
    trustManager;
    constructor(mediaManager, trustManager) {
        this.mediaManager = mediaManager;
        this.trustManager = trustManager || new workspace_trust_1.WorkspaceTrustManager();
    }
    prepareTurn(build, input, turnNumber, scopeId) {
        const requestedCd = input.cd || input.cwd || build.cd || build.cwd;
        const workspace = this.trustManager.resolveWorkspaceCwd({
            cd: requestedCd,
            createIfMissing: build.createCwdIfMissing,
            bypassTrust: (0, access_1.bypassAllowed)(build),
        });
        const cwd = workspace.cwd;
        const includeSystemAndOperation = build.mode === 'single-call' || turnNumber === 1;
        const mediaFiles = this.mediaManager.resolveMediaAttachments(input.media, scopeId, cwd);
        // If a custom cd/cwd was specified, ensure it is always in allowedDirs so the agent trusts that folder!
        const baseAllowed = requestedCd ? [cwd, ...(build.allowedDirs || [])] : build.allowedDirs || [];
        const allowedDirs = this.mediaManager.computeAllowedDirectories(mediaFiles, baseAllowed, input.extraDirs, cwd);
        const mediaManifest = this.mediaManager.formatMediaManifestForPrompt(mediaFiles);
        const userPromptWithMedia = mediaManifest
            ? `${input.userInput}\n\n${mediaManifest}`
            : input.userInput;
        const systemInstruction = includeSystemAndOperation ? build.systemInstruction : undefined;
        const operation = includeSystemAndOperation ? build.operation : undefined;
        const combinedSystemBlock = includeSystemAndOperation
            ? this.formatSystemAndOperationBlock(systemInstruction, operation)
            : undefined;
        const fullPromptEnvelope = combinedSystemBlock
            ? `${combinedSystemBlock}\n\n[User Input]\n${userPromptWithMedia}`
            : userPromptWithMedia;
        return {
            turnNumber,
            cwd,
            includeSystemAndOperation,
            systemInstruction,
            operation,
            combinedSystemBlock,
            userInput: input.userInput,
            userPromptWithMedia,
            fullPromptEnvelope,
            mediaFiles,
            allowedDirs,
        };
    }
    formatSystemAndOperationBlock(systemInstruction, operation) {
        const sections = [];
        if (systemInstruction && systemInstruction.trim()) {
            sections.push(`[System Instruction]\n${systemInstruction.trim()}`);
        }
        if (operation) {
            const opLines = [];
            if (operation.operationType) {
                opLines.push(`Operation Type: ${operation.operationType}`);
            }
            if (operation.instructions) {
                opLines.push(`Operation Rules: ${operation.instructions}`);
            }
            if (operation.jsonSchema) {
                opLines.push(`Required Output JSON Schema:\n${JSON.stringify(operation.jsonSchema, null, 2)}`);
            }
            if (opLines.length > 0) {
                sections.push(`[Operation Framing]\n${opLines.join('\n')}`);
            }
        }
        return sections.length > 0 ? sections.join('\n\n') : undefined;
    }
}
exports.InteractionComposer = InteractionComposer;
//# sourceMappingURL=interaction-composer.js.map