"""No-overlap rule for the result bands of one model (needs the trusted `btree_gist` extension).

Existing overlapping bands make this migration fail; correct them first.
"""

import django.contrib.postgres.constraints
import django.contrib.postgres.fields.ranges
from django.contrib.postgres.operations import BtreeGistExtension
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("evaluation_engine", "0002_scale_bands_assignments"),
    ]

    operations = [
        BtreeGistExtension(),
        migrations.AddConstraint(
            model_name="resultband",
            constraint=django.contrib.postgres.constraints.ExclusionConstraint(
                expressions=[
                    ("model", "="),
                    (
                        models.Func(
                            "min_value",
                            "max_value",
                            models.Value("[]"),
                            function="numrange",
                            output_field=django.contrib.postgres.fields.ranges.DecimalRangeField(),
                        ),
                        "&&",
                    ),
                ],
                name="eval_band_no_overlap",
                violation_error_message="This band overlaps another band of the same model.",
            ),
        ),
    ]
