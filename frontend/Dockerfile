# Frontend image: build the SPA, then serve the static build behind nginx.
#
# The SPA always calls the API through a relative path (/api/v1/...), so the
# build needs no API URL. The only build arguments are the optional login of the
# public read-only demo account: empty values hide the demo button.

# ---- stage 1: build --------------------------------------------------------
FROM node:22-alpine AS build

WORKDIR /app

# Corepack downloads the pnpm version pinned by package.json, without prompting.
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable

# Dependencies first, so the layer is cached until the lockfile changes.
# Build tooling lives in devDependencies, so nothing may be pruned here.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY . .
# The demo login is public by design (a documented viewer that cannot change
# anything), so baking it into the bundle and the image history is acceptable.
ARG VITE_PUBLIC_DEMO_EMAIL=""
ARG VITE_PUBLIC_DEMO_PASSWORD=""
RUN VITE_PUBLIC_DEMO_EMAIL="$VITE_PUBLIC_DEMO_EMAIL" VITE_PUBLIC_DEMO_PASSWORD="$VITE_PUBLIC_DEMO_PASSWORD" pnpm build

# ---- stage 2: serve --------------------------------------------------------
FROM nginx:1.27-alpine AS runtime

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY nginx-security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
