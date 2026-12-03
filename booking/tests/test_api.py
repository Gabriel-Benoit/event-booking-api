from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from time import monotonic, sleep

from django.db import IntegrityError, connection, transaction
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from account.models import User

from booking.models import Booking, BookingStatus, Event


EVENT_START = datetime(2099, 6, 15, 18, tzinfo=UTC)
USER_HEADERS = {"X-User-Id": "usr-01"}


class BookingAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User.objects.bulk_create([User(id="usr-01"), User(id="usr-02"), User(id="usr-03")])
        cls.event = Event.objects.create(name="Workshop", starts_at=EVENT_START, capacity=3)
        cls.booking_url = reverse("booking-create", args=[cls.event.pk])
        cls.history_url = reverse("my-bookings")

    def test_create_event_normalizes_name_and_time_zone(self):
        response = self.client.post(
            reverse("event-create"),
            {"name": "  Concert  ", "starts_at": "2099-06-15T20:00:00+02:00", "capacity": 10},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        event = Event.objects.get(pk=response.data["id"])
        self.assertEqual(event.starts_at, EVENT_START)
        self.assertEqual(
            response.data,
            {"id": event.pk, "name": "Concert", "starts_at": "2099-06-15T18:00:00Z", "capacity": 10},
        )

    def test_create_event_rejects_invalid_fields(self):
        valid_payload = {"name": "Concert", "starts_at": "2099-06-15T18:00:00Z", "capacity": 10}
        capacity_type = Event._meta.get_field("capacity").get_internal_type()
        _, max_stored_capacity = connection.ops.integer_field_range(capacity_type)
        invalid_fields = {
            "name": [" ", "x" * 201, 321],
            "starts_at": [
                "2099-06-15",
                "2099-06-15T18:00:00",
                "2099-02-30T18:00:00Z",
                "2099-06-15X18:00:00Z",
                "2099-06-15T18:00:00+02:99",
            ],
            "capacity": [0, -1, "2", 2.0, True, max_stored_capacity + 1],
        }
        for field, values in invalid_fields.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    response = self.client.post(
                        reverse("event-create"), valid_payload | {field: value}, format="json"
                    )
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(field, response.data)
        self.assertEqual(Event.objects.count(), 1)

    def test_bookings_require_a_valid_user_header(self):
        for headers in ({}, {"X-User-Id": "wrong user"}, {"X-User-Id": "u" * 65}):
            with self.subTest(headers=headers):
                booking = self.client.post(self.booking_url, {"quantity": 1}, format="json", headers=headers)
                history = self.client.get(self.history_url, headers=headers)
                self.assertEqual(booking.status_code, 400)
                self.assertEqual(history.status_code, 400)
                self.assertIn("X-User-Id", history.data)
        self.assertFalse(Booking.objects.exists())

    def test_bookings_reject_invalid_quantities_and_malformed_json(self):
        invalid_payloads = [
            {},
            {"quantity": 0},
            {"quantity": -1},
            {"quantity": "2"},
            {"quantity": 2.0},
            {"quantity": True},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post(self.booking_url, payload, format="json", headers=USER_HEADERS)
                self.assertEqual(response.status_code, 400)
                self.assertIn("quantity", response.data)

        malformed = self.client.post(
            self.booking_url, '{"quantity":', content_type="application/json", headers=USER_HEADERS
        )
        self.assertEqual(malformed.status_code, 400)
        self.assertFalse(Booking.objects.exists())

    def test_large_positive_quantity_returns_a_capacity_conflict(self):
        response = self.client.post(self.booking_url, {"quantity": 10**20}, format="json", headers=USER_HEADERS)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data, {"code": "insufficient_capacity", "available_seats": self.event.capacity})
        self.assertFalse(Booking.objects.exists())

    def test_booking_a_missing_event_returns_404(self):
        url = reverse("booking-create", args=[self.event.pk + 1])
        response = self.client.post(url, {"quantity": 1}, format="json", headers=USER_HEADERS)

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Booking.objects.exists())

    def test_booking_endpoints_reject_unknown_users(self):
        headers = {"X-User-Id": "new-user"}
        existing_booking = Booking.objects.create(event=self.event, user_id="usr-01", quantity=1)
        cancellation_url = reverse("booking-cancel", args=[existing_booking.pk])

        booking = self.client.post(self.booking_url, {"quantity": 1}, format="json", headers=headers)
        history = self.client.get(self.history_url, headers=headers)
        cancellation = self.client.post(cancellation_url, headers=headers)

        for response in (booking, history, cancellation):
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.data, {"detail": "User not found."})
        self.assertFalse(User.objects.filter(pk="new-user").exists())
        self.assertEqual(Booking.objects.count(), 1)
        existing_booking.refresh_from_db()
        self.assertEqual(existing_booking.status, BookingStatus.CONFIRMED)

    def test_existing_user_without_bookings_has_an_empty_history(self):
        history = self.client.get(self.history_url, headers=USER_HEADERS)

        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.data["results"], [])

    def test_cancelled_bookings_release_capacity_and_excess_demand_writes_nothing(self):
        Booking.objects.create(event=self.event, user_id="usr-01", quantity=3, status=BookingStatus.CANCELLED)
        first = self.client.post(self.booking_url, {"quantity": 2}, format="json", headers=USER_HEADERS)
        other_headers = {"X-User-Id": "usr-02"}
        conflict = self.client.post(self.booking_url, {"quantity": 2}, format="json", headers=other_headers)
        last = self.client.post(self.booking_url, {"quantity": 1}, format="json", headers=other_headers)
        sold_out = self.client.post(self.booking_url, {"quantity": 1}, format="json", headers={"X-User-Id": "usr-03"})

        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.data["status"], "CONFIRMED")
        self.assertTrue(first.data["created_at"].endswith("Z"))
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.data, {"code": "insufficient_capacity", "available_seats": 1})
        self.assertEqual(last.status_code, 201)
        self.assertEqual(sold_out.status_code, 409)
        self.assertEqual(sold_out.data["available_seats"], 0)
        confirmed = Booking.objects.filter(event=self.event, status=BookingStatus.CONFIRMED)
        self.assertCountEqual(confirmed.values_list("quantity", flat=True), [2, 1])

    def test_owner_can_cancel_and_rebook_the_released_seats(self):
        original = self.client.post(self.booking_url, {"quantity": 3}, format="json", headers=USER_HEADERS)
        self.assertEqual(original.status_code, 201)
        cancellation_url = reverse("booking-cancel", args=[original.data["id"]])

        duplicate = self.client.post(self.booking_url, {"quantity": 1}, format="json", headers=USER_HEADERS)
        cancelled = self.client.post(cancellation_url, headers=USER_HEADERS)
        replacement = self.client.post(self.booking_url, {"quantity": 3}, format="json", headers=USER_HEADERS)
        repeated_cancel = self.client.post(cancellation_url, headers=USER_HEADERS)
        history = self.client.get(self.history_url, headers=USER_HEADERS)

        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.data, {"code": "confirmed_booking_already_exists"})
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.data, original.data | {"status": "CANCELLED"})
        self.assertEqual(replacement.status_code, 201)
        self.assertNotEqual(replacement.data["id"], cancelled.data["id"])
        self.assertEqual(repeated_cancel.status_code, 200)
        self.assertEqual(repeated_cancel.data, cancelled.data)
        self.assertEqual(history.status_code, 200)
        self.assertEqual(
            [(entry["id"], entry["status"]) for entry in history.data["results"]],
            [(replacement.data["id"], "CONFIRMED"), (original.data["id"], "CANCELLED")],
        )

    def test_cancellation_requires_the_owner(self):
        booking = Booking.objects.create(event=self.event, user_id="usr-01", quantity=1)
        cancellation_url = reverse("booking-cancel", args=[booking.pk])
        unknown_booking_url = reverse("booking-cancel", args=[booking.pk + 1])

        invalid_user = self.client.post(cancellation_url)
        other_user = self.client.post(cancellation_url, headers={"X-User-Id": "usr-02"})
        missing = self.client.post(unknown_booking_url, headers=USER_HEADERS)

        self.assertEqual(invalid_user.status_code, 400)
        self.assertEqual(other_user.status_code, 404)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(other_user.data, missing.data)
        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CONFIRMED)

    def test_history_is_paginated_and_scoped_to_the_header_user(self):
        other_event = Event.objects.create(name="Other workshop", starts_at=EVENT_START, capacity=30)
        bookings = Booking.objects.bulk_create([
            Booking(event=other_event, user_id="usr-01", quantity=1, status=BookingStatus.CANCELLED)
            for _ in range(21)
        ])
        Booking.objects.filter(user_id="usr-01").update(created_at=EVENT_START)
        other = Booking.objects.create(event=self.event, user_id="usr-02", quantity=1)
        expected_ids = [booking.pk for booking in reversed(bookings)]

        first = self.client.get(self.history_url, headers=USER_HEADERS)
        second = self.client.get(self.history_url, {"page": 2}, headers=USER_HEADERS)
        other_history = self.client.get(self.history_url, headers={"X-User-Id": "usr-02"})
        empty_history = self.client.get(self.history_url, headers={"X-User-Id": "usr-03"})

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data["count"], 21)
        self.assertEqual([item["id"] for item in first.data["results"]], expected_ids[:20])
        self.assertIn("page=2", first.data["next"])
        self.assertEqual(first.data["results"][0]["event_name"], other_event.name)
        self.assertEqual(first.data["results"][0]["event_starts_at"], "2099-06-15T18:00:00Z")
        self.assertEqual(first.data["results"][0]["status"], "CANCELLED")
        self.assertEqual(second.status_code, 200)
        self.assertEqual([item["id"] for item in second.data["results"]], expected_ids[20:])
        self.assertEqual([item["id"] for item in other_history.data["results"]], [other.pk])
        self.assertEqual(empty_history.status_code, 200)
        self.assertEqual(empty_history.data["results"], [])

    def test_database_rejects_invalid_capacity_quantity_and_status(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Event.objects.create(name="No seats", starts_at=EVENT_START, capacity=0)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Booking.objects.create(event=self.event, user_id="usr-01", quantity=0)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Booking.objects.create(event=self.event, user_id="usr-01", quantity=1, status="INVALID")


class BookingConcurrencyTests(APITransactionTestCase):
    def setUp(self):
        User.objects.bulk_create([User(id="usr-01"), User(id="usr-02")])

    @staticmethod
    def book_from_another_connection(booking_url, user_id):
        try:
            return APIClient().post(
                booking_url, {"quantity": 2}, format="json", headers={"X-User-Id": user_id}
            )
        finally:
            connection.close()

    def assert_waits_for_current_transaction(self, pending_request):
        deadline = monotonic() + 5
        with connection.cursor() as cursor:
            while monotonic() < deadline and not pending_request.done():
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_locks "
                    "WHERE NOT granted AND pg_backend_pid() = ANY(pg_blocking_pids(pid)))"
                )
                if cursor.fetchone()[0]:
                    return
                sleep(0.01)
        self.fail("The pending request did not wait for the current transaction's lock.")

    def test_concurrent_requests_cannot_overbook_the_same_event(self):
        event = Event.objects.create(name="Workshop", starts_at=EVENT_START, capacity=3)
        booking_url = reverse("booking-create", args=[event.pk])

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                first = self.client.post(booking_url, {"quantity": 2}, format="json", headers=USER_HEADERS)
                self.assertEqual(first.status_code, 201)
                second_request = pool.submit(self.book_from_another_connection, booking_url, "usr-02")
                self.assert_waits_for_current_transaction(second_request)
            second = second_request.result(timeout=5)

        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.data["available_seats"], 1)
        self.assertEqual(list(Booking.objects.filter(event=event).values_list("quantity", flat=True)), [2])

    def test_concurrent_requests_for_the_same_user_cannot_create_two_confirmed_bookings(self):
        event = Event.objects.create(name="Workshop", starts_at=EVENT_START, capacity=4)
        booking_url = reverse("booking-create", args=[event.pk])

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                first = self.client.post(booking_url, {"quantity": 2}, format="json", headers=USER_HEADERS)
                self.assertEqual(first.status_code, 201)
                second_request = pool.submit(self.book_from_another_connection, booking_url, "usr-01")
                self.assert_waits_for_current_transaction(second_request)
            second = second_request.result(timeout=5)

        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.data, {"code": "confirmed_booking_already_exists"})
        self.assertEqual(list(Booking.objects.filter(event=event).values_list("pk", flat=True)), [first.data["id"]])

    def test_user_can_rebook_seats_released_by_their_concurrent_cancellation(self):
        event = Event.objects.create(name="Workshop", starts_at=EVENT_START, capacity=2)
        original = Booking.objects.create(event=event, user_id="usr-01", quantity=2)
        cancellation_url = reverse("booking-cancel", args=[original.pk])
        booking_url = reverse("booking-create", args=[event.pk])

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                cancelled = self.client.post(cancellation_url, headers=USER_HEADERS)
                self.assertEqual(cancelled.status_code, 200)
                pending_booking = pool.submit(self.book_from_another_connection, booking_url, original.user_id)
                self.assert_waits_for_current_transaction(pending_booking)
            replacement = pending_booking.result(timeout=5)

        self.assertEqual(replacement.status_code, 201)
        confirmed = Booking.objects.filter(event=event, status=BookingStatus.CONFIRMED)
        self.assertEqual(list(confirmed.values_list("id", "quantity")), [(replacement.data["id"], 2)])

    def test_reservation_waits_for_a_concurrent_user_deletion(self):
        event = Event.objects.create(name="Workshop", starts_at=EVENT_START, capacity=2)
        booking_url = reverse("booking-create", args=[event.pk])
        user_url = reverse("user-detail", args=["usr-01"])

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                deleted = self.client.delete(user_url)
                self.assertEqual(deleted.status_code, 204)
                pending_booking = pool.submit(self.book_from_another_connection, booking_url, "usr-01")
                self.assert_waits_for_current_transaction(pending_booking)
            booking = pending_booking.result(timeout=5)

        self.assertEqual(booking.status_code, 404)
        self.assertEqual(booking.data, {"detail": "User not found."})
        self.assertFalse(Booking.objects.exists())
        self.assertFalse(User.objects.filter(pk="usr-01").exists())
