"""Surveys: publication validation, immutability, one response per invitation, conditional
questions, anonymity, small-group suppression, comparison and export permissions."""

import re
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.notifications.models import Notification
from apps.organization.models import OrganizationalUnit, Person, UserPersonLink
from apps.surveys import services
from apps.surveys.models import Option, Question, Response, SurveyVersion

pytestmark = pytest.mark.django_db
PERMS = [
    "surveys.view_survey",
    "surveys.add_survey",
    "surveys.change_surveyversion",
    "surveys.view_surveyversion",
    "surveys.publish_surveyversion",
    "surveys.view_response",
    "surveys.export_responses",
]


@pytest.fixture
def ctx(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> dict[str, Any]:
    owner = make_user("owner")
    grant(owner, PERMS, faculty)
    survey = services.create_survey(
        data={"code": "satisfaccion", "title": "Satisfacción", "responsible_unit": faculty},
        actor=owner,
    )
    version = survey.versions.get()
    q1 = Question.objects.create(
        version=version, code="q1", position=1, text="¿Recomienda?", kind="single_choice"
    )
    for v, label in (("si", "Sí"), ("no", "No")):
        Option.objects.create(question=q1, value=v, label=label)
    q2 = Question.objects.create(
        version=version,
        code="q2",
        position=2,
        text="¿Por qué no?",
        kind="text",
        show_if_question=q1,
        show_if_values=["no"],
    )
    q3 = Question.objects.create(
        version=version, code="q3", position=3, text="Califique", kind="scale"
    )
    for i in range(1, 6):
        Option.objects.create(question=q3, value=str(i), label=str(i), numeric_value=i)
    people = []
    for i in range(6):
        user = make_user(f"student{i}")
        person = Person.objects.create(person_type="student", first_name=f"S{i}", last_name="X")
        UserPersonLink.objects.create(user=user, person=person, linked_by=owner)
        people.append((user, person))
    return {"owner": owner, "survey": survey, "version": version, "people": people, "q2": q2}


def _publish_and_send(ctx: dict[str, Any], group: str = "estudiantes") -> list[str]:
    version = ctx["version"]
    with pytest.raises(ValidationError):  # privacy notice is required
        services.publish(version_id=version.pk, actor=ctx["owner"])
    SurveyVersion.objects.filter(pk=version.pk).update(privacy_notice="Ley 1581 de 2012…")
    services.publish(version_id=version.pk, actor=ctx["owner"])
    services.invite(
        version_id=version.pk,
        person_ids=[p.pk for _u, p in ctx["people"]],
        group=group,
        actor=ctx["owner"],
    )
    services.send_invitations(version_id=version.pk, actor=ctx["owner"])
    links = Notification.objects.filter(kind="survey").order_by("id").values_list("link", flat=True)
    return [re.sub(r"^/survey/", "", link) for link in links]


def test_published_version_is_immutable(ctx: dict[str, Any]) -> None:
    _publish_and_send(ctx)
    with pytest.raises(ValidationError):
        Question.objects.create(version=ctx["version"], code="q9", text="Nueva", kind="text")
    draft = services.new_version(survey_id=ctx["survey"].pk, actor=ctx["owner"])
    assert draft.number == 2 and draft.questions.count() == 3
    q2 = draft.questions.get(code="q2")
    assert q2.show_if_question is not None and q2.show_if_question.version == draft


def test_conditional_required_and_single_use(ctx: dict[str, Any]) -> None:
    tokens = _publish_and_send(ctx)
    with pytest.raises(ValidationError):  # q3 is required
        services.respond(token=tokens[0], answers={"q1": "si"})
    services.respond(token=tokens[0], answers={"q1": "si", "q3": "5", "q2": "ignored"})
    resp = Response.objects.get()
    assert set(resp.answers.values_list("question__code", flat=True)) == {"q1", "q3"}
    with pytest.raises(PermissionDenied):
        services.respond(token=tokens[0], answers={"q1": "si", "q3": "4"})
    with pytest.raises(ValidationError):  # q2 becomes required when q1 = no
        services.respond(token=tokens[1], answers={"q1": "no", "q3": "1"})


def test_anonymous_responses_do_not_reveal_respondents(ctx: dict[str, Any]) -> None:
    tokens = _publish_and_send(ctx)
    services.respond(token=tokens[0], answers={"q1": "si", "q3": "5"})
    resp = Response.objects.get()
    assert resp.respondent is None and len(str(resp.pk)) == 36
    csv_text = services.export_csv(version=ctx["version"], actor=ctx["owner"])
    header = csv_text.splitlines()[0].split(",")
    assert "respondent" not in header


def test_small_groups_are_suppressed(ctx: dict[str, Any]) -> None:
    tokens = _publish_and_send(ctx)
    for t in tokens[:4]:
        services.respond(token=t, answers={"q1": "si", "q3": "4"})
    res = services.results(version=ctx["version"], actor=ctx["owner"])
    assert res["suppressed"] is True and res["questions"] == []
    services.respond(token=tokens[4], answers={"q1": "no", "q2": "Horarios", "q3": "2"})
    res = services.results(version=ctx["version"], actor=ctx["owner"])
    assert res["suppressed"] is False
    q3 = next(q for q in res["questions"] if q["code"] == "q3")
    assert q3["mean"] == "3.60" and q3["median"] == "4.00"
    q2 = next(q for q in res["questions"] if q["code"] == "q2")
    assert q2["texts"] == ["Horarios"]


def test_comparison_flags_incomparable_questions(ctx: dict[str, Any]) -> None:
    _publish_and_send(ctx)
    services.close(version_id=ctx["version"].pk, actor=ctx["owner"])
    draft = services.new_version(survey_id=ctx["survey"].pk, actor=ctx["owner"])
    q1 = draft.questions.get(code="q1")
    Option.objects.create(question=q1, value="tal_vez", label="Tal vez")
    out = services.compare(a=ctx["version"], b=draft, actor=ctx["owner"])
    by_code = {r["code"]: r for r in out["questions"]}
    assert by_code["q1"]["comparable"] is False and by_code["q1"]["reason"] == "options_differ"
    assert by_code["q3"]["comparable"] is True


def test_api_public_answer_and_results_permission(
    ctx: dict[str, Any],
    make_user: Callable[..., User],
    client_for: Callable[[User | None], APIClient],
) -> None:
    tokens = _publish_and_send(ctx)
    anon = APIClient()
    form = anon.get(f"/api/v1/surveys/respond/{tokens[0]}/")
    assert form.status_code == 200 and form.json()["anonymous"] is True
    res = anon.post(
        f"/api/v1/surveys/respond/{tokens[0]}/", {"answers": {"q1": "si", "q3": "3"}}, format="json"
    )
    assert res.status_code == 204
    assert anon.get(f"/api/v1/surveys/respond/{tokens[0]}/").status_code == 403
    assert anon.get("/api/v1/surveys/respond/not-a-token/").status_code == 403
    stranger = client_for(make_user("stranger"))
    assert stranger.get(f"/api/v1/surveys/versions/{ctx['version'].pk}/results/").status_code == 403
    owner = client_for(ctx["owner"])
    export = owner.get(f"/api/v1/surveys/versions/{ctx['version'].pk}/export/")
    assert export.status_code == 200 and export["Content-Type"].startswith("text/csv")


def test_export_neutralises_spreadsheet_formulas(ctx: dict[str, Any]) -> None:
    tokens = _publish_and_send(ctx)
    services.respond(
        token=tokens[0], answers={"q1": "no", "q2": '=HYPERLINK("http://x")', "q3": "3"}
    )
    csv_text = services.export_csv(version=ctx["version"], actor=ctx["owner"])
    assert "'=HYPERLINK" in csv_text
    assert ",=HYPERLINK" not in csv_text
