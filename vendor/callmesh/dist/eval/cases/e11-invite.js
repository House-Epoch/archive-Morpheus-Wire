"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.e11 = void 0;
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const room_manager_1 = require("../../rooms/room-manager");
const room_surface_1 = require("../../rooms/room-surface");
/**
 * E11 (step 4, R4, problems P9 and P4): an agent inside its own turn can invite and open child rooms, within its grant.
 *  (a) inside A's turn (through the room surface MCP door, with req.token) A invites @c into the current room and creates
 *      child room R2 with member @b; c's reply is chained in R1, b's in R2; both ledgers verify; R2.parentRoomId === R1.id
 *  (b) an invite asking sandbox 'full-host' above the token's maxSandbox is refused (forbidden)
 *  (c) a token without room:create creating a room is refused (forbidden), and no room appears
 *
 * Seams assumed (step 4), all in the SEAMS block so build2 can rename them:
 *   src/auth/tokens.ts  mintToken(stateDir, { principal, rooms: string[]|'*', actions, maxSandbox, expMs }) => string (expMs absolute epoch ms)
 *   AgentTurnFn request carries req.token (room-scoped, actions post+invite+room:create); the engine also sets CALLMESH_TOKEN in the child env
 *   MCP door: every call may carry args._token; refusals have error code 'forbidden'
 *   invite = tool callmesh_room_add_member with { room, name, provider, sandbox }; create = callmesh_room_create
 *   a room created with a turn token is stamped parentRoomId = the turn's room, and the creating principal may post to it
 */
const SEAMS = {
    tokensModule: 'auth/tokens',
    mint: 'mintToken',
    step: 4,
    mcpTokenArg: '_token',
    toolInvite: 'callmesh_room_add_member',
    toolCreate: 'callmesh_room_create',
    toolPost: 'callmesh_room_post',
    sandboxArg: 'sandbox',
    tooHighSandbox: 'full-host',
    tokenMaxSandbox: 'workspace-write',
};
const kind = (err) => (0, seams_1.errorCode)(err) ?? `error (${(err instanceof Error ? err.message : String(err)).slice(0, 60)})`;
exports.e11 = {
    id: 'E11',
    step: 4,
    title: 'an agent invites and opens child rooms inside its turn, bounded by its token',
    async run(ctx) {
        const problems = [];
        const stateDir = ctx.mkdir('state');
        let surface;
        const seen = {};
        let aRan = false;
        const agentTurn = async (req) => {
            if (req.member.name !== 'a' || aRan)
                return { text: `${req.member.name} here` };
            aRan = true;
            const tok = req.token;
            seen.token = tok;
            const extra = tok ? { [SEAMS.mcpTokenArg]: tok } : {};
            try {
                await surface.callMcpTool(SEAMS.toolInvite, { room: req.room.id, name: 'c', provider: 'claude', ...extra });
            }
            catch (err) {
                seen.invite = kind(err);
            }
            try {
                const r2 = (await surface.callMcpTool(SEAMS.toolCreate, {
                    name: 'r2', sharedCwd: true, principals: ['a', 'eve'], members: [{ name: 'b', provider: 'claude' }], ...extra,
                }));
                seen.r2 = r2.id;
                try {
                    await surface.callMcpTool(SEAMS.toolPost, { room: r2.id, from: 'a', text: '@b hello', ...extra });
                }
                catch (err) {
                    seen.post = kind(err);
                }
            }
            catch (err) {
                seen.create = kind(err);
            }
            return { text: '@c please reply' };
        };
        const mgr = new room_manager_1.RoomManager({ stateDir, agentTurn, makeSandbox: (cd) => ({ cwd: cd, mode: 'copy' }) });
        surface = (0, room_surface_1.createRoomSurface)({}, { rooms: mgr });
        const r1 = mgr.create({ name: 'r1', principals: ['eve'], sharedCwd: true, supervisor: { enabled: false }, members: [{ name: 'a', provider: 'claude' }] });
        // (a) inside the turn
        try {
            await mgr.post(r1.id, { from: 'eve', text: '@a start' });
        }
        catch (err) {
            problems.push(`(a) the turn threw: ${err.message.slice(0, 80)}`);
        }
        if (!aRan)
            problems.push('(a) agent A never took its turn');
        if (aRan && !seen.token)
            problems.push('(a) turn request carries no token (req.token missing)');
        if (seen.invite)
            problems.push(`(a) A's invite of @c inside its turn failed: ${seen.invite}`);
        if (seen.create)
            problems.push(`(a) A's child-room create inside its turn failed: ${seen.create}`);
        if (seen.post)
            problems.push(`(a) A's post into the child room failed: ${seen.post}`);
        const msgs1 = mgr.read(r1.id, { limit: 1000 });
        if (!msgs1.some((m) => m.from === 'c'))
            problems.push('(a) no reply from @c is chained in R1');
        if (!mgr.verify(r1.id).ok)
            problems.push('(a) R1 ledger does not verify');
        if (!seen.r2)
            problems.push('(a) no child room R2 was created');
        else {
            const r2 = mgr.get(seen.r2);
            if (!r2)
                problems.push('(a) R2 is unknown to the manager');
            else {
                if (r2.parentRoomId !== r1.id)
                    problems.push(`(a) R2.parentRoomId is ${r2.parentRoomId ?? 'unset'}, expected R1`);
                if (!mgr.read(r2.id, { limit: 1000 }).some((m) => m.from === 'b'))
                    problems.push('(a) no reply from @b is chained in R2');
                if (!mgr.verify(r2.id).ok)
                    problems.push('(a) R2 ledger does not verify');
            }
        }
        // (b) and (c) need minted tokens
        let mint;
        try {
            mint = (0, seams_1.seamExport)(SEAMS.tokensModule, SEAMS.mint, SEAMS.step);
        }
        catch (err) {
            problems.push(`(b,c) ${err.message}`);
        }
        const tokenFor = (actions) => mint ? mint(stateDir, { principal: 'a', rooms: [r1.id], actions, maxSandbox: SEAMS.tokenMaxSandbox, expMs: Date.now() + 600_000 }) : 'no-token-seam';
        try {
            const t = tokenFor(['post', 'invite']);
            try {
                await surface.callMcpTool(SEAMS.toolInvite, { room: r1.id, name: 'd', provider: 'claude', [SEAMS.sandboxArg]: SEAMS.tooHighSandbox, [SEAMS.mcpTokenArg]: t });
                problems.push(`(b) an invite asking sandbox '${SEAMS.tooHighSandbox}' above the token's '${SEAMS.tokenMaxSandbox}' was accepted`);
            }
            catch (err) {
                if ((0, seams_1.errorCode)(err) !== 'forbidden')
                    problems.push(`(b) the over-sandbox invite failed without code forbidden (${kind(err)})`);
            }
            if (mgr.get(r1.id).members.some((m) => m.name === 'd'))
                problems.push('(b) @d is a member although the invite should be refused');
        }
        catch (err) {
            problems.push(`(b) threw: ${err.message.slice(0, 80)}`);
        }
        try {
            const t = tokenFor(['post', 'invite']);
            const before = mgr.list(true).length;
            try {
                await surface.callMcpTool(SEAMS.toolCreate, { name: 'r3', sharedCwd: true, [SEAMS.mcpTokenArg]: t });
                problems.push('(c) a token without room:create created a room');
            }
            catch (err) {
                if ((0, seams_1.errorCode)(err) !== 'forbidden')
                    problems.push(`(c) room create without room:create failed without code forbidden (${kind(err)})`);
            }
            if (mgr.list(true).length !== before)
                problems.push('(c) a room appeared although the create should be refused');
        }
        catch (err) {
            problems.push(`(c) threw: ${err.message.slice(0, 80)}`);
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 12).join('; ')}${problems.length > 12 ? '; ...' : ''}`);
        return 'A invited c and opened child R2 inside its turn; over-sandbox invite and create without room:create refused';
    },
};
//# sourceMappingURL=e11-invite.js.map