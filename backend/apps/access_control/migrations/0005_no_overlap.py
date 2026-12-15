"""No-overlap rule for role assignments. It needs `btree_gist` for the equality parts of the
exclusion constraint, a trusted extension (PostgreSQL 13+) the application role can create
without being a superuser. Existing overlapping active assignments make this migration fail;
revoke or shorten them first.
"""

import django.contrib.postgres.constraints
import django.contrib.postgres.fields.ranges
import django.db.models.functions.comparison
from django.conf import settings
from django.contrib.postgres.operations import BtreeGistExtension
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("access_control", "0004_unaccent"),
        ("organization", "0004_person_email_verified_at_person_user_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        BtreeGistExtension(),
        migrations.AddConstraint(
            model_name="roleassignment",
            constraint=django.contrib.postgres.constraints.ExclusionConstraint(
                condition=models.Q(("is_active", True)),
                expressions=[
                    ("user", "="),
                    ("role", "="),
                    (
                        django.db.models.functions.comparison.Coalesce(
                            "scope_unit", models.Value(0)
                        ),
                        "=",
                    ),
                    (
                        models.Func(
                            "start_date",
                            "end_date",
                            models.Value("[]"),
                            function="daterange",
                            output_field=django.contrib.postgres.fields.ranges.DateRangeField(),
                        ),
                        "&&",
                    ),
                ],
                name="access_assignment_no_overlap",
                violation_error_message="The user already holds this role in this scope for part of that period.",
            ),
        ),
    ]
