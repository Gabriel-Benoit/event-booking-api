from django.urls import path

from .views import EventCreateView, MyBookingsView, cancel_my_booking, create_booking


urlpatterns = [
    path("events/", EventCreateView.as_view(), name="event-create"),
    path("events/<int:event_id>/bookings/", create_booking, name="booking-create"),
    path("me/bookings/", MyBookingsView.as_view(), name="my-bookings"),
    path("me/bookings/<int:booking_id>/cancel/", cancel_my_booking, name="booking-cancel"),
]
