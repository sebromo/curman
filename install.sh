#!/usr/bin/env bash
# Installs, updates and runs CurMan with Docker Compose on this machine.
#
#   ./install.sh            first run: asks a few questions, builds, starts, creates the administrator
#   ./install.sh update     after `git pull`: rebuilds, migrates, restarts, cleans up
#   ./install.sh start | stop | restart | status | logs [service] | admin | cleanup
#
# Nothing is left behind by the build: images are built on a temporary builder that belongs only
# to CurMan and is deleted afterwards (with its whole cache), and the images replaced by an update
# are removed. Only what runs stays on disk: the CurMan images, PostgreSQL and the data volumes.
# Build caches of other projects on this machine are never touched.
#
# Behind a TLS-inspecting or explicit proxy, see CURMAN_BUILDKIT_IMAGE and CURMAN_BUILDER_OPTS below.
# Unattended install: set CURMAN_PUBLIC_ORIGIN (and optionally CURMAN_HTTP_PORT, CURMAN_TIME_ZONE,
# CURMAN_ADMIN_USERNAME, CURMAN_ADMIN_EMAIL, CURMAN_ADMIN_PASSWORD) and run with stdin closed.
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$ROOT/.env"
BUILDER="curman-install"
# Behind a TLS-inspecting proxy, point this at a BuildKit image that trusts the proxy's CA.
BUILDKIT_IMAGE="${CURMAN_BUILDKIT_IMAGE:-moby/buildkit:buildx-stable-1}"
# Extra `docker buildx create` options, e.g. "--driver-opt env.HTTPS_PROXY=http://proxy:3128".
read -r -a BUILDER_OPTS <<<"${CURMAN_BUILDER_OPTS:-}"
APP_SERVICES=(app web)

fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }
interactive() { [[ -t 0 ]]; }

# Compose reads compose.yaml (or COMPOSE_FILE, if set) and .env from the repository root.
compose() { (cd "$ROOT" && docker compose "$@"); }

require_docker() {
  command -v docker >/dev/null 2>&1 || fail "Install Docker Engine with the Compose and Buildx plugins first."
  docker info >/dev/null 2>&1 || fail "Docker is installed but its daemon is not running (or you lack permission)."
  docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 is required (the 'docker compose' plugin)."
  docker buildx version >/dev/null 2>&1 || fail "Docker Buildx is required (the 'docker buildx' plugin)."
}

require_installation() {
  [[ -f "$ENV_FILE" ]] || fail "CurMan is not installed here yet. Run ./install.sh first."
}

# --- Configuration ---------------------------------------------------------------------------

random_secret() { # random_secret <bytes>: URL-safe text, no Python needed
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -base64 "$1"
  else
    head -c "$1" /dev/urandom | base64
  fi | tr -d '\n/+='
}

ask() { # ask <prompt> <default>: prints the answer (the default when empty or unattended)
  local answer=""
  if interactive; then read -r -p "$1 [$2]: " answer; fi
  printf '%s' "${answer:-$2}"
}

write_env() {
  local origin="${CURMAN_PUBLIC_ORIGIN:-}" port="${CURMAN_HTTP_PORT:-}" tz="${CURMAN_TIME_ZONE:-}"
  local host insecure=false
  say "CurMan setup. Press Enter to accept the value in brackets."
  while :; do
    origin="$(ask "Address people will type in the browser" "${origin:-http://localhost:8090}")"
    origin="${origin%/}"
    [[ "$origin" =~ ^https?://[A-Za-z0-9.-]+(:[0-9]+)?$ ]] && break
    say "Use the form https://quality.example.edu or http://localhost:8090 (no path)."
    interactive || fail "CURMAN_PUBLIC_ORIGIN is not a valid address: $origin"
    origin=""
  done
  host="${origin#*://}"; host="${host%%:*}"
  port="$(ask "Port on this machine for CurMan" "${port:-8090}")"
  [[ "$port" =~ ^[0-9]+$ ]] || fail "The port must be a number."
  tz="$(ask "Time zone" "${tz:-UTC}")"
  if [[ "$origin" == http://* ]]; then
    insecure=true
    say "Note: plain HTTP is only for trying CurMan. For real use, put HTTPS in front (see "Docker deployment" in docs/DEVELOPMENT.md)."
  fi

  local tmp
  tmp="$(mktemp "$ROOT/.env.XXXXXX")"
  chmod 600 "$tmp"
  sed \
    -e "s|^DJANGO_SETTINGS_MODULE=.*|DJANGO_SETTINGS_MODULE=config.settings.production|" \
    -e "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$(random_secret 64)|" \
    -e "s|^CURMAN_DB_PASSWORD=.*|CURMAN_DB_PASSWORD=$(random_secret 32)|" \
    -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(random_secret 32)|" \
    -e "s|^CURMAN_SECRETS_KEY=.*|CURMAN_SECRETS_KEY=$(random_secret 48)|" \
    -e "s|^CURMAN_HTTP_PORT=.*|CURMAN_HTTP_PORT=$port|" \
    -e "s|^CURMAN_PUBLIC_ORIGIN=.*|CURMAN_PUBLIC_ORIGIN=$origin|" \
    -e "s|^CURMAN_PUBLIC_HOST=.*|CURMAN_PUBLIC_HOST=$host|" \
    -e "s|^CURMAN_ALLOW_INSECURE_HTTP=.*|CURMAN_ALLOW_INSECURE_HTTP=$insecure|" \
    -e "s|^CURMAN_TIME_ZONE=.*|CURMAN_TIME_ZONE=$tz|" \
    "$ROOT/.env.example" > "$tmp"
  # ln refuses to replace a file, so a concurrent run cannot overwrite an existing .env.
  ln "$tmp" "$ENV_FILE" 2>/dev/null || { rm -f "$tmp"; fail ".env appeared meanwhile; refusing to overwrite it."; }
  rm -f "$tmp"
  say "Saved the configuration and generated secrets in .env (keep it; back it up with the data)."
}

# --- Build without leftovers -----------------------------------------------------------------

builder_pulled_image=false

remove_builder() {
  if docker buildx inspect "$BUILDER" >/dev/null 2>&1; then
    # Removes the builder container and its state volume, i.e. the whole build cache.
    docker buildx rm --force "$BUILDER" >/dev/null 2>&1 || true
  fi
  if [[ "$builder_pulled_image" == true ]]; then
    docker image rm "$BUILDKIT_IMAGE" >/dev/null 2>&1 || true
  fi
}

image_ids() { # IDs of the images Compose would run for the application services
  local image
  for image in $(compose config --images "${APP_SERVICES[@]}"); do
    docker image inspect --format '{{.Id}}' "$image" 2>/dev/null || true
  done
}

build_images() {
  remove_builder # a builder left by an interrupted run
  docker image inspect "$BUILDKIT_IMAGE" >/dev/null 2>&1 || builder_pulled_image=true
  trap remove_builder EXIT
  say "Building the CurMan images on a temporary builder (removed afterwards)..."
  docker buildx create --name "$BUILDER" --driver docker-container \
    --driver-opt "image=$BUILDKIT_IMAGE" "${BUILDER_OPTS[@]}" --bootstrap >/dev/null
  compose build --builder "$BUILDER"
  remove_builder
  trap - EXIT
}

remove_replaced_images() { # remove_replaced_images <ids before the build...>
  local old current
  current=" $(image_ids | tr '\n' ' ') "
  for old in "$@"; do
    # docker refuses to remove an image a container still uses, which is the safe outcome.
    [[ "$current" == *" $old "* ]] || docker image rm "$old" >/dev/null 2>&1 || true
  done
}

# --- Run -------------------------------------------------------------------------------------

start_stack() {
  say "Starting CurMan (database setup and migrations run first)..."
  # One-shot setup containers are recreated each time; drop the old ones with any anonymous volume.
  compose rm --force --stop --volumes db-init migrate >/dev/null 2>&1 || true
  compose up --detach --wait --wait-timeout 600 --remove-orphans ||
    fail "CurMan did not become healthy. Data and .env are kept; see ./install.sh logs."
}

has_superuser() {
  compose exec -T app python manage.py shell -c \
    "from django.contrib.auth import get_user_model as m; print(m().objects.filter(is_superuser=True).exists())" \
    2>/dev/null | tail -n 1 | grep -qx True
}

create_admin() {
  if [[ -n "${CURMAN_ADMIN_USERNAME:-}" && -n "${CURMAN_ADMIN_PASSWORD:-}" ]]; then
    compose exec -T -e DJANGO_SUPERUSER_PASSWORD="$CURMAN_ADMIN_PASSWORD" app \
      python manage.py createsuperuser --noinput \
      --username "$CURMAN_ADMIN_USERNAME" --email "${CURMAN_ADMIN_EMAIL:-}"
  elif interactive; then
    say "Create the first administrator account:"
    compose exec app python manage.py createsuperuser
  else
    say "No administrator yet. Create one with: ./install.sh admin"
  fi
}

report() {
  local origin
  origin="$(grep -E '^CURMAN_PUBLIC_ORIGIN=' "$ENV_FILE" | cut -d= -f2-)"
  say ""
  say "CurMan is running at $origin"
  say "Disk used by its images (no build cache is kept):"
  compose images
}

ensure_secrets_key() {
  # Installations from before ADR 0005 have no key for stored secrets. Nothing is encrypted
  # yet, so a new one is safe to add; an existing key is never replaced.
  if ! grep -qE '^CURMAN_SECRETS_KEY=.+' "$ENV_FILE"; then
    local key
    key="$(random_secret 48)"
    if grep -qE '^CURMAN_SECRETS_KEY=' "$ENV_FILE"; then
      sed -i.bak "s|^CURMAN_SECRETS_KEY=.*|CURMAN_SECRETS_KEY=$key|" "$ENV_FILE" && rm -f "$ENV_FILE.bak"
    else
      printf '\n# Encrypts secrets stored in the database (ADR 0005). Back it up with the data.\nCURMAN_SECRETS_KEY=%s\n' "$key" >> "$ENV_FILE"
    fi
    say "Added CURMAN_SECRETS_KEY to .env (encrypts stored secrets; back it up with the data)."
  fi
}

install_or_update() { # install_or_update <install|update>
  require_docker
  if [[ "$1" == install && ! -f "$ENV_FILE" ]]; then
    write_env
  fi
  require_installation
  ensure_secrets_key
  local before
  before="$(image_ids | tr '\n' ' ')"
  build_images
  start_stack
  # shellcheck disable=SC2086 # word splitting of the ID list is intended
  remove_replaced_images $before
  has_superuser || create_admin
  report
}

main() {
  local command="${1:-install}"
  [[ $# -eq 0 ]] || shift
  case "$command" in
    install | update) install_or_update "$command" ;;
    start) require_docker; require_installation; start_stack ;;
    stop) require_docker; require_installation; compose stop ;;
    restart) require_docker; require_installation; compose restart "${APP_SERVICES[@]}" ;;
    status) require_docker; require_installation; compose ps --all ;;
    logs) require_docker; require_installation; compose logs --tail="${CURMAN_LOG_TAIL:-100}" "$@" ;;
    admin) require_docker; require_installation; compose exec app python manage.py createsuperuser ;;
    cleanup) require_docker; remove_builder ;;
    -h | --help | help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//' ;;
    *) fail "Usage: ./install.sh [install|update|start|stop|restart|status|logs|admin|cleanup]" ;;
  esac
}

main "$@"
