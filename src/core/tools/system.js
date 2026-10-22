export const systemTools = [
  {
    name: 'service_status', title: 'Service status', bucket: 'system', scope: null, render: 'json', readOnly: true,
    description: 'Public service status, including whether Story Atom is connected or reconnecting. Returns no account data and needs no sign-in.',
    run: async ctx => ({
      data: { status: 'online', service: ctx.config.name, version: ctx.config.version, role: ctx.config.role, surface: ctx.profile.surface, host: ctx.profile.host,
        story_atom: ctx.storyAtom.status() },
      summary: ctx.config.name + ' is online' + (ctx.storyAtom.isDown() ? '; Story Atom is reconnecting.' : '.'),
    }),
  },
  {
    name: 'get_profile', title: 'Account', bucket: 'system', scope: null, render: 'json', readOnly: true,
    description: 'The signed-in account\'s opaque ID and the access this connection holds. No display identity is inferred.',
    run: async ctx => ({
      data: { id: ctx.owner, client: ctx.identity.client_name, scopes: ctx.identity.scopes, buckets: ctx.profile },
      summary: 'Signed in with ' + ctx.identity.scopes.length + ' scopes.',
    }),
  },
];
