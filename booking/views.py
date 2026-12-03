import re

from rest_framework import generics, status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from account.models import USER_ID_PATTERN, User

from .models import Booking, Event
from .serializers import BookingListSerializer, BookingRequestSerializer, BookingSerializer, EventSerializer
from .services import ConfirmedBookingAlreadyExists, InsufficientCapacity, cancel_booking, reserve_seats


def get_user_id(request):
    user_id = request.headers.get("X-User-Id", "")
    if not re.fullmatch(USER_ID_PATTERN, user_id):
        raise ValidationError({"X-User-Id": "Use 1 to 64 ASCII letters, digits, hyphens or underscores."})
    return user_id


def get_existing_user_id(request):
    user_id = get_user_id(request)
    if not User.objects.filter(pk=user_id).exists():
        raise NotFound("User not found.")
    return user_id


class EventCreateView(generics.CreateAPIView):
    serializer_class = EventSerializer
    parser_classes = [JSONParser]


@api_view(["POST"])
@parser_classes([JSONParser])
def create_booking(request, event_id):
    user_id = get_user_id(request)
    serializer = BookingRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        booking = reserve_seats(
            event_id=event_id,
            user_id=user_id,
            quantity=serializer.validated_data["quantity"],
        )
    except Event.DoesNotExist as error:
        raise NotFound("Event not found.") from error
    except User.DoesNotExist as error:
        raise NotFound("User not found.") from error
    except InsufficientCapacity as error:
        return Response(
            {"code": "insufficient_capacity", "available_seats": error.available_seats},
            status=status.HTTP_409_CONFLICT,
        )
    except ConfirmedBookingAlreadyExists:
        return Response({"code": "confirmed_booking_already_exists"}, status=status.HTTP_409_CONFLICT)

    return Response(BookingSerializer(booking).data, status=status.HTTP_201_CREATED)


@api_view(["POST"])
def cancel_my_booking(request, booking_id):
    user_id = get_existing_user_id(request)
    try:
        booking = cancel_booking(booking_id=booking_id, user_id=user_id)
    except Booking.DoesNotExist as error:
        raise NotFound("Booking not found.") from error

    return Response(BookingSerializer(booking).data)


class BookingPagination(PageNumberPagination):
    page_size = 20


class MyBookingsView(generics.ListAPIView):
    serializer_class = BookingListSerializer
    pagination_class = BookingPagination

    def get_queryset(self):
        user_id = get_existing_user_id(self.request)
        return Booking.objects.filter(user_id=user_id).select_related("event").order_by("-created_at", "-id")
