export interface CopyCheckEntry {
  text: string;
  location?: string;
  kind?: 'chrome' | 'user_content';
}

export interface CopyViolation {
  code: string;
  location: string;
  reason: string;
  excerpt: string;
}

export interface CopyValidationResult {
  valid: boolean;
  violations: CopyViolation[];
}

export declare const FORBIDDEN_GHOST_COPY_PATTERNS: ReadonlyArray<{
  readonly code: string;
  readonly pattern: RegExp;
  readonly reason: string;
}>;

export declare function validateChromeCopy(entries: ReadonlyArray<string | CopyCheckEntry>): CopyValidationResult;
export declare function assertZeroGhostCopy(entries: ReadonlyArray<string | CopyCheckEntry>): CopyValidationResult;
