import { CallingBuild, OperationFraming, PreparedTurn, TurnInput } from '../types/interaction';
import { MediaPathManager } from '../media/media-manager';
import { WorkspaceTrustManager } from '../workspace/workspace-trust';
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
export declare class InteractionComposer {
    private readonly mediaManager;
    readonly trustManager: WorkspaceTrustManager;
    constructor(mediaManager: MediaPathManager, trustManager?: WorkspaceTrustManager);
    prepareTurn(build: CallingBuild, input: TurnInput, turnNumber: number, scopeId: string): PreparedTurn;
    formatSystemAndOperationBlock(systemInstruction?: string, operation?: OperationFraming): string | undefined;
}
//# sourceMappingURL=interaction-composer.d.ts.map