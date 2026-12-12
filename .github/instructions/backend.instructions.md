---
applyTo: "backend/**/*.py"
---

Follow [AGENTS.md](../../AGENTS.md). Backend specifics:

- New functional module: create `backend/apps/<module>/` with `models.py`, `services.py` (writes),
  `selectors.py` (reads), `serializers.py`, `views.py`, `urls.py`, `tests/`; register it in
  `INSTALLED_APPS`, `config/urls.py` and `docs/MODULES.md`.
- Writes go through `@transaction.atomic` services; lock rows with `select_for_update()` when
  concurrent changes could corrupt an invariant. Enforce invariants with database constraints too.
- Foreign keys use `on_delete=PROTECT`. Models that hold regulatory or historical data must not be
  editable after publication/closure.
- Annotate every API view with `drf-spectacular`, then run `scripts/generate-api-types.sh`.
- Wrap user-visible strings in `gettext`/`gettext_lazy`; add Spanish translations to
  `backend/locale/es/LC_MESSAGES/django.po` (`manage.py makemessages -l es --no-location`).
- Tests use pytest-django against PostgreSQL. Cover constraints, services, permissions and
  direct unauthorized API access.
