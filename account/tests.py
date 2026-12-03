from datetime import UTC, datetime

from django.urls import reverse
from rest_framework.test import APITestCase

from booking.models import Booking, BookingStatus, Event

from .models import User


class UserAPITests(APITestCase):
    def test_user_crud(self):
        users_url = reverse("user-list")
        detail_url = reverse("user-detail", args=["alex_1"])
        profile = {"id": "alex_1", "name": "Alex", "email": "alex@example.com"}

        created = self.client.post(users_url, profile, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data, profile)
        self.assertEqual(self.client.get(users_url).data, [profile])
        self.assertEqual(self.client.get(detail_url).data, profile)

        updated = self.client.patch(detail_url, {"name": "Alex Morgan"}, format="json")
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data, profile | {"name": "Alex Morgan"})

        replacement = profile | {"email": "alex.morgan@example.com"}
        replaced = self.client.put(detail_url, replacement, format="json")
        self.assertEqual(replaced.status_code, 200)
        self.assertEqual(replaced.data, replacement)

        self.assertEqual(self.client.delete(detail_url).status_code, 204)
        self.assertEqual(self.client.get(detail_url).status_code, 404)
        self.assertEqual(self.client.get(users_url).data, [])

    def test_user_id_is_required_unique_and_immutable(self):
        users_url = reverse("user-list")
        user = User.objects.create(pk="existing-user", name="Original")
        for payload in ({}, {"id": " existing-user"}, {"id": "x" * 65}, {"id": 123}, {"id": user.pk}):
            with self.subTest(payload=payload):
                response = self.client.post(users_url, payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn("id", response.data)

        detail_url = reverse("user-detail", args=[user.pk])
        response = self.client.patch(detail_url, {"id": "different-user"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("id", response.data)
        self.assertEqual(User.objects.get().pk, user.pk)

    def test_deleting_a_user_with_booking_history_returns_conflict(self):
        user = User.objects.create(pk="existing-user")
        event = Event.objects.create(name="Workshop", starts_at=datetime(2099, 6, 15, 18, tzinfo=UTC), capacity=1)
        booking = Booking.objects.create(event=event, user=user, quantity=1, status=BookingStatus.CANCELLED)

        response = self.client.delete(reverse("user-detail", args=[user.pk]))

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data, {"code": "user_has_bookings"})
        self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertTrue(Booking.objects.filter(pk=booking.pk).exists())
