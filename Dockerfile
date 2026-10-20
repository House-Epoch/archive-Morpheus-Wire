FROM node:22-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --workspaces=false
COPY service ./service
COPY config ./config
COPY skill ./skill
CMD ["node", "service/server.mjs"]
