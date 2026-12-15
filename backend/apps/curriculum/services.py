from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.identity.models import User

from .models import Course, CurriculumVersion, VersionStatus


@transaction.atomic
def publish_version(*, version_id: int, actor: User) -> CurriculumVersion:
    version = (
        CurriculumVersion.objects.select_for_update()
        .select_related("program__unit")
        .get(pk=version_id)
    )
    require(actor, "curriculum.publish_curriculumversion", version.program.unit)
    if version.status != VersionStatus.DRAFT:
        raise ValidationError(_("Only draft versions can be published."))
    if version.effective_from is None:
        raise ValidationError(_("An effective date is required to publish."))
    if not version.courses.exists():
        raise ValidationError(_("A curriculum version needs at least one course."))
    previous = version.supersedes
    if previous is not None:
        previous = CurriculumVersion.objects.select_for_update().get(pk=previous.pk)
        if previous.status != VersionStatus.PUBLISHED:
            raise ValidationError(_("Only a published version can be superseded."))
        previous.status = VersionStatus.SUPERSEDED
        previous.save()
    version.status = VersionStatus.PUBLISHED
    version.published_at = timezone.now()
    version.published_by = actor
    version.save()
    audit.record(actor=actor, action="curriculum.publish", entity=version)
    return version


@transaction.atomic
def new_draft_from(*, version_id: int, label: str, actor: User) -> CurriculumVersion:
    """Copies a published version (courses, prerequisites, corequisites) into a draft that
    supersedes it."""
    source = CurriculumVersion.objects.select_related("program__unit").get(pk=version_id)
    require(actor, "curriculum.add_curriculumversion", source.program.unit)
    if source.status != VersionStatus.PUBLISHED:
        raise ValidationError(_("Only published versions can be used as a base."))
    draft = CurriculumVersion.objects.create(program=source.program, label=label, supersedes=source)
    mapping = {}
    for c in source.courses.all():
        mapping[c.pk] = Course.objects.create(
            version=draft,
            code=c.code,
            name=c.name,
            name_en=c.name_en,
            component=c.component,
            term=c.term,
            credits=c.credits,
            hours=c.hours,
        )
    for c in source.courses.prefetch_related("prerequisites", "corequisites"):
        mapping[c.pk].prerequisites.set([mapping[p.pk] for p in c.prerequisites.all()])
        mapping[c.pk].corequisites.set([mapping[p.pk] for p in c.corequisites.all()])
    audit.record(actor=actor, action="curriculum.new_draft", entity=draft)
    return draft


def compare_versions(old: CurriculumVersion, new: CurriculumVersion) -> dict[str, Any]:
    a = {c.code: c for c in old.courses.all()}
    b = {c.code: c for c in new.courses.all()}
    changed = []
    for code in a.keys() & b.keys():
        diffs = {
            f: [getattr(a[code], f), getattr(b[code], f)]
            for f in ("name", "term", "credits", "hours", "component")
            if getattr(a[code], f) != getattr(b[code], f)
        }
        if diffs:
            changed.append({"code": code, "changes": diffs})
    return {
        "added": sorted(b.keys() - a.keys()),
        "removed": sorted(a.keys() - b.keys()),
        "changed": sorted(changed, key=lambda x: x["code"]),
        "credits": [sum(c.credits for c in a.values()), sum(c.credits for c in b.values())],
    }


def validate_prerequisites(course: Course, prerequisites: list[Course]) -> None:
    for p in prerequisites:
        if p.version_id != course.version_id:
            raise ValidationError(_("Prerequisites must belong to the same curriculum version."))
        if p.pk == course.pk:
            raise ValidationError(_("A course cannot be its own prerequisite."))
