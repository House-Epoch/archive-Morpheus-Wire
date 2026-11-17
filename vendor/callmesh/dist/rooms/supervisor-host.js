"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.parseSupervisorSpec = parseSupervisorSpec;
exports.cliSupervisorAsk = cliSupervisorAsk;
const room_supervisor_1 = require("./room-supervisor");
/** Parses `<provider>[:<model>]`. */
function parseSupervisorSpec(spec) {
    const text = (spec || '').trim();
    // off, 0 or false turns the whole supervisor off (room-manager reads the same variable)
    if (!text || /^(off|0|false)$/i.test(text))
        return undefined;
    const i = text.indexOf(':');
    const provider = (i < 0 ? text : text.slice(0, i)).trim();
    const model = i < 0 ? '' : text.slice(i + 1).trim();
    if (!provider)
        return undefined;
    return model ? { provider, model } : { provider };
}
/**
 * The host's supervisor ask: one turn through the agent CLI named by `spec` (`<provider>[:<model>]`, for example
 * `claude:<model>`). No spec means no ask, so only the engine's own spiral check runs.
 */
function cliSupervisorAsk(run, spec) {
    const target = parseSupervisorSpec(spec);
    if (!target)
        return undefined;
    return (req) => run(room_supervisor_1.SUPERVISOR_SYSTEM + '\n\n' + (0, room_supervisor_1.supervisorPrompt)(req) + '\n\nAnswer only with the JSON verdict, no other text.', target);
}
//# sourceMappingURL=supervisor-host.js.map