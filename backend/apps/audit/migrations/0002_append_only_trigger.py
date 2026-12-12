from django.db import migrations

CREATE = """
CREATE FUNCTION audit_auditrecord_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit records are append-only';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER audit_auditrecord_no_change
    BEFORE UPDATE OR DELETE ON audit_auditrecord
    FOR EACH ROW EXECUTE FUNCTION audit_auditrecord_immutable();
"""
DROP = """
DROP TRIGGER audit_auditrecord_no_change ON audit_auditrecord;
DROP FUNCTION audit_auditrecord_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]
    operations = [migrations.RunSQL(CREATE, DROP)]
