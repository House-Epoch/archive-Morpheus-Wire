FROM node:24-alpine AS widget
WORKDIR /build
COPY display/graph-navigator ./display/graph-navigator
RUN npm ci --prefix display/graph-navigator --workspaces=false
RUN cd display/graph-navigator && npx vite build --config vite.sdk.config.ts && node sdk/build-html.mjs && npx vite build --config vite.module.config.ts

FROM node:22-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --workspaces=false
COPY service ./service
COPY config ./config
COPY skill ./skill
COPY pregraph ./pregraph
COPY hybrid ./hybrid
COPY skills ./skills
COPY --from=widget /build/dist ./dist
COPY test ./test
COPY scripts ./scripts
COPY docs ./docs
COPY supabase ./supabase
COPY test-plugin ./test-plugin
COPY chatgpt-plugin ./chatgpt-plugin
COPY AGENTS.md README.package.md ./
RUN npm test && rm -rf test scripts docs supabase test-plugin chatgpt-plugin AGENTS.md README.package.md && npm prune --omit=dev --workspaces=false
CMD ["node","service/server.mjs"]
