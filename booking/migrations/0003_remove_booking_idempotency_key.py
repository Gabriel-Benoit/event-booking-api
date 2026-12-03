from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("booking", "0002_booking_accounts_and_source_ids")]

    operations = [
        migrations.RemoveConstraint(model_name="booking", name="booking_request_key_unique"),
        migrations.RemoveField(model_name="booking", name="idempotency_key"),
    ]
