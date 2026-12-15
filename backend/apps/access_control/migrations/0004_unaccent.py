"""PostgreSQL's `unaccent` extension, for accent-insensitive list search.

It is a trusted extension (PostgreSQL 13+): the application role, which owns the database, can
create it without being a superuser.
"""

from django.contrib.postgres.operations import UnaccentExtension
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("access_control", "0003_identity_providers")]

    operations = [UnaccentExtension()]
