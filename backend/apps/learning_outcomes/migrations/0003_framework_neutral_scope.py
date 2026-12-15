"""Replaces the RAP/RAA kinds with framework-neutral scopes, keeping every record and id.

`rap` (program learning outcome) becomes `program` and `raa` (course learning outcome) becomes
`course`. Mapping columns are renamed, so every mapping keeps its contribution level.
"""

from django.db import migrations, models

FORWARD = {"rap": "program", "raa": "course"}
BACKWARD = {v: k for k, v in FORWARD.items()}


def to_scope(apps, schema_editor):  # type: ignore[no-untyped-def]
    LearningOutcome = apps.get_model("learning_outcomes", "LearningOutcome")
    for old, new in FORWARD.items():
        LearningOutcome.objects.filter(kind=old).update(scope=new)


def to_kind(apps, schema_editor):  # type: ignore[no-untyped-def]
    LearningOutcome = apps.get_model("learning_outcomes", "LearningOutcome")
    for old, new in BACKWARD.items():
        LearningOutcome.objects.filter(scope=old).update(kind=new)


class Migration(migrations.Migration):
    dependencies = [
        ("learning_outcomes", "0002_targets_assessment_counts_alignments"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="learningoutcome", name="outcome_course_only_for_raa"
        ),
        migrations.AddField(
            model_name="learningoutcome",
            name="scope",
            field=models.CharField(
                choices=[
                    ("program", "Program learning outcome"),
                    ("course", "Course learning outcome"),
                ],
                default="program",
                max_length=10,
            ),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="learningoutcome",
            name="kind",
            field=models.CharField(blank=True, max_length=3),
        ),
        migrations.RunPython(to_scope, to_kind),
        migrations.RemoveField(model_name="learningoutcome", name="kind"),
        migrations.AlterModelOptions(
            name="learningoutcome",
            options={"ordering": ["curriculum_version", "scope", "code"]},
        ),
        migrations.AddConstraint(
            model_name="learningoutcome",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("course__isnull", True), ("scope", "program")),
                    models.Q(("course__isnull", False), ("scope", "course")),
                    _connector="OR",
                ),
                name="outcome_course_only_for_course_scope",
            ),
        ),
        migrations.RemoveConstraint(model_name="outcomemapping", name="mapping_unique_pair"),
        migrations.RenameField(
            model_name="outcomemapping", old_name="raa", new_name="course_outcome"
        ),
        migrations.RenameField(
            model_name="outcomemapping", old_name="rap", new_name="program_outcome"
        ),
        migrations.AddConstraint(
            model_name="outcomemapping",
            constraint=models.UniqueConstraint(
                fields=("course_outcome", "program_outcome"), name="mapping_unique_pair"
            ),
        ),
    ]
