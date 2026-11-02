FROM node:24-alpine AS widget
WORKDIR /build
COPY display/graph-navigator ./display/graph-navigator
RUN npm ci --prefix display/graph-navigator --workspaces=false
RUN cd display/graph-navigator && npx vite build --config vite.sdk.config.ts && node sdk/build-html.mjs

FROM node:22-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --workspaces=false
COPY service ./service
COPY config ./config
COPY skill ./skill
COPY pregraph ./pregraph
COPY skills ./skills
COPY --from=widget /build/dist ./dist
COPY test ./test
RUN npm test && rm -rf test && npm prune --omit=dev --workspaces=false
CMD ["node","service/server.mjs"]
