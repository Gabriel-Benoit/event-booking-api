import csv
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive

from account.models import User
from booking.models import Booking, BookingStatus, Event


def load_rows(path, columns, build_record):
    records = {}
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            if not reader.fieldnames or len(reader.fieldnames) != len(columns) or set(reader.fieldnames) != set(columns):
                raise CommandError(f"{path}: expected columns {', '.join(columns)}.")
            for row in reader:
                if None in row or None in row.values():
                    raise CommandError(f"{path}:{reader.line_num}: unexpected number of columns.")
                values = {key: value.strip() for key, value in row.items()}
                source_id = values["id"]
                if not source_id or source_id in records:
                    raise CommandError(f"{path}:{reader.line_num}: missing or duplicate id {source_id!r}.")
                try:
                    records[source_id] = build_record(values)
                except (ValidationError, ValueError, OverflowError) as error:
                    raise CommandError(f"{path}:{reader.line_num}: {error}") from error
    except (OSError, UnicodeError, csv.Error) as error:
        raise CommandError(f"{path}: {error}") from error
    return records


def read_datetime(value):
    result = parse_datetime(value)
    if result is None or is_naive(result):
        raise ValueError(f"{value!r} must be an ISO 8601 date-time with a time zone.")
    return result


def read_seats(value):
    quantity = int(value)
    if quantity < 1:
        raise ValueError("Seat counts must be positive integers.")
    return quantity


def build_user(row):
    user = User(id=row["id"], name=row["name"], email=row["email"])
    user.full_clean(validate_unique=False, validate_constraints=False)
    return user


def build_event(row):
    event = Event(
        source_id=row["id"], name=row["name"], starts_at=read_datetime(row["starts_at"]),
        capacity=read_seats(row["capacity"]),
    )
    event.full_clean(validate_unique=False, validate_constraints=False)
    return event


def build_booking(row):
    booking = Booking(
        source_id=row["id"], user_id=row["user_id"], quantity=read_seats(row["seats"]),
        status=row["status"], created_at=read_datetime(row["created_at"]),
    )
    booking.full_clean(exclude=["event", "user"], validate_unique=False, validate_constraints=False)
    return booking, row["event_id"]


@transaction.atomic
def import_records(users, events, bookings):
    event_by_source = {}
    events_created = 0
    # Lock events in a stable order before writing users or checking occupied seats.
    for source_id, sample in sorted(events.items()):
        event, created = Event.objects.select_for_update().get_or_create(
            source_id=source_id,
            defaults={"name": sample.name, "starts_at": sample.starts_at, "capacity": sample.capacity},
        )
        event_by_source[source_id] = event
        events_created += created

    users_created = 0
    for user_id, sample in sorted(users.items()):
        user, created = User.objects.select_for_update(no_key=True).get_or_create(
            pk=user_id, defaults={"name": sample.name, "email": sample.email}
        )
        users_created += created
        missing_fields = []
        for field in ("name", "email"):
            value = getattr(sample, field)
            if value and not getattr(user, field):
                setattr(user, field, value)
                missing_fields.append(field)
        if missing_fields:
            user.save(update_fields=missing_fields)

    existing_ids = set(Booking.objects.filter(source_id__in=bookings).values_list("source_id", flat=True))
    occupied = dict(
        Booking.objects.filter(event__in=event_by_source.values(), status=BookingStatus.CONFIRMED)
        .values("event_id")
        .annotate(total=Sum("quantity"))
        .values_list("event_id", "total")
    )
    new_bookings = []
    for source_id, (booking, event_source_id) in bookings.items():
        if source_id in existing_ids:
            continue
        event = event_by_source[event_source_id]
        if booking.status == BookingStatus.CONFIRMED:
            total = occupied.get(event.pk, 0) + booking.quantity
            if total > event.capacity:
                raise CommandError(f"bookings.csv: {source_id} exceeds the capacity of {event_source_id}.")
            occupied[event.pk] = total
        booking.event = event
        new_bookings.append(booking)

    Booking.objects.bulk_create(new_bookings)
    return users_created, events_created, len(new_bookings)


class Command(BaseCommand):
    help = "Import users, events and bookings from the sample CSV files."

    def add_arguments(self, parser):
        parser.add_argument("--data-dir", type=Path, default=Path("data"), help="Directory containing the three CSV files.")

    def handle(self, *args, **options):
        data_dir = Path(options["data_dir"])
        users = load_rows(data_dir / "users.csv", ("id", "name", "email"), build_user)
        events = load_rows(data_dir / "events.csv", ("id", "name", "starts_at", "capacity"), build_event)
        bookings = load_rows(
            data_dir / "bookings.csv", ("id", "event_id", "user_id", "seats", "status", "created_at"), build_booking
        )
        for source_id, (booking, event_source_id) in bookings.items():
            if event_source_id not in events:
                raise CommandError(f"bookings.csv: {source_id} references unknown event {event_source_id!r}.")
            if booking.user_id not in users:
                raise CommandError(f"bookings.csv: {source_id} references unknown user {booking.user_id!r}.")

        user_count, event_count, booking_count = import_records(users, events, bookings)
        self.stdout.write(self.style.SUCCESS(
            f"Created {user_count} users, {event_count} events, and {booking_count} bookings."
        ))
