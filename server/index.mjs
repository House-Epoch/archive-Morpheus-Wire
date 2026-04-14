import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express from 'express';
import cors from 'cors';
import multer from 'multer';
import { env, assertServerEnv } from './env.mjs';
import {
  assertAdmin,
  assertAllowed,
  assertCanGrant,
  parseGrantExpiry,
  resolveViewer,
  serializeGrant,
  syncBootstrapSuperAdmins,
} from './access.mjs';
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

async function listProjects() {
  const { data, error } = await supabaseAdmin
    .from('projects')
    .select('id, slug, title, tagline, summary, cover_path, featured_rank, status, created_at, updated_at')
    .eq('status', 'active')
    .order('featured_rank', { ascending: true })
    .order('updated_at', { ascending: false });

  if (error) {
    throw new Error(`Unable to load projects: ${error.message}`);
  }

  return Promise.all(
    (data ?? []).map(async (project, index) => ({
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
    })),
  );
}

async function listGrants() {
  const { data, error } = await supabaseAdmin
    .from('access_grants')
    .select('id, email, role, expires_at, granted_by_email, note, revoked_at, created_at')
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

async function buildAdminSnapshot() {
  const [grants, contacts, projects] = await Promise.all([listGrants(), listContactRequests(), listProjects()]);
  return { grants, contacts, projects };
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
    const projects = request.viewer.allowed ? await listProjects() : [];
    response.json({
      app: {
        name: 'Morpheuse Wire',
        supportEmail: env.supportEmail,
        publicAppUrl: env.publicAppUrl,
      },
      lockoutMessage: env.lockoutMessage,
      viewer: request.viewer,
      projects,
    });
  } catch (error) {
    next(error);
  }
});

app.get('/api/admin/snapshot', async (request, response, next) => {
  try {
    assertAdmin(request.viewer);
    response.json(await buildAdminSnapshot());
  } catch (error) {
    next(error);
  }
});

app.post('/api/admin/access-grants', async (request, response, next) => {
  try {
    assertAdmin(request.viewer);

    const email = String(request.body.email ?? '').trim().toLowerCase();
    const role = String(request.body.role ?? '').trim();
    const requestedHours = Number.parseInt(String(request.body.hours ?? ''), 10) || 24;
    const note = String(request.body.note ?? '').trim();

    if (!email) {
      const error = new Error('An email address is required.');
      error.statusCode = 400;
      throw error;
    }

    assertCanGrant(request.viewer, role, requestedHours);

    const payload = {
      email,
      role,
      expires_at: parseGrantExpiry(role, requestedHours),
      granted_by_email: request.viewer.email,
      note,
      revoked_at: null,
    };

    const { data, error } = await supabaseAdmin
      .from('access_grants')
      .upsert(payload, { onConflict: 'email,role' })
      .select('id, email, role, expires_at, granted_by_email, note, revoked_at, created_at')
      .single();

    if (error || !data) {
      throw new Error(error?.message ?? 'Unable to create access grant.');
    }

    response.status(201).json({ grant: serializeGrant(data) });
  } catch (error) {
    next(error);
  }
});

app.post('/api/admin/access-grants/:grantId/revoke', async (request, response, next) => {
  try {
    assertAdmin(request.viewer);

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
    assertAdmin(request.viewer);
    assertAllowed(request.viewer);

    const title = String(request.body.title ?? '').trim();
    const slug = slugify(String(request.body.slug ?? title));
    const tagline = String(request.body.tagline ?? '').trim();
    const summary = String(request.body.summary ?? '').trim();
    const featuredRank = Number.parseInt(String(request.body.featuredRank ?? '100'), 10) || 100;

    if (!title || !slug) {
      const error = new Error('Project title and slug are required.');
      error.statusCode = 400;
      throw error;
    }

    const { data, error } = await supabaseAdmin
      .from('projects')
      .insert({
        title,
        slug,
        tagline,
        summary,
        featured_rank: featuredRank,
      })
      .select('id, slug, title, tagline, summary, cover_path, featured_rank, status, created_at, updated_at')
      .single();

    if (error || !data) {
      throw new Error(error?.message ?? 'Unable to create project.');
    }

    response.status(201).json({
      project: {
        id: data.id,
        slug: data.slug,
        title: data.title,
        tagline: data.tagline ?? '',
        summary: data.summary ?? '',
        coverUrl: await signAssetUrl(data.cover_path),
        fallbackCoverUrl: fallbackCovers[0],
        featuredRank: data.featured_rank ?? 100,
        updatedAt: data.updated_at,
        createdAt: data.created_at,
      },
    });
  } catch (error) {
    next(error);
  }
});

app.post('/api/admin/projects/:projectId/cover', upload.single('cover'), async (request, response, next) => {
  try {
    assertAdmin(request.viewer);
    if (!request.file) {
      const error = new Error('A cover image file is required.');
      error.statusCode = 400;
      throw error;
    }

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

app.get('*', (_request, response) => {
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
