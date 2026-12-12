"""Free-text categories become managed EvidenceCategory rows (existing values are preserved as
categories); verification decisions get notes and an append-only review history."""

from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils.text import slugify


def text_to_categories(apps: Any, schema_editor: Any) -> None:
    Item = apps.get_model("evidence", "EvidenceItem")
    Category = apps.get_model("evidence", "EvidenceCategory")
    for label in (
        Item.objects.exclude(category_text="").values_list("category_text", flat=True).distinct()
    ):
        base = slugify(label)[:50] or "categoria"
        code, n = base, 1
        while Category.objects.filter(code=code).exists():
            n += 1
            code = f"{base}-{n}"
        category = Category.objects.create(code=code, name=label[:200])
        Item.objects.filter(category_text=label).update(category=category)


def categories_to_text(apps: Any, schema_editor: Any) -> None:
    Item = apps.get_model("evidence", "EvidenceItem")
    for item in Item.objects.exclude(category=None).select_related("category"):
        item.category_text = item.category.name[:80]
        item.save(update_fields=["category_text"])


class Migration(migrations.Migration):
    dependencies = [
        ("evidence", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="EvidenceCategory",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("code", models.SlugField(max_length=60, unique=True)),
                ("name", models.CharField(max_length=200)),
                ("name_en", models.CharField(blank=True, max_length=200)),
                ("description", models.TextField(blank=True)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={"ordering": ["name"], "verbose_name_plural": "evidence categories"},
        ),
        migrations.RenameField(
            model_name="evidenceitem", old_name="category", new_name="category_text"
        ),
        migrations.AddField(
            model_name="evidenceitem",
            name="category",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="items",
                to="evidence.evidencecategory",
            ),
        ),
        migrations.RunPython(text_to_categories, categories_to_text),
        migrations.RemoveField(model_name="evidenceitem", name="category_text"),
        migrations.AddField(
            model_name="evidenceversion", name="review_notes", field=models.TextField(blank=True)
        ),
        migrations.CreateModel(
            name="EvidenceReview",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "decision",
                    models.CharField(
                        choices=[
                            ("unverified", "Unverified"),
                            ("verified", "Verified"),
                            ("rejected", "Rejected"),
                        ],
                        max_length=20,
                    ),
                ),
                ("notes", models.TextField(blank=True)),
                ("occurred_at", models.DateTimeField(auto_now_add=True)),
                (
                    "actor",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "version",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reviews",
                        to="evidence.evidenceversion",
                    ),
                ),
            ],
            options={"ordering": ["-occurred_at", "-id"], "default_permissions": ("view",)},
        ),
    ]
