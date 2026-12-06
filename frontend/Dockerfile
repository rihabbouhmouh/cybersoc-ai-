# syntax=docker/dockerfile:1
# CyberSOC AI frontend (Student 4): build the React app, then serve it with nginx.
# Build from the frontend folder, using the Node major version from frontend/.node-version:
#   cd frontend
#   docker build --build-arg NODE_VERSION=<same as .node-version> -t cybersoc-frontend .
ARG NODE_VERSION=22

# ---- build -------------------------------------------------------------------------
FROM node:${NODE_VERSION}-alpine AS build
WORKDIR /app
RUN corepack enable || npm install -g pnpm
COPY package.json pnpm-lock.yaml .node-version ./
COPY scripts scripts
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

# ---- serve -------------------------------------------------------------------------
# nginx-unprivileged runs as a non-root user and listens on 8080.
FROM nginxinc/nginx-unprivileged:1.27-alpine
# Files in /etc/nginx/templates are filled with environment variables at start.
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html

# Where /api (and the live-events WebSocket) is forwarded. In Compose: the backend service name.
ENV BACKEND_URL=http://backend:8000
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1
