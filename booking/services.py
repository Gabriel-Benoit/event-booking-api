from django.db import transaction
from django.db.models import Sum

from account.models import User

from .models import Booking, BookingStatus, Event


class InsufficientCapacity(Exception):
    def __init__(self, available_seats: int):
        super().__init__(f"Only {available_seats} seats available.")
        self.available_seats = available_seats


class ConfirmedBookingAlreadyExists(Exception):
    pass


@transaction.atomic
def reserve_seats(*, event_id: int, user_id: str, quantity: int) -> Booking:
    event = Event.objects.select_for_update().get(pk=event_id)
    # Keep the account available until this reservation commits.
    user = User.objects.select_for_update(no_key=True).get(pk=user_id)
    confirmed_bookings = Booking.objects.filter(event=event, status=BookingStatus.CONFIRMED)
    if confirmed_bookings.filter(user_id=user_id).exists():
        raise ConfirmedBookingAlreadyExists

    occupied_seats = confirmed_bookings.aggregate(total=Sum("quantity", default=0))["total"]
    available_seats = event.capacity - occupied_seats
    if quantity > available_seats:
        raise InsufficientCapacity(available_seats)

    return Booking.objects.create(event=event, user=user, quantity=quantity)


@transaction.atomic
def cancel_booking(*, booking_id: int, user_id: str) -> Booking:
    owned_booking = Booking.objects.filter(pk=booking_id, user_id=user_id)
    event_id = owned_booking.values_list("event_id", flat=True).get()

    # Serialize seat releases with new reservations for the same event.
    Event.objects.select_for_update().get(pk=event_id)
    booking = owned_booking.get()
    if booking.status == BookingStatus.CONFIRMED:
        booking.status = BookingStatus.CANCELLED
        booking.save(update_fields=["status"])

    return booking
