"""Applicability engine: which framework version governs a process?

The engine only interprets ``ApplicabilityRule`` rows (data traceable to a source). It never
guesses: when no rule matches, or rules conflict, it says so and a person must decide. It never
changes a process's pinned version; it can only report that the current answer differs.

Resolution, in order:

1. Candidate rules: active, same process type and date basis, subject kind equal or ``any``,
   reference date inside ``[applies_from, applies_until]`` (open ends allowed).
2. Unless ``include_unvalidated``, a rule is excluded (with its reason) when the rule itself or
   its source instrument is below the configured verification standard
   (``CURMAN_REGULATORY_MIN_VERIFICATION``), or its version is not published/superseded.
   Results that rely on such content are flagged ``provisional``; results whose decisive rules
   are institutional interpretations (not direct readings of the text) are flagged
   ``interpretive``.
3. Mandatory rules win. The lowest priority number decides; if two mandatory rules with that
   priority point to different versions the result is ``ambiguous``.
4. Without mandatory rules, optional rules pointing to one version resolve to it; several
   versions give ``choice_required`` (the institution chooses and records why).
"""

from dataclasses import dataclass, field
from datetime import date

from .models import (
    ApplicabilityRule,
    FrameworkVersion,
    RuleBasis,
    RuleEffect,
    SubjectKind,
    VersionStatus,
    meets_verification_standard,
)

RESOLVED = "resolved"
CHOICE_REQUIRED = "choice_required"
AMBIGUOUS = "ambiguous"
NO_RULE = "no_rule"

_OFFICIAL_VERSION_STATUSES = {VersionStatus.PUBLISHED, VersionStatus.SUPERSEDED}


@dataclass
class Exclusion:
    rule: ApplicabilityRule
    reason: str


@dataclass
class Resolution:
    outcome: str
    version: FrameworkVersion | None = None
    effect: str = ""
    decisive_rules: list[ApplicabilityRule] = field(default_factory=list)
    options: list[FrameworkVersion] = field(default_factory=list)
    considered: list[ApplicabilityRule] = field(default_factory=list)
    excluded: list[Exclusion] = field(default_factory=list)
    provisional: bool = False
    interpretive: bool = False
    pinned_version_id: int | None = None

    @property
    def pinned_differs(self) -> bool | None:
        if self.pinned_version_id is None or self.version is None:
            return None
        return self.pinned_version_id != self.version.pk


def _covers(rule: ApplicabilityRule, reference: date) -> bool:
    return (rule.applies_from is None or rule.applies_from <= reference) and (
        rule.applies_until is None or reference <= rule.applies_until
    )


def resolve(
    *,
    process_type_code: str,
    reference_date: date,
    subject_kind: str = SubjectKind.ANY,
    date_basis: str = "filing_date",
    include_unvalidated: bool = False,
    pinned_version_id: int | None = None,
) -> Resolution:
    rules = list(
        ApplicabilityRule.objects.filter(
            is_active=True,
            process_type__code=process_type_code,
            date_basis=date_basis,
            subject_kind__in={subject_kind, SubjectKind.ANY},
        ).select_related("framework_version__framework", "source_instrument", "process_type")
    )
    considered: list[ApplicabilityRule] = []
    excluded: list[Exclusion] = []
    provisional = False
    for rule in rules:
        if not _covers(rule, reference_date):
            continue
        reasons = []
        if not meets_verification_standard(rule.verification_status):
            reasons.append("rule_not_validated")
        if not meets_verification_standard(rule.source_instrument.verification_status):
            reasons.append("source_not_validated")
        if rule.framework_version.status not in _OFFICIAL_VERSION_STATUSES:
            reasons.append("version_not_published")
        if reasons and not include_unvalidated:
            excluded.extend(Exclusion(rule, reason) for reason in reasons[:1])
            continue
        provisional = provisional or bool(reasons)
        considered.append(rule)

    result = Resolution(
        outcome=NO_RULE,
        considered=considered,
        excluded=excluded,
        provisional=provisional,
        pinned_version_id=pinned_version_id,
    )
    mandatory = [r for r in considered if r.effect == RuleEffect.MANDATORY]
    if mandatory:
        top = min(r.priority for r in mandatory)
        decisive = [r for r in mandatory if r.priority == top]
        versions = {r.framework_version_id for r in decisive}
        result.decisive_rules = decisive
        if len(versions) > 1:
            result.outcome = AMBIGUOUS
            result.options = _distinct_versions(decisive)
            return result
        result.outcome = RESOLVED
        result.version = decisive[0].framework_version
        result.effect = RuleEffect.MANDATORY
        result.interpretive = any(r.basis != RuleBasis.TEXT for r in decisive)
        return result

    if considered:
        options = _distinct_versions(considered)
        result.decisive_rules = considered
        if len(options) == 1:
            result.outcome = RESOLVED
            result.version = options[0]
            result.effect = RuleEffect.OPTIONAL
            result.interpretive = any(r.basis != RuleBasis.TEXT for r in considered)
        else:
            result.outcome = CHOICE_REQUIRED
            result.options = options
    return result


def _distinct_versions(rules: list[ApplicabilityRule]) -> list[FrameworkVersion]:
    seen: dict[int, FrameworkVersion] = {}
    for rule in rules:
        seen.setdefault(rule.framework_version_id, rule.framework_version)
    return list(seen.values())
