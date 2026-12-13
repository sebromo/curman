# syntax=docker/dockerfile:1
FROM node:24-alpine AS build
WORKDIR /build
# Carbon packages ship an IBM telemetry collector; CurMan opts out (see docs/DESIGN-SYSTEM.md).
ENV IBM_TELEMETRY_DISABLED=true
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:stable-alpine AS runtime
COPY docker/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY docker/nginx/security-headers.conf docker/nginx/spa-csp.conf /etc/nginx/snippets/
COPY --from=build /build/dist /usr/share/nginx/html
EXPOSE 8080
