import type { McpToolDefinition } from '../surface/feature-surface';
import * as data from './guide-data';
/**
 * The engine-wide operating guide: one structured object, built when asked from the engine's own lists and tables plus the
 * hand-written meanings in guide-data.ts. It is the same on every door (the command, the MCP tool, HTTP, the library).
 */
export declare const SECTION_NAMES: readonly ["vocabulary", "operations", "envelope", "states", "errors", "limits", "selection", "access", "startup", "protocol", "unknowns"];
export type SectionName = (typeof SECTION_NAMES)[number];
export declare const GUIDE_TOOL_NAME = "callmesh_guide";
/** The guide tool as the tool list serves it. Its output schema is the shape of every answer. */
export declare const GUIDE_TOOL: McpToolDefinition;
export interface FieldDesc {
    name: string;
    type: string;
    required: boolean;
    description?: string;
    allowed?: Array<string | number | boolean | null>;
    minimum?: number;
    maximum?: number;
    default?: unknown;
}
export interface IndexEntry {
    section: SectionName;
    bytes: number;
    summary: string;
    fetch: {
        command: string;
        tool: {
            name: string;
            input: {
                section: string;
            };
        };
        http: string;
    };
}
export type Guide = {
    guideVersion: number;
    contractRevision: string;
    engine: {
        name: string;
        purpose: string;
    };
    howToUse: string[];
    index: IndexEntry[];
} & Record<SectionName, Record<string, unknown>>;
/** Builds the guide from the engine as it is now. The same on every door: nothing in it depends on the process, the environment or a state folder. */
export declare function buildGuide(): Guide;
export interface GuideRequest {
    section?: string;
    term?: string;
}
export declare function isSectionName(s: string): s is SectionName;
/** The term whose name or alias is `name` (any letter case), or undefined. */
export declare function findTerm(guide: Guide, name: string): data.GuideTerm | undefined;
/**
 * The answer to a request for the guide, the same on every door: the whole guide, one section (with its size) or one term.
 * An unknown section or term is refused as invalid_input and says what exists.
 */
export declare function answerGuide(request?: GuideRequest, guide?: Guide): Record<string, unknown>;
/**
 * What the guide lacks: an operation, a core tool or an error code that exists in the engine and has no entry, an entry for
 * something that is gone, a word without a meaning. Empty when the guide covers the engine. A test holds it empty; a newly
 * added operation with no entry makes it fail.
 */
export declare function guideProblems(guide?: Guide): string[];
/** The answer as readable text, for the command. The text carries the same facts as the object. */
export declare function renderGuideText(answer: Record<string, unknown>): string;
/** The short text the command prints for `callmesh guide --help` and in the top-level help. */
export declare const GUIDE_HELP: string;
//# sourceMappingURL=guide.d.ts.map