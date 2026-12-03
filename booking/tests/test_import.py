from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from account.models import User

from booking.models import Booking, BookingStatus, Event


SAMPLE_DATA_DIR = Path(__file__).resolve().parents[2] / "data"


class SampleDataImportTests(TestCase):
    def test_import_loads_the_supplied_csvs_with_links_dates_and_statuses(self):
        output = StringIO()
        call_command("import_sample_data", data_dir=SAMPLE_DATA_DIR, stdout=output)

        self.assertIn("Created 8 users, 10 events, and 50 bookings.", output.getvalue())
        self.assertEqual(User.objects.count(), 8)
        self.assertEqual(Event.objects.count(), 10)
        self.assertEqual(Booking.objects.count(), 50)
        alice = User.objects.get(pk="usr-01")
        booking = alice.bookings.get(source_id="bkg-001")
        self.assertEqual(alice.name, "Alice Martin")
        self.assertEqual(booking.event.source_id, "evt-01")
        self.assertEqual(booking.quantity, 2)
        self.assertEqual(booking.created_at, datetime(2026, 9, 1, 10, 15, tzinfo=UTC))
        self.assertEqual(Booking.objects.get(source_id="bkg-005").status, BookingStatus.CANCELLED)

    def test_imported_bookings_for_same_user_and_event_block_a_new_booking(self):
        call_command("import_sample_data", data_dir=SAMPLE_DATA_DIR, stdout=StringIO())
        event = Event.objects.get(source_id="evt-02")
        bookings = event.booking_set.filter(user_id="usr-02", status=BookingStatus.CONFIRMED)
        self.assertCountEqual(bookings.values_list("source_id", flat=True), ["bkg-007", "bkg-008"])

        response = APIClient().post(
            reverse("booking-create", args=[event.pk]), {"quantity": 1}, format="json", headers={"X-User-Id": "usr-02"}
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data, {"code": "confirmed_booking_already_exists"})
        self.assertEqual(bookings.count(), 2)

    def test_reimport_preserves_booking_cancellations_and_fills_missing_user_details(self):
        User.objects.create(id="usr-01", name="Saved name")
        call_command("import_sample_data", data_dir=SAMPLE_DATA_DIR, stdout=StringIO())
        booking = Booking.objects.get(source_id="bkg-001")
        response = APIClient().post(reverse("booking-cancel", args=[booking.pk]), headers={"X-User-Id": "usr-01"})
        self.assertEqual(response.status_code, 200)

        output = StringIO()
        call_command("import_sample_data", data_dir=SAMPLE_DATA_DIR, stdout=output)

        self.assertIn("Created 0 users, 0 events, and 0 bookings.", output.getvalue())
        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CANCELLED)
        self.assertEqual(booking.user.name, "Saved name")
        self.assertEqual(booking.user.email, "alice.martin@example.com")
        self.assertEqual(Booking.objects.count(), 50)

    def test_invalid_references_or_capacity_do_not_leave_partial_imports(self):
        with TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "users.csv").write_text("id,name,email\nu1,Test User,test@example.com\n", encoding="utf-8")
            (data_dir / "events.csv").write_text(
                "id,name,starts_at,capacity\ne1,Workshop,2099-06-15T18:00:00Z,2\n", encoding="utf-8"
            )
            for record, error in (
                ("b1,unknown,u1,1,CONFIRMED,2099-06-01T10:00:00Z", "unknown event"),
                ("b1,e1,unknown,1,CONFIRMED,2099-06-01T10:00:00Z", "unknown user"),
                ("b1,e1,u1,3,CONFIRMED,2099-06-01T10:00:00Z", "exceeds the capacity"),
            ):
                with self.subTest(record=record):
                    (data_dir / "bookings.csv").write_text(
                        f"id,event_id,user_id,seats,status,created_at\n{record}\n", encoding="utf-8"
                    )
                    with self.assertRaisesRegex(CommandError, error):
                        call_command("import_sample_data", data_dir=data_dir, stdout=StringIO())
                    self.assertFalse(Booking.objects.exists())
                    self.assertFalse(Event.objects.exists())
                    self.assertFalse(User.objects.exists())
