"""Remove the retired surveys module from existing databases.

The `surveys` app was deleted from the code base: curman does not run survey forms. Survey
results will be entered later in the module their subject belongs to. This migration drops the
module's tables and the records that point at them, so no orphaned data or permissions remain.

It cannot be reversed: going back means restoring the surveys app and a database backup.
"""

from typing import Any

from django.db import migrations

APP = "surveys"


def remove_surveys(apps: Any, schema_editor: Any) -> None:
    ContentType = apps.get_model("contenttypes", "ContentType")
    survey_types = ContentType.objects.filter(app_label=APP)

    # Records elsewhere that pointed at survey objects. Evidence links pin a version to a record
    # that no longer exists, so they go; nullable targets on requests and decisions are cleared so
    # the request or decision itself is kept.
    apps.get_model("evidence", "EvidenceLink").objects.filter(target_type__in=survey_types).delete()
    for model in (("evidence", "EvidenceRequest"), ("governance", "MeetingDecision")):
        apps.get_model(*model).objects.filter(target_type__in=survey_types).update(
            target_type=None, target_id=None
        )
    apps.get_model("module_registry", "ModuleState").objects.filter(code=APP).delete()

    connection = schema_editor.connection
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = current_schema() "
            "AND tablename LIKE %s",
            [APP + r"\_%"],
        )
        tables = [row[0] for row in cursor.fetchall()]
        for table in tables:
            cursor.execute(f"DROP TABLE IF EXISTS {connection.ops.quote_name(table)} CASCADE")
        cursor.execute("DELETE FROM django_migrations WHERE app = %s", [APP])

    # Deleting the content types also deletes their permissions and every role or group grant.
    survey_types.delete()


class Migration(migrations.Migration):
    dependencies = [
        ("module_registry", "0001_initial"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("access_control", "0002_accountactivation"),
        ("evidence", "0003_evidence_requests_reuse"),
        ("governance", "0002_initial"),
    ]

    operations = [migrations.RunPython(remove_surveys, migrations.RunPython.noop)]
