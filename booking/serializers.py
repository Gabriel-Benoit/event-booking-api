import re
from datetime import UTC, datetime

from rest_framework import serializers

from .models import Booking, Event


ISO_DATE_TIME = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?"
    r"(?:Z|[+-](?:[01]\d|2[0-3])(?::?[0-5]\d)?)"
)


class EventDateTimeField(serializers.DateTimeField):
    default_error_messages = {"invalid": "Use an ISO 8601 date and time with a time zone."}

    def to_internal_value(self, data):
        if not isinstance(data, str) or not ISO_DATE_TIME.fullmatch(data):
            self.fail("invalid")
        try:
            value = datetime.fromisoformat(data)
        except ValueError:
            self.fail("invalid")
        return super().to_internal_value(value)


class EventSerializer(serializers.ModelSerializer):
    name = serializers.CharField(max_length=200)
    starts_at = EventDateTimeField(default_timezone=UTC)

    class Meta:
        model = Event
        fields = ["id", "name", "starts_at", "capacity"]
        extra_kwargs = {"capacity": {"min_value": 1}}

    def validate_name(self, value):
        if not isinstance(self.initial_data["name"], str):
            raise serializers.ValidationError("Use a JSON string.")
        return value

    def validate_capacity(self, value):
        if type(self.initial_data["capacity"]) is not int:
            raise serializers.ValidationError("Use a JSON integer.")
        return value


class BookingRequestSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1)

    def validate_quantity(self, value):
        if type(self.initial_data["quantity"]) is not int:
            raise serializers.ValidationError("Use a JSON integer.")
        return value


class BookingSerializer(serializers.ModelSerializer):
    event_id = serializers.IntegerField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True, default_timezone=UTC)

    class Meta:
        model = Booking
        fields = ["id", "event_id", "quantity", "status", "created_at"]


class BookingListSerializer(BookingSerializer):
    event_name = serializers.CharField(source="event.name", read_only=True)
    event_starts_at = serializers.DateTimeField(source="event.starts_at", read_only=True, default_timezone=UTC)

    class Meta(BookingSerializer.Meta):
        fields = [*BookingSerializer.Meta.fields, "event_name", "event_starts_at"]
