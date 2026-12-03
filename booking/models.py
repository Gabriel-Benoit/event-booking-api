from django.db import models
from django.utils import timezone


class Event(models.Model):
    name = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    capacity = models.PositiveIntegerField()
    source_id = models.CharField(max_length=64, unique=True, null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(capacity__gt=0), name="event_capacity_gt_zero"),
        ]


class BookingStatus(models.TextChoices):
    CONFIRMED = "CONFIRMED", "Confirmed"
    CANCELLED = "CANCELLED", "Cancelled"


class Booking(models.Model):
    event = models.ForeignKey(Event, on_delete=models.PROTECT, db_index=False)
    user = models.ForeignKey("account.User", on_delete=models.PROTECT, related_name="bookings", db_index=False)
    quantity = models.PositiveIntegerField()
    status = models.CharField(max_length=9, choices=BookingStatus.choices, default=BookingStatus.CONFIRMED)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    source_id = models.CharField(max_length=64, unique=True, null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="booking_quantity_gt_zero"),
            models.CheckConstraint(
                condition=models.Q(status__in=BookingStatus.values), name="booking_status_valid"
            ),
        ]
        indexes = [
            models.Index(fields=["event", "status"], name="booking_event_status_idx"),
            models.Index(fields=["user", "-created_at", "-id"], name="booking_user_created_idx"),
        ]
