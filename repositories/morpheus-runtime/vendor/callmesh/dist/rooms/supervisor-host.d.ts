import { SupervisorAsk } from './room-supervisor';
/** Runs one non-interactive turn through an agent CLI and returns its text. */
export type SupervisorRun = (prompt: string, opts: {
    provider: string;
    model?: string;
}) => Promise<string | undefined>;
/** Parses `<provider>[:<model>]`. */
export declare function parseSupervisorSpec(spec: string | undefined): {
    provider: string;
    model?: string;
} | undefined;
/**
 * The host's supervisor ask: one turn through the agent CLI named by `spec` (`<provider>[:<model>]`, for example
 * `claude:<model>`). No spec means no ask, so only the engine's own spiral check runs.
 */
export declare function cliSupervisorAsk(run: SupervisorRun, spec: string | undefined): SupervisorAsk | undefined;
//# sourceMappingURL=supervisor-host.d.ts.map