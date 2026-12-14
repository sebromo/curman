# syntax=docker/dockerfile:1
FROM python:3.14-slim AS builder
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
RUN apt-get update \
    && apt-get install -y --no-install-recommends gettext \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.13.15
WORKDIR /app
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --frozen --no-dev
COPY backend/ backend/
WORKDIR /app/backend
ENV PATH="/opt/venv/bin:$PATH"
RUN python manage.py compilemessages
# Build-time only values so production settings can load; nothing here reaches the image runtime.
RUN DJANGO_SETTINGS_MODULE=config.settings.production \
    DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')" \
    DJANGO_ALLOWED_HOSTS=build.invalid DJANGO_CSRF_TRUSTED_ORIGINS=https://build.invalid \
    CURMAN_DB_PASSWORD=build python manage.py collectstatic --noinput

FROM python:3.14-slim AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/opt/venv/bin:$PATH"
# The application runs from /opt/venv (built by uv), so the runtime needs no pip: removing the
# base image's pip drops the code it vendors (e.g. pkg_resources from an old setuptools).
RUN python -m pip uninstall --yes --no-cache-dir pip \
    && useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin curman \
    && mkdir -p /app/private \
    && chown curman:curman /app/private
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder --chown=curman:curman /app/backend /app/backend
WORKDIR /app/backend
USER curman
EXPOSE 8000
# Worker count comes from WEB_CONCURRENCY (gunicorn reads it), default 3.
ENV WEB_CONCURRENCY=3
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--access-logfile", "-"]
