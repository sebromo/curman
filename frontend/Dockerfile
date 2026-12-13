# syntax=docker/dockerfile:1
FROM node:24-alpine AS build
WORKDIR /build
# Carbon packages ship an IBM telemetry collector; CurMan opts out (see docs/DESIGN-SYSTEM.md).
ENV IBM_TELEMETRY_DISABLED=true
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Official Nginx image, run unprivileged (uid 101, port 8080) through docker/nginx/nginx.conf.
# nginxinc/nginx-unprivileged was dropped: its releases lag nginx security fixes.
FROM nginx:stable-alpine AS runtime
# Apply Alpine security fixes published after the base image was built.
RUN apk upgrade --no-cache
COPY docker/nginx/nginx.conf /etc/nginx/nginx.conf
COPY docker/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY docker/nginx/security-headers.conf docker/nginx/spa-csp.conf /etc/nginx/snippets/
COPY --from=build /build/dist /usr/share/nginx/html
USER 101
EXPOSE 8080
