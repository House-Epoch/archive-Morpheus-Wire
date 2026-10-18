FROM node:22-alpine
WORKDIR /app
COPY service ./service
COPY skill ./skill
CMD ["node", "service/server.mjs"]
