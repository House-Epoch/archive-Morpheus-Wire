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

# ── Directional engine JS deps ───────────────────────────────────────────────
# Build the engine's node_modules (three + puppeteer — a MANDATORY dependency:
# the 3D camera-POV previsual is a core feature, not an opt-in). Chromium is
# installed via apt in the runtime stage, so skip puppeteer's own ~300MB browser
# download here (PUPPETEER_SKIP_DOWNLOAD); puppeteer drives the system chromium
# via PUPPETEER_EXECUTABLE_PATH at runtime.
FROM node:22-bookworm-slim AS engine-build
ENV PUPPETEER_SKIP_DOWNLOAD=1
WORKDIR /app/pipeline/directional/js
COPY pipeline/directional/js/package.json pipeline/directional/js/package-lock.json* ./
RUN npm ci --omit=dev --no-audit --no-fund \
    || npm install --omit=dev --no-audit --no-fund

FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MORPHEUSWIRE_WEB_DIST_DIR=/app/apps/morpheus-studio/dist \
    MORPHEUSWIRE_PROJECTS_ROOT=/data/projects \
    MORPHEUSWIRE_LOG_DIR=/data/logs \
    MORPHEUSWIRE_SERVICE_ROLE=web \
    PORT=8000 \
    PUPPETEER_SKIP_DOWNLOAD=1 \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium

# Frame conditioning default: drop the directional camera-POV previs from each
# frame's reference_images so the LOCATION reference is the dominant (image #1)
# conditioning signal and backgrounds stay locked to the canonical room. The
# previs render still runs for storyboarding — this only removes it as an image
# input. Overridable from the Railway dashboard if a project wants the previs back.
ENV MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE=0

WORKDIR /app

# ffmpeg/curl/git as before; chromium = the browser the directional engine's
# render_capture drives via puppeteer; libcairo2 = cairosvg's native lib (the
# SVG-raster fallback when Chromium/3D is unavailable). chromium also pulls the
# shared libs (libstdc++6 etc.) the copied node binary needs.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg curl git \
        chromium \
        fonts-liberation fonts-dejavu-core fonts-noto-core \
        libcairo2 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Node runtime + the directional engine's JS deps, so the engine actually RUNS
# in prod (solve + SVG render via node; 3D camera-POV via chromium). engine.py
# finds `node` on PATH; puppeteer uses PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium.
COPY --from=engine-build /usr/local/bin/node /usr/local/bin/node

COPY . .
COPY --from=frontend-build /app/apps/morpheus-studio/dist /app/apps/morpheus-studio/dist
COPY --from=engine-build /app/pipeline/directional/js/node_modules /app/pipeline/directional/js/node_modules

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
