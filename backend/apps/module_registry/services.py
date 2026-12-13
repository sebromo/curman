from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.identity.models import User

from .definitions import BY_CODE
from .models import ModuleState
from .selectors import is_enabled


def _set_state(code: str, enabled: bool, actor: User) -> ModuleState:
    state, _created = ModuleState.objects.select_for_update().get_or_create(code=code)
    state.enabled = enabled
    state.changed_by = actor
    state.save()
    audit.record(actor=actor, action="module.enable" if enabled else "module.disable", entity=state)
    return state


@transaction.atomic
def enable_module(*, code: str, actor: User) -> ModuleState:
    if not actor.has_perm("module_registry.change_modulestate"):
        raise PermissionDenied
    definition = BY_CODE.get(code)
    if definition is None:
        raise ValidationError(_("Unknown module."))
    missing = [dep for dep in definition.requires if not is_enabled(dep)]
    if missing:
        raise ValidationError(
            _("Required modules are disabled: %(modules)s.") % {"modules": ", ".join(missing)}
        )
    return _set_state(code, True, actor)


@transaction.atomic
def disable_module(*, code: str, actor: User) -> ModuleState:
    """Disables a module. Its records are kept in the database, untouched; while it is disabled
    its API refuses every request (reads included) and its screens are hidden."""
    if not actor.has_perm("module_registry.change_modulestate"):
        raise PermissionDenied
    definition = BY_CODE.get(code)
    if definition is None:
        raise ValidationError(_("Unknown module."))
    if definition.foundational:
        raise ValidationError(_("Foundational modules cannot be disabled."))
    active = [d.code for d in BY_CODE.values() if code in d.requires and is_enabled(d.code)]
    if active:
        raise ValidationError(
            _("Modules that depend on it are still enabled: %(modules)s.")
            % {"modules": ", ".join(active)}
        )
    return _set_state(code, False, actor)
