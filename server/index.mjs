import crypto from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express from 'express';
import cors from 'cors';
import multer from 'multer';
import { env, assertServerEnv } from './env.mjs';
import {
  assertAllowed,
  assertCanGrant,
  assertPermission,
  parseGrantExpiry,
  resolveViewer,
  serializeGrant,
  syncBootstrapSuperAdmins,
} from './access.mjs';
import { permissionCatalog, resolveGrantPermissions } from './permissions.mjs';
import { supabaseAdmin } from './supabase.mjs';

assertServerEnv();

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');
const distDir = path.join(rootDir, 'dist');
const upload = multer({
  storage: multer.memoryStorage(),
  limits: {
    fileSize: 12 * 1024 * 1024,
  },
});

const fallbackCovers = ['/timeline-01.jpg', '/timeline-02.jpg', '/timeline-03.jpg'];

function slugify(value) {
  return value
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/(^-|-$)/g, '')
    .slice(0, 72);
}

function inferExtension(filename = '', mimetype = '') {
  const fromName = filename.split('.').pop()?.toLowerCase();
  if (fromName && fromName.length <= 5) {
    return fromName;
  }
  if (mimetype === 'image/png') return 'png';
  if (mimetype === 'image/webp') return 'webp';
  if (mimetype === 'image/gif') return 'gif';
  return 'jpg';
}

function readAccessToken(request) {
  const value = request.headers.authorization ?? '';
  if (!value.toLowerCase().startsWith('bearer ')) {
    return '';
  }
  return value.slice(7).trim();
}

function buildUsagePolicy(viewerRole) {
  if (viewerRole === 'admin' || viewerRole === 'super_admin') {
    return 'unrestricted';
  }
  if (viewerRole === 'beta_user') {
    return 'heavy_rate_limited';
  }
  if (viewerRole === 'trial') {
    return 'trial';
  }
  if (viewerRole === 'member' || viewerRole === 'basic' || viewerRole === 'premium') {
    return 'standard';
  }
  return 'blocked';
}

function getDemoProjectLimit(viewerRole) {
  if (viewerRole === 'trial') {
    return 1;
  }
  if (viewerRole === 'beta_user') {
    return 2;
  }
  return null;
}

async function signAssetUrl(storagePath) {
  if (!storagePath) {
    return null;
  }

  const { data, error } = await supabaseAdmin.storage
    .from(env.projectAssetBucket)
    .createSignedUrl(storagePath, 60 * 60);

  if (error) {
    console.error(`Unable to sign asset path ${storagePath}:`, error.message);
    return null;
  }

  return data.signedUrl;
}

async function mapProject(project, index) {
  return {
    id: project.id,
    slug: project.slug,
    title: project.title,
    tagline: project.tagline ?? '',
    summary: project.summary ?? '',
    coverUrl: await signAssetUrl(project.cover_path),
    fallbackCoverUrl: fallbackCovers[index % fallbackCovers.length],
    featuredRank: project.featured_rank ?? 100,
    updatedAt: project.updated_at,
    createdAt: project.created_at,
  };
}

async function listProjects() {
  const { data, error } = await supabaseAdmin
    .from('projects')
    .select(
      'id, slug, title, tagline, summary, cover_path, featured_rank, status, created_at, updated_at',
    )
    .eq('status', 'active')
    .order('featured_rank', { ascending: true })
    .order('updated_at', { ascending: false });

  if (error) {
    throw new Error(`Unable to load projects: ${error.message}`);
  }

  return Promise.all((data ?? []).map((project, index) => mapProject(project, index)));
}

async function listGrants() {
  const { data, error } = await supabaseAdmin
    .from('access_grants')
    .select('id, email, role, permissions, expires_at, granted_by_email, note, revoked_at, created_at')
    .order('created_at', { ascending: false })
    .limit(100);

  if (error) {
    throw new Error(`Unable to load grants: ${error.message}`);
  }

  return (data ?? []).map(serializeGrant);
}

async function listContactRequests() {
  const { data, error } = await supabaseAdmin
    .from('contact_requests')
    .select('id, requester_email, name, company, message, viewer_role, status, created_at')
    .order('created_at', { ascending: false })
    .limit(100);

  if (error) {
    throw new Error(`Unable to load contact requests: ${error.message}`);
  }

  return (data ?? []).map((item) => ({
    id: item.id,
    requesterEmail: item.requester_email,
    name: item.name,
    company: item.company ?? '',
    message: item.message,
    viewerRole: item.viewer_role ?? 'locked',
    status: item.status,
    createdAt: item.created_at,
  }));
}

async function listBetaSignups() {
  const { data, error } = await supabaseAdmin
    .from('beta_signups')
    .select('id, requester_email, name, company, interest, source_role, status, created_at')
    .order('created_at', { ascending: false })
    .limit(100);

  if (error) {
    throw new Error(`Unable to load beta signups: ${error.message}`);
  }

  return (data ?? []).map((item) => ({
    id: item.id,
    requesterEmail: item.requester_email,
    name: item.name,
    company: item.company ?? '',
    interest: item.interest,
    sourceRole: item.source_role ?? 'locked',
    status: item.status,
    createdAt: item.created_at,
  }));
}

async function getDemoProjectUsage(email) {
  if (!email) {
    return 0;
  }

  const { count, error } = await supabaseAdmin
    .from('projects')
    .select('id', { head: true, count: 'exact' })
    .eq('owner_email', email)
    .eq('project_kind', 'demo');

  if (error) {
    throw new Error(`Unable to load demo usage: ${error.message}`);
  }

  return count ?? 0;
}

async function hydrateViewer(viewer) {
  const demoProjectLimit = getDemoProjectLimit(viewer.role);
  const demoProjectsUsed = demoProjectLimit !== null ? await getDemoProjectUsage(viewer.email) : 0;
  const demoProjectsRemaining =
    demoProjectLimit === null ? 0 : Math.max(0, demoProjectLimit - demoProjectsUsed);

  return {
    ...viewer,
    usagePolicy: buildUsagePolicy(viewer.role),
    demoProjectLimit,
    demoProjectsUsed,
    demoProjectsRemaining,
    canCreateSelfServeProject:
      demoProjectLimit !== null &&
      demoProjectsRemaining > 0 &&
      (viewer.role === 'trial' || viewer.role === 'beta_user'),
  };
}

async function getFeaturesGuideState(email, shouldShowGuide) {
  if (!email) {
    return {
      key: 'features_guide',
      shouldShow: false,
      completedAt: null,
    };
  }

  const { data, error } = await supabaseAdmin
    .from('user_feature_guides')
    .select('completed_at')
    .eq('email', email)
    .eq('guide_key', 'features_guide')
    .maybeSingle();

  if (error) {
    throw new Error(`Unable to load feature guide state: ${error.message}`);
  }

  return {
    key: 'features_guide',
    shouldShow: shouldShowGuide && !data?.completed_at,
    completedAt: data?.completed_at ?? null,
  };
}

async function buildAdminSnapshot(viewer) {
  assertPermission(viewer, 'canSeeAdminPanel', 'Admin console access is not enabled for this account.');

  const [grants, contacts, betaSignups, projects] = await Promise.all([
    viewer.canManageMembers ? listGrants() : Promise.resolve([]),
    viewer.canReviewRequests ? listContactRequests() : Promise.resolve([]),
    viewer.canReviewRequests ? listBetaSignups() : Promise.resolve([]),
    viewer.canManageProjects ? listProjects() : Promise.resolve([]),
  ]);

  return { grants, contacts, betaSignups, projects };
}

async function getProjectRecord(projectId) {
  const { data, error } = await supabaseAdmin
    .from('projects')
    .select('id, owner_email, project_kind')
    .eq('id', projectId)
    .single();

  if (error || !data) {
    const notFoundError = new Error('Project not found.');
    notFoundError.statusCode = 404;
    throw notFoundError;
  }

  return data;
}

function assertCanAccessProjectEditor(viewer, project) {
  if (viewer.canManageProjects) {
    return;
  }

  if (
    (viewer.role === 'trial' || viewer.role === 'beta_user') &&
    project.project_kind === 'demo' &&
    project.owner_email === viewer.email
  ) {
    return;
  }

  const error = new Error('This account cannot edit that project.');
  error.statusCode = 403;
  throw error;
}

const app = express();
app.use(
  cors({
    origin: [env.publicAppUrl, 'http://localhost:5173', 'http://127.0.0.1:5173'],
    credentials: false,
  }),
);
app.use(express.json({ limit: '2mb' }));
app.use(express.static(distDir));

app.use(async (request, _response, next) => {
  try {
    const token = readAccessToken(request);
    const { session, viewer } = await resolveViewer(token);
    request.sessionUser = session;
    request.viewer = viewer;
    next();
  } catch (error) {
    next(error);
  }
});

app.get('/api/health', (_request, response) => {
  response.json({ ok: true });
});

app.get('/api/bootstrap', async (request, response, next) => {
  try {
    const hydratedViewer = await hydrateViewer(request.viewer);
    const [projects, featuresGuide] = await Promise.all([
      hydratedViewer.canAccessDirectory ? listProjects() : Promise.resolve([]),
      getFeaturesGuideState(hydratedViewer.email, hydratedViewer.allowed),
    ]);

    response.json({
      app: {
        name: 'Morpheuse Wire',
        supportEmail: env.supportEmail,
        publicAppUrl: env.publicAppUrl,
      },
      lockoutMessage: env.lockoutMessage,
      permissionCatalog,
      viewer: hydratedViewer,
      projects,
      featuresGuide,
    });
  } catch (error) {
    next(error);
  }
});

app.post('/api/features-guide/complete', async (request, response, next) => {
  try {
    if (!request.viewer.email) {
      const error = new Error('Sign in before completing the feature guide.');
      error.statusCode = 401;
      throw error;
    }

    const { error } = await supabaseAdmin.from('user_feature_guides').upsert(
      {
        email: request.viewer.email,
        guide_key: 'features_guide',
        completed_at: new Date().toISOString(),
      },
      { onConflict: 'email,guide_key' },
    );

    if (error) {
      throw new Error(error.message);
    }

    response.status(204).end();
  } catch (error) {
    next(error);
  }
});

app.get('/api/admin/snapshot', async (request, response, next) => {
  try {
    response.json(await buildAdminSnapshot(request.viewer));
  } catch (error) {
    next(error);
  }
});

app.post('/api/admin/access-grants', async (request, response, next) => {
  try {
    assertPermission(
      request.viewer,
      'canManageMembers',
      'This account cannot manage member permissions or whitelist access.',
    );

    const email = String(request.body.email ?? '').trim().toLowerCase();
    const role = String(request.body.role ?? '').trim();
    const requestedHours = Number.parseInt(String(request.body.hours ?? ''), 10) || 24;
    const note = String(request.body.note ?? '').trim();
    const permissions = Array.isArray(request.body.permissions) ? request.body.permissions : [];

    if (!email) {
      const error = new Error('An email address is required.');
      error.statusCode = 400;
      throw error;
    }

    assertCanGrant(request.viewer, role, requestedHours);

    const payload = {
      email,
      role,
      permissions: request.viewer.isSuperAdmin
        ? resolveGrantPermissions(role, permissions)
        : resolveGrantPermissions(role, []),
      expires_at: parseGrantExpiry(role, requestedHours),
      granted_by_email: request.viewer.email,
      note,
      revoked_at: null,
    };

    const { data, error } = await supabaseAdmin
      .from('access_grants')
      .upsert(payload, { onConflict: 'email,role' })
      .select(
        'id, email, role, permissions, expires_at, granted_by_email, note, revoked_at, created_at',
      )
      .single();

    if (error || !data) {
      throw new Error(error?.message ?? 'Unable to create access grant.');
    }

    response.status(201).json({ grant: serializeGrant(data) });
  } catch (error) {
    next(error);
  }
});

app.post('/api/admin/access-grants/:grantId/permissions', async (request, response, next) => {
  try {
    if (!request.viewer.isSuperAdmin) {
      const error = new Error('Only super admins can change permission checklists.');
      error.statusCode = 403;
      throw error;
    }

    const requestedPermissions = Array.isArray(request.body.permissions) ? request.body.permissions : [];
    const { data: currentGrant, error: fetchError } = await supabaseAdmin
      .from('access_grants')
      .select('id, role, permissions')
      .eq('id', request.params.grantId)
      .single();

    if (fetchError || !currentGrant) {
      const error = new Error('Access grant not found.');
      error.statusCode = 404;
      throw error;
    }

    if (currentGrant.role === 'super_admin') {
      const error = new Error('Super admin permissions are fixed to the full checklist.');
      error.statusCode = 400;
      throw error;
    }

    const { data, error } = await supabaseAdmin
      .from('access_grants')
      .update({
        permissions: resolveGrantPermissions(currentGrant.role, requestedPermissions),
      })
      .eq('id', request.params.grantId)
      .select(
        'id, email, role, permissions, expires_at, granted_by_email, note, revoked_at, created_at',
      )
      .single();

    if (error || !data) {
      throw new Error(error?.message ?? 'Unable to update permissions.');
    }

    response.json({ grant: serializeGrant(data) });
  } catch (error) {
    next(error);
  }
});

app.post('/api/admin/access-grants/:grantId/revoke', async (request, response, next) => {
  try {
    assertPermission(
      request.viewer,
      'canManageMembers',
      'This account cannot revoke grants.',
    );

    const { data: currentGrant, error: fetchError } = await supabaseAdmin
      .from('access_grants')
      .select('id, role')
      .eq('id', request.params.grantId)
      .single();

    if (fetchError || !currentGrant) {
      const error = new Error('Access grant not found.');
      error.statusCode = 404;
      throw error;
    }

    if (currentGrant.role === 'admin' && !request.viewer.isSuperAdmin) {
      const error = new Error('Only a super admin can revoke another admin.');
      error.statusCode = 403;
      throw error;
    }

    if (!request.viewer.isSuperAdmin) {
      if (currentGrant.role === 'trial' && !request.viewer.canGrantTrialAccess) {
        const error = new Error('This admin does not have the advertising trials permission.');
        error.statusCode = 403;
        throw error;
      }

      if (
        ['beta_user', 'basic', 'premium', 'member'].includes(currentGrant.role) &&
        !request.viewer.canWhitelistMemberTiers
      ) {
        const error = new Error('This admin does not have front-house member tier permissions.');
        error.statusCode = 403;
        throw error;
      }

      if (!['trial', 'beta_user', 'basic', 'premium', 'member'].includes(currentGrant.role)) {
        const error = new Error('Only a super admin can revoke that access tier.');
        error.statusCode = 403;
        throw error;
      }
    }

    const { error } = await supabaseAdmin
      .from('access_grants')
      .update({ revoked_at: new Date().toISOString() })
      .eq('id', request.params.grantId);

    if (error) {
      throw new Error(error.message);
    }

    response.status(204).end();
  } catch (error) {
    next(error);
  }
});

app.post('/api/admin/projects', async (request, response, next) => {
  try {
    assertAllowed(request.viewer);

    const hydratedViewer = await hydrateViewer(request.viewer);
    const selfServeDemo = !hydratedViewer.canManageProjects && hydratedViewer.canCreateSelfServeProject;

    if (!hydratedViewer.canManageProjects && !selfServeDemo) {
      const error = new Error(
        hydratedViewer.role === 'trial' || hydratedViewer.role === 'beta_user'
          ? 'This account has no demo tokens left. Join beta/news updates for future allowance changes.'
          : 'Project creation is not enabled for this account.',
      );
      error.statusCode = 403;
      throw error;
    }

    const title = String(request.body.title ?? '').trim();
    const slug = slugify(String(request.body.slug ?? title));
    const tagline = String(request.body.tagline ?? '').trim();
    const summary = String(request.body.summary ?? '').trim();
    const featuredRank =
      selfServeDemo
        ? 800
        : Number.parseInt(String(request.body.featuredRank ?? '100'), 10) || 100;

    if (!title || !slug) {
      const error = new Error('Project title and slug are required.');
      error.statusCode = 400;
      throw error;
    }

    const projectPayload = {
      title,
      slug,
      tagline,
      summary,
      featured_rank: featuredRank,
      owner_email: selfServeDemo ? hydratedViewer.email : request.body.ownerEmail ?? null,
      project_kind: selfServeDemo ? 'demo' : 'standard',
      demo_token: selfServeDemo ? `demo_${crypto.randomUUID().replace(/-/g, '')}` : null,
    };

    const { data, error } = await supabaseAdmin
      .from('projects')
      .insert(projectPayload)
      .select(
        'id, slug, title, tagline, summary, cover_path, featured_rank, status, created_at, updated_at',
      )
      .single();

    if (error || !data) {
      throw new Error(error?.message ?? 'Unable to create project.');
    }

    response.status(201).json({
      project: await mapProject(data, 0),
    });
  } catch (error) {
    next(error);
  }
});

app.post('/api/admin/projects/:projectId/cover', upload.single('cover'), async (request, response, next) => {
  try {
    if (!request.file) {
      const error = new Error('A cover image file is required.');
      error.statusCode = 400;
      throw error;
    }

    const project = await getProjectRecord(request.params.projectId);
    assertCanAccessProjectEditor(request.viewer, project);

    const extension = inferExtension(request.file.originalname, request.file.mimetype);
    const storagePath = `projects/${request.params.projectId}/cover-${Date.now()}.${extension}`;
    const { error: uploadError } = await supabaseAdmin.storage
      .from(env.projectAssetBucket)
      .upload(storagePath, request.file.buffer, {
        contentType: request.file.mimetype,
        upsert: true,
      });

    if (uploadError) {
      throw new Error(`Unable to upload cover: ${uploadError.message}`);
    }

    const { error: projectError } = await supabaseAdmin
      .from('projects')
      .update({ cover_path: storagePath })
      .eq('id', request.params.projectId);

    if (projectError) {
      throw new Error(projectError.message);
    }

    await supabaseAdmin.from('project_assets').insert({
      project_id: request.params.projectId,
      storage_path: storagePath,
      asset_kind: 'cover',
      aspect_ratio: '16:10',
    });

    response.status(201).json({
      coverUrl: await signAssetUrl(storagePath),
      storagePath,
    });
  } catch (error) {
    next(error);
  }
});

app.post('/api/contact', async (request, response, next) => {
  try {
    const requesterEmail = String(request.body.email ?? request.viewer.email ?? '').trim().toLowerCase();
    const name = String(request.body.name ?? '').trim();
    const company = String(request.body.company ?? '').trim();
    const message = String(request.body.message ?? '').trim();

    if (!requesterEmail || !name || !message) {
      const error = new Error('Name, email, and message are required.');
      error.statusCode = 400;
      throw error;
    }

    const { data, error } = await supabaseAdmin
      .from('contact_requests')
      .insert({
        requester_email: requesterEmail,
        name,
        company,
        message,
        viewer_role: request.viewer.role,
      })
      .select('id, created_at')
      .single();

    if (error || !data) {
      throw new Error(error?.message ?? 'Unable to submit the access request.');
    }

    response.status(201).json({
      requestId: data.id,
      supportEmail: env.supportEmail,
      createdAt: data.created_at,
    });
  } catch (error) {
    next(error);
  }
});

app.post('/api/beta-signups', async (request, response, next) => {
  try {
    const requesterEmail = String(request.body.email ?? request.viewer.email ?? '').trim().toLowerCase();
    const name = String(request.body.name ?? '').trim();
    const company = String(request.body.company ?? '').trim();
    const interest = String(request.body.interest ?? '').trim();

    if (!requesterEmail || !name || !interest) {
      const error = new Error('Name, email, and beta interest are required.');
      error.statusCode = 400;
      throw error;
    }

    const { data, error } = await supabaseAdmin
      .from('beta_signups')
      .insert({
        requester_email: requesterEmail,
        name,
        company,
        interest,
        source_role: request.viewer.role,
      })
      .select('id, created_at')
      .single();

    if (error || !data) {
      throw new Error(error?.message ?? 'Unable to join the beta list.');
    }

    const { error: grantError } = await supabaseAdmin.from('access_grants').upsert(
      {
        email: requesterEmail,
        role: 'beta_user',
        permissions: resolveGrantPermissions('beta_user', []),
        expires_at: null,
        granted_by_email: request.viewer.email || 'beta_signup@houseepoch.local',
        note: 'Promoted via beta signup',
        revoked_at: null,
      },
      { onConflict: 'email,role' },
    );

    if (grantError) {
      throw new Error(grantError.message);
    }

    response.status(201).json({
      signupId: data.id,
      promotedRole: 'beta_user',
      createdAt: data.created_at,
    });
  } catch (error) {
    next(error);
  }
});

app.use((_request, response) => {
  response.sendFile(path.join(distDir, 'index.html'));
});

app.use((error, _request, response, _next) => {
  console.error(error);
  response.status(error.statusCode || 500).json({
    error: error.message || 'Unexpected server error.',
  });
});

syncBootstrapSuperAdmins()
  .catch((error) => {
    console.error('Bootstrap sync failed:', error);
  })
  .finally(() => {
    app.listen(env.port, () => {
      console.log(`Morpheuse Wire API listening on port ${env.port}`);
    });
  });
