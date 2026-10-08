FROM node:22-bookworm-slim AS frontend-build

# Railway passes the git commit sha in RAILWAY_GIT_COMMIT_SHA at build
# time. Forward it into this stage so vite.config.ts can bake
# __APP_COMMIT__ into the bundle (CONCURRENCY_ROADMAP E3). Without the
# ARG declaration the env is invisible to `npm run build:web` and the
# footer reads "dev" in prod. Local `docker build` without the flag
# falls back to "dev" via the vite config default.
ARG RAILWAY_GIT_COMMIT_SHA=""
ENV RAILWAY_GIT_COMMIT_SHA=${RAILWAY_GIT_COMMIT_SHA}
# CLI artifact deploys use the same explicit revision for UI and job routing.
ARG MORPHEUSWIRE_BUILD_REVISION=""
ENV MORPHEUSWIRE_BUILD_REVISION=${MORPHEUSWIRE_BUILD_REVISION}

WORKDIR /app/apps/morpheus-studio
COPY apps/morpheus-studio/package.json apps/morpheus-studio/package-lock.json ./
RUN npm ci
COPY apps/morpheus-studio/ ./
RUN npm run build:web

# One interpreter everywhere (docs/01-architecture/Reliability Contract.md rule 7):
# the worker, the sidecar, the Story Atom subprocess and the local test suite
# all run CPython 3.12. Live 0823 lost two atom_outline jobs to a 3.12-only
# f-string that this image, then on 3.11, refused to parse.
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MORPHEUSWIRE_WEB_DIST_DIR=/app/apps/morpheus-studio/dist \
    MORPHEUSWIRE_PROJECTS_ROOT=/tmp/morpheuswire/projects \
    MORPHEUSWIRE_LOG_DIR=/tmp/morpheuswire/logs \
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

# Runtime contracts, audiovisual evidence and legal documents must survive
# Docker filtering even though the repository documentation vault is removed.
RUN test -f /app/agent_prompts/runtime-ms-handoff/contracts/director-prompt-release.json \
    && test -f /app/agent_prompts/runtime-ms-handoff/amendments/video-tools-v2/release.json \
    && test -f /app/pipeline/directing/data/ms-full-av-primary-evidence.json \
    && test -f /app/legal/privacy-policy.md

# Story Atom is a git submodule (vendors/story_atom, branch main). Railway
# GitHub checkouts do not populate submodule trees, so restore the pin when the
# package is missing. Set service variable GITHUB_TOKEN (repo scope) so the
# private houseepoch/story-atom clone succeeds at build time.
#
# Railway Metal builders do NOT support BuildKit secret mounts
# (`--mount=type=secret` → "only type=cache is supported"). Service variables
# are only visible to this RUN when declared as ARG (Railway maps matching
# vars → build-args). Use GitHub's x-access-token HTTPS form — Bearer
# extraHeader fails on Metal with "could not read Username for https://github.com".
# Pin source of truth: vendors/STORY_ATOM_REF (kept equal to the submodule
# gitlink by tests/test_story_atom_vendor_pin.py). Leave this ARG empty so the
# restore helper reads that file; a Railway STORY_ATOM_REF variable still wins.
ARG STORY_ATOM_REF=
ARG GITHUB_TOKEN
ARG GH_TOKEN
COPY scripts/restore_story_atom.sh /tmp/restore_story_atom.sh
RUN chmod +x /tmp/restore_story_atom.sh \
    && /tmp/restore_story_atom.sh \
    && rm -f /tmp/restore_story_atom.sh

# Fail the image build if Docker filtering removed a required director leaf,
# input contract or schema. Local-checkout success is not sufficient.
RUN python -c "from pipeline.directing.prompts import verify_release; verify_release()"
RUN python -c "from pipeline.directing.av_profiles import AV, AUDIO, profile; profile(AV); profile(AUDIO)"

RUN chmod +x /app/bin/start-service.sh \
    && useradd --create-home --shell /bin/bash morpheuswire \
    && mkdir -p /tmp/morpheuswire/projects /tmp/morpheuswire/logs /tmp/morpheuswire/tmp \
    && chown -R morpheuswire:morpheuswire /tmp/morpheuswire /app

# Volumeless architecture: /tmp/morpheuswire is ephemeral container scratch only.
# All durable state lives in Supabase DB and Supabase Storage.
# Do NOT mount a persistent volume at /data.
USER morpheuswire

EXPOSE 8000

CMD ["/app/bin/start-service.sh"]
