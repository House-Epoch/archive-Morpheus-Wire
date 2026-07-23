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
# GitHub checkouts do not populate submodule trees, so restore the pin when the
# package is missing. Set service variable GITHUB_TOKEN (repo scope) so the
# private houseepoch/story-atom clone succeeds at build time.
#
# Railway Metal builders do NOT support BuildKit secret mounts
# (`--mount=type=secret` → "only type=cache is supported"). Also do NOT declare
# ARG GITHUB_TOKEN: Docker substitutes ARG values into the RUN instruction text
# and Railway logs that full instruction (token leak). Read the token from the
# build environment only (Railway injects service vars as ENV during build).
ARG STORY_ATOM_REF=bcb04577209847797adce516238108549ca68d1a
RUN set -eu; \
    if [ -f /app/vendors/story_atom/storyatom/__init__.py ]; then \
      echo "story_atom submodule already present"; \
    else \
      echo "story_atom submodule missing; cloning morpheus @ ${STORY_ATOM_REF}"; \
      rm -rf /app/vendors/story_atom; \
      TOKEN="${GITHUB_TOKEN:-${GH_TOKEN:-}}"; \
      if [ -z "$TOKEN" ]; then \
        echo "FATAL: vendors/story_atom empty and GITHUB_TOKEN not set." >&2; \
        echo "Railway does not checkout git submodules; set GITHUB_TOKEN on web/worker." >&2; \
        exit 1; \
      fi; \
      # Header auth keeps the token out of the remote URL string.
      git -c credential.helper= \
          -c "http.extraHeader=Authorization: Bearer ${TOKEN}" \
          clone --depth 1 -b morpheus \
          "https://github.com/houseepoch/story-atom.git" \
          /app/vendors/story_atom; \
      git -C /app/vendors/story_atom fetch --depth 1 origin "${STORY_ATOM_REF}" \
        && git -C /app/vendors/story_atom checkout -q "${STORY_ATOM_REF}" \
        || echo "warn: using morpheus tip (pin checkout failed)"; \
      rm -rf /app/vendors/story_atom/.git; \
    fi; \
    test -f /app/vendors/story_atom/storyatom/__init__.py \
      || (echo "FATAL: vendors/story_atom still missing after fetch" >&2; exit 1)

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
