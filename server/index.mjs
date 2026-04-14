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
import { enqueueJob, JOB_TYPES, listJobs } from './jobs.mjs';
import { buildPageResult, parsePagination } from './pagination.mjs';
import { permissionCatalog, resolveGrantPermissions } from './permissions.mjs';
import { enforceRateLimit } from './rate-limit.mjs';
import { supabaseAdmin } from './supabase.mjs';
import { startWorkerLoop } from './worker.mjs';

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

function normalizeEmail(email) {
  return String(email ?? '').trim().toLowerCase();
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

async function getAssetUrl(storagePath) {
  if (!storagePath) {
    return null;
  }

  if (env.assetPublicUrls) {
    const { data } = supabaseAdmin.storage.from(env.projectAssetBucket).getPublicUrl(storagePath);
    return data.publicUrl;
  }

  const { data, error } = await supabaseAdmin.storage
    .from(env.projectAssetBucket)
    .createSignedUrl(storagePath, env.assetSignedUrlTtlSeconds);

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
    coverUrl: await getAssetUrl(project.cover_path),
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

async function listProjectsPage({ page, pageSize }) {
  const { from, to } = parsePagination({ page, pageSize });
  const { data, error, count } = await supabaseAdmin
    .from('projects')
    .select(
      'id, slug, title, tagline, summary, cover_path, featured_rank, status, created_at, updated_at',
      { count: 'exact' },
    )
    .eq('status', 'active')
    .order('featured_rank', { ascending: true })
    .order('updated_at', { ascending: false })
    .range(from, to);

  if (error) {
    throw new Error(`Unable to load projects: ${error.message}`);
  }

  return buildPageResult(
    await Promise.all((data ?? []).map((project, index) => mapProject(project, from + index))),
    page,
    pageSize,
    count ?? 0,
  );
}

async function listGrants({ page, pageSize }) {
  const { from, to } = parsePagination({ page, pageSize });
  const { data, error, count } = await supabaseAdmin
    .from('access_grants')
    .select(
      'id, email, role, permissions, expires_at, granted_by_email, note, revoked_at, created_at',
      { count: 'exact' },
    )
    .order('created_at', { ascending: false })
    .range(from, to);

  if (error) {
    throw new Error(`Unable to load grants: ${error.message}`);
  }

  return buildPageResult((data ?? []).map(serializeGrant), page, pageSize, count ?? 0);
}

function serializeContactRequest(item) {
  return {
    id: item.id,
    requesterEmail: item.requester_email,
    name: item.name,
    company: item.company ?? '',
    message: item.message,
    viewerRole: item.viewer_role ?? 'locked',
    status: item.status,
    createdAt: item.created_at,
  };
}

async function listContactRequests({ page, pageSize }) {
  const { from, to } = parsePagination({ page, pageSize });
  const { data, error, count } = await supabaseAdmin
    .from('contact_requests')
    .select('id, requester_email, name, company, message, viewer_role, status, created_at', {
      count: 'exact',
    })
    .order('created_at', { ascending: false })
    .range(from, to);

  if (error) {
    throw new Error(`Unable to load contact requests: ${error.message}`);
  }

  return buildPageResult((data ?? []).map(serializeContactRequest), page, pageSize, count ?? 0);
}

function serializeBetaSignup(item) {
  return {
    id: item.id,
    requesterEmail: item.requester_email,
    name: item.name,
    company: item.company ?? '',
    interest: item.interest,
    sourceRole: item.source_role ?? 'locked',
    status: item.status,
    createdAt: item.created_at,
  };
}

async function listBetaSignups({ page, pageSize }) {
  const { from, to } = parsePagination({ page, pageSize });
  const { data, error, count } = await supabaseAdmin
    .from('beta_signups')
    .select('id, requester_email, name, company, interest, source_role, status, created_at', {
      count: 'exact',
    })
    .order('created_at', { ascending: false })
    .range(from, to);

  if (error) {
    throw new Error(`Unable to load beta signups: ${error.message}`);
  }

  return buildPageResult((data ?? []).map(serializeBetaSignup), page, pageSize, count ?? 0);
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

async function lookupAuthUserByEmail(email) {
  let page = 1;
  const perPage = 1000;

  while (true) {
    const { data, error } = await supabaseAdmin.auth.admin.listUsers({ page, perPage });
    if (error) {
      throw new Error(`Unable to check auth users: ${error.message}`);
    }

    const users = data?.users ?? [];
    const match = users.find((user) => normalizeEmail(user.email) === email);
    if (match) {
      return match;
    }

    if (!data?.nextPage || users.length < perPage) {
      return null;
    }

    page = data.nextPage;
  }
}

async function getAuthEmailStatus(email) {
  const [user, grantResult, contactResult, betaResult] = await Promise.all([
    lookupAuthUserByEmail(email),
    supabaseAdmin
      .from('access_grants')
      .select('id', { head: true, count: 'exact' })
      .eq('email', email)
      .is('revoked_at', null),
    supabaseAdmin
      .from('contact_requests')
      .select('id', { head: true, count: 'exact' })
      .eq('requester_email', email),
    supabaseAdmin
      .from('beta_signups')
      .select('id', { head: true, count: 'exact' })
      .eq('requester_email', email),
  ]);

  if (grantResult.error) {
    throw new Error(`Unable to check grants: ${grantResult.error.message}`);
  }
  if (contactResult.error) {
    throw new Error(`Unable to check contact requests: ${contactResult.error.message}`);
  }
  if (betaResult.error) {
    throw new Error(`Unable to check beta signups: ${betaResult.error.message}`);
  }

  const hasAccount = Boolean(user);

  return {
    email,
    hasAccount,
    hasGrant: (grantResult.count ?? 0) > 0,
    hasPendingRequest: (contactResult.count ?? 0) > 0,
    hasBetaSignup: (betaResult.count ?? 0) > 0,
    recommendedFlow: hasAccount ? 'sign_in' : 'sign_up',
  };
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

  const previewPageSize = 25;
  const [grantsPage, contactsPage, betaSignupsPage, projectsPage, jobsPage] = await Promise.all([
    viewer.canManageMembers
      ? listGrants({ page: 1, pageSize: previewPageSize })
      : Promise.resolve(buildPageResult([], 1, previewPageSize, 0)),
    viewer.canReviewRequests
      ? listContactRequests({ page: 1, pageSize: previewPageSize })
      : Promise.resolve(buildPageResult([], 1, previewPageSize, 0)),
    viewer.canReviewRequests
      ? listBetaSignups({ page: 1, pageSize: previewPageSize })
      : Promise.resolve(buildPageResult([], 1, previewPageSize, 0)),
    viewer.canManageProjects
      ? listProjectsPage({ page: 1, pageSize: previewPageSize })
      : Promise.resolve(buildPageResult([], 1, previewPageSize, 0)),
    viewer.canReviewRequests
      ? listJobs({ page: 1, pageSize: previewPageSize })
      : Promise.resolve(buildPageResult([], 1, previewPageSize, 0)),
  ]);

  return {
    grants: grantsPage.items,
    grantsPagination: grantsPage.pagination,
    contacts: contactsPage.items,
    contactsPagination: contactsPage.pagination,
    betaSignups: betaSignupsPage.items,
    betaSignupsPagination: betaSignupsPage.pagination,
    projects: projectsPage.items,
    projectsPagination: projectsPage.pagination,
    jobs: jobsPage.items,
    jobsPagination: jobsPage.pagination,
  };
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
app.set('trust proxy', true);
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
  response.json({ ok: true, mode: env.serviceMode });
});

app.get('/api/auth/email-status', async (request, response, next) => {
  try {
    const email = normalizeEmail(request.query.email);
    if (!email || !email.includes('@')) {
      const error = new Error('A valid email address is required.');
      error.statusCode = 400;
      throw error;
    }

    response.json(await getAuthEmailStatus(email));
  } catch (error) {
    next(error);
  }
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

app.get('/api/projects', async (request, response, next) => {
  try {
    const hydratedViewer = await hydrateViewer(request.viewer);
    assertPermission(
      hydratedViewer,
      'canAccessDirectory',
      'This account cannot browse the project directory.',
    );

    const pagination = parsePagination(request.query);
    response.json(await listProjectsPage(pagination));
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

app.get('/api/admin/grants', async (request, response, next) => {
  try {
    assertPermission(
      request.viewer,
      'canManageMembers',
      'This account cannot review access grants.',
    );
    response.json(await listGrants(parsePagination(request.query)));
  } catch (error) {
    next(error);
  }
});

app.get('/api/admin/contact-requests', async (request, response, next) => {
  try {
    assertPermission(
      request.viewer,
      'canReviewRequests',
      'This account cannot review contact requests.',
    );
    response.json(await listContactRequests(parsePagination(request.query)));
  } catch (error) {
    next(error);
  }
});

app.get('/api/admin/beta-signups', async (request, response, next) => {
  try {
    assertPermission(
      request.viewer,
      'canReviewRequests',
      'This account cannot review beta signups.',
    );
    response.json(await listBetaSignups(parsePagination(request.query)));
  } catch (error) {
    next(error);
  }
});

app.get('/api/admin/jobs', async (request, response, next) => {
  try {
    assertPermission(
      request.viewer,
      'canReviewRequests',
      'This account cannot review queued jobs.',
    );
    response.json(
      await listJobs({
        ...parsePagination(request.query),
        status: typeof request.query.status === 'string' ? request.query.status : null,
        jobType: typeof request.query.jobType === 'string' ? request.query.jobType : null,
      }),
    );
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

    await enforceRateLimit(request, response, {
      action: selfServeDemo ? 'self_serve_project_create' : 'admin_project_create',
      limit: env.projectCreateRateLimitMax,
      windowSeconds: env.projectCreateRateLimitWindowSeconds,
    });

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

    await enforceRateLimit(request, response, {
      action: 'project_cover_upload',
      limit: env.coverUploadRateLimitMax,
      windowSeconds: env.coverUploadRateLimitWindowSeconds,
    });

    const extension = inferExtension(request.file.originalname, request.file.mimetype);
    const storagePath = `projects/${request.params.projectId}/cover-${Date.now()}.${extension}`;
    const { error: uploadError } = await supabaseAdmin.storage
      .from(env.projectAssetBucket)
      .upload(storagePath, request.file.buffer, {
        cacheControl: env.assetCacheControl,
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
      coverUrl: await getAssetUrl(storagePath),
      storagePath,
    });
  } catch (error) {
    next(error);
  }
});

app.post('/api/contact', async (request, response, next) => {
  try {
    await enforceRateLimit(request, response, {
      action: 'contact_request',
      limit: env.contactRateLimitMax,
      windowSeconds: env.contactRateLimitWindowSeconds,
      includeAdmins: true,
    });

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

    const queuedJob = await enqueueJob({
      jobType: JOB_TYPES.contactRequestCreated,
      jobGroup: 'support',
      sourceTable: 'contact_requests',
      sourceId: data.id,
      priority: 25,
      payload: {
        contactRequestId: data.id,
        requesterEmail,
      },
    });

    response.status(201).json({
      requestId: data.id,
      jobId: queuedJob.id,
      supportEmail: env.supportEmail,
      createdAt: data.created_at,
    });
  } catch (error) {
    next(error);
  }
});

app.post('/api/beta-signups', async (request, response, next) => {
  try {
    await enforceRateLimit(request, response, {
      action: 'beta_signup',
      limit: env.betaSignupRateLimitMax,
      windowSeconds: env.betaSignupRateLimitWindowSeconds,
      includeAdmins: true,
    });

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

    const queuedJob = await enqueueJob({
      jobType: JOB_TYPES.betaSignupCreated,
      jobGroup: 'support',
      sourceTable: 'beta_signups',
      sourceId: data.id,
      priority: 20,
      payload: {
        betaSignupId: data.id,
        requesterEmail,
      },
    });

    response.status(201).json({
      signupId: data.id,
      jobId: queuedJob.id,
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
  if (error.retryAfterSeconds) {
    response.setHeader('Retry-After', String(error.retryAfterSeconds));
  }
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
      if (env.enableInlineWorker) {
        void startWorkerLoop()
          .then(() => {
            console.log('Inline worker loop exited.');
          })
          .catch((error) => {
            console.error('Inline worker loop failed:', error);
          });
      }
    });
  });
