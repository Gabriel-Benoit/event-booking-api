import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


def create_accounts_for_bookings(apps, schema_editor):
    Booking = apps.get_model("booking", "Booking")
    User = apps.get_model("account", "User")
    alias = schema_editor.connection.alias
    user_ids = Booking.objects.using(alias).order_by().values_list("user_id", flat=True).distinct()
    User.objects.using(alias).bulk_create([User(id=user_id) for user_id in user_ids], ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [
        ("account", "0001_initial"),
        ("booking", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_accounts_for_bookings, migrations.RunPython.noop),
        migrations.RemoveConstraint(model_name="booking", name="booking_request_key_unique"),
        migrations.RemoveIndex(model_name="booking", name="booking_user_created_idx"),
        # Keep the existing user_id column and its values when the ORM field becomes a foreign key.
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.RenameField(model_name="booking", old_name="user_id", new_name="user"),
                migrations.AlterField(
                    model_name="booking", name="user", field=models.CharField(db_column="user_id", max_length=64)
                ),
            ],
        ),
        migrations.AlterField(
            model_name="booking",
            name="user",
            field=models.ForeignKey(
                db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="bookings", to="account.user"
            ),
        ),
        migrations.AddConstraint(
            model_name="booking",
            constraint=models.UniqueConstraint(
                fields=("event", "user", "idempotency_key"),
                condition=models.Q(idempotency_key__isnull=False),
                name="booking_request_key_unique",
            ),
        ),
        migrations.AddIndex(
            model_name="booking", index=models.Index(fields=["user", "-created_at", "-id"], name="booking_user_created_idx")
        ),
        migrations.AddField(
            model_name="event", name="source_id", field=models.CharField(blank=True, max_length=64, null=True, unique=True)
        ),
        migrations.AddField(
            model_name="booking", name="source_id", field=models.CharField(blank=True, max_length=64, null=True, unique=True)
        ),
        migrations.AlterField(
            model_name="booking",
            name="created_at",
            field=models.DateTimeField(default=django.utils.timezone.now, editable=False),
        ),
    ]
