# syntax=docker/dockerfile:1.7
# Two targets:
#   dev   – Vite dev server with hot reload (used by docker-compose)
#   prod  – static build served by nginx (used in the cloud, Phase 12)
FROM node:24-bookworm-slim AS base
ENV PNPM_HOME=/pnpm PATH="/pnpm:$PATH"
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
# Install the exact pnpm version pinned in package.json ("packageManager").
# Uses npm rather than corepack, which Node 25+ no longer ships.
RUN npm install -g "$(node -p "require('./package.json').packageManager")"
RUN --mount=type=cache,id=pnpm,target=/pnpm/store pnpm install --frozen-lockfile

FROM base AS dev
COPY . .
EXPOSE 5173
CMD ["pnpm", "dev", "--host", "0.0.0.0"]

FROM base AS build
COPY . .
RUN pnpm build

FROM nginx:1.29-alpine AS prod
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
