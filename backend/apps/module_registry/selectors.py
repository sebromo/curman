from typing import Any

from .definitions import BY_CODE, DEFINITIONS
from .models import ModuleState


def disabled_codes() -> set[str]:
    return set(ModuleState.objects.filter(enabled=False).values_list("code", flat=True))


def is_enabled(code: str) -> bool:
    definition = BY_CODE.get(code)
    if definition is None:
        return False
    return definition.foundational or code not in disabled_codes()


def dependents_of(code: str) -> list[str]:
    return [d.code for d in DEFINITIONS if code in d.requires]


def modules_status() -> list[dict[str, Any]]:
    disabled = disabled_codes()
    return [
        {
            "code": d.code,
            "name": d.name,
            "name_en": d.name_en,
            "description": d.description,
            "version": d.version,
            "foundational": d.foundational,
            "enabled": d.foundational or d.code not in disabled,
            "requires": list(d.requires),
            "dependents": dependents_of(d.code),
            "view_permission": d.view_permission,
        }
        for d in DEFINITIONS
    ]
