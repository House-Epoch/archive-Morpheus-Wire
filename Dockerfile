FROM node:22-bookworm-slim AS frontend-build

# Railway passes the git commit sha in RAILWAY_GIT_COMMIT_SHA at build
# time. Forward it into this stage so vite.config.ts can bake
# __APP_COMMIT__ into the bundle (CONCURRENCY_ROADMAP E3). Without the
# ARG declaration the env is invisible to `npm run build:web` and the
# footer reads "dev" in prod. Local `docker build` without the flag
# falls back to "dev" via the vite config default.
ARG RAILWAY_GIT_COMMIT_SHA=""
ENV RAILWAY_GIT_COMMIT_SHA=${RAILWAY_GIT_COMMIT_SHA}

WORKDIR /app/apps/morpheus-studio
COPY apps/morpheus-studio/package.json apps/morpheus-studio/package-lock.json ./
RUN npm ci
COPY apps/morpheus-studio/ ./
RUN npm run build:web

FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MORPHEUSWIRE_WEB_DIST_DIR=/app/apps/morpheus-studio/dist \
    MORPHEUSWIRE_PROJECTS_ROOT=/data/projects \
    MORPHEUSWIRE_LOG_DIR=/data/logs \
    MORPHEUSWIRE_SERVICE_ROLE=web \
    PORT=8000

ENV MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE=full
# Spatial is opt-in (product default off). Enable with PREFERRED_SPATIAL=1 in
# the deploy env when SpatialLang previz is intentionally active.
ENV MORPHEUSWIRE_PREFERRED_SPATIAL=0
ENV MORPHEUSWIRE_SPATIAL_BACKEND=native3d
ENV MORPHEUSWIRE_NATIVE3D_REQUIRED=0
ENV MORPHEUSWIRE_FRAME_SPATIAL_REFERENCE=0
ENV MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE=0
ENV MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE=0
ENV MORPHEUSWIRE_PRIOR_FRAME_REF=1
ENV MORPHEUSWIRE_WORKFLOW_LEDGER=shadow
ENV MORPHEUSWIRE_STAGE_CONTRACTS_REQUIRED=1
ENV MORPHEUSWIRE_GRAPH_SCHEMA=5
ENV MORPHEUSWIRE_REQUIRE_INTERNAL_SHARED_SECRET=1
ENV MORPHEUSWIRE_IMPROVEMENT_CAPTURE=0
ENV MORPHEUSWIRE_FULL_PIPELINE_OBSERVABILITY=0
ENV MORPHEUSWIRE_FULL_PIPELINE_OUTPUTS_REPORTS=0

WORKDIR /app

# Native previs is NumPy/Pillow software rendering; no browser or Node runtime
# is needed in the backend image. libcairo2 remains for non-spatial SVG tools.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg curl git \
        fonts-liberation fonts-dejavu-core fonts-noto-core \
        libcairo2 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=frontend-build /app/apps/morpheus-studio/dist /app/apps/morpheus-studio/dist

# Story Atom is a git submodule (vendors/story_atom, branch morpheus). Railway
# and other hosts must clone with submodules (or bake them into the build
# context). Fail the image build early if the package is missing so atom
# outline / script / frames cannot ship a broken worker.
RUN test -f /app/vendors/story_atom/storyatom/__init__.py \
    || (echo "FATAL: vendors/story_atom is empty — enable git submodules in the deploy clone (see docs/VENDORS.md)" >&2; exit 1)

RUN chmod +x /app/bin/start-service.sh \
    && useradd --create-home --shell /bin/bash morpheuswire \
    && mkdir -p /data/projects /data/logs /data/tmp \
    && chown -R morpheuswire:morpheuswire /data /app

# Volumeless architecture: /data is ephemeral container disk only.
# All durable state lives in Supabase DB and Supabase Storage.
# Do NOT mount a persistent volume at /data.
USER morpheuswire

EXPOSE 8000

CMD ["/app/bin/start-service.sh"]
