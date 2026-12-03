# Event Booking API

Development setup for an event booking API using Django REST Framework and PostgreSQL.

## Start the project

Run these commands from the repository root with Docker and Docker Compose running.

```powershell
Copy-Item .env.example .env
docker compose up --build -d
docker compose logs -f api
```

On Linux or macOS, use `cp .env.example .env` for the first command. Compose starts PostgreSQL, waits for it to be ready and applies Django migrations before starting the development server.

Open [the health endpoint](http://localhost:8000/api/health/) or request JSON.

```sh
curl -H "Accept: application/json" http://localhost:8000/api/health/
```

In Windows PowerShell, run the command with `curl.exe`.

Expected response is `{"status":"ok"}`. This endpoint checks that the API process responds.

## API

| Request | Inputs | Success |
| --- | --- | --- |
| `POST /api/users/` | JSON with `id` and optional `name` and `email` | `201` with the user |
| `GET /api/users/` | | `200` with all users, sorted by ID |
| `GET /api/users/{id}/` | | `200` with the user |
| `PUT /api/users/{id}/` or `PATCH /api/users/{id}/` | JSON with `name` and/or `email` | `200` with the updated user |
| `DELETE /api/users/{id}/` | | `204` |
| `POST /api/events/` | JSON with `name`, `starts_at` and `capacity` | `201` with the event |
| `POST /api/events/{event_id}/bookings/` | `X-User-Id` header and JSON with `quantity` | `201` with a `CONFIRMED` booking |
| `GET /api/me/bookings/` | `X-User-Id` header and optional `page` query parameter | `200` with 20 bookings per page, newest first |
| `POST /api/me/bookings/{booking_id}/cancel/` | `X-User-Id` header | `200` with the `CANCELLED` booking |

User IDs are case-sensitive and use 1 to 64 ASCII letters, digits, hyphens or underscores. An ID is fixed after creation. Invalid input and duplicate user IDs return `400`. A user with any booking history, including cancelled bookings, cannot be deleted. Deleting that user returns `409` with `{"code":"user_has_bookings"}`.

Create or import users before making booking requests. The `X-User-Id` header identifies the caller for this exercise. Booking creation, history and cancellation return `400` for a missing or malformed header and `404` for an unknown caller. An existing user with no bookings receives an empty history.

Send event dates as ISO 8601 date-times with an explicit time zone. Responses use UTC. Capacity and quantity must be positive JSON integers.

A reservation for an unknown event returns `404`. If the caller already has a `CONFIRMED` booking for that event, a new booking request returns `409` with `code: confirmed_booking_already_exists`. A reservation that exceeds the number of available seats returns `409` with `code: insufficient_capacity` and `available_seats`. History entries include `event_name` and `event_starts_at`.

Cancellation releases every seat in the booking and keeps the entry in the user's history. The caller can book again once they have no confirmed booking for the event. Repeating the cancellation returns `200` with the same `CANCELLED` booking. An unknown booking or a booking owned by another user returns `404`.

### Try the API

Import [the Postman collection](event-booking-api.postman_collection.json) and run it against `http://localhost:8000`. It creates an event, verifies that unknown users cannot book, creates two users, then tests booking, conflicts, cancellation, rebooking and history. Adjust `base_url` in the collection variables if you changed `DJANGO_PORT`.

The following examples use a shell with POSIX quoting. Use the returned event `id` in the booking URL and the returned booking `id` in the cancellation URL.

```sh
curl -X POST http://localhost:8000/api/users/ \
  -H 'Content-Type: application/json' \
  -d '{"id":"demo-user","name":"Alex Morgan"}'

curl -X POST http://localhost:8000/api/events/ \
  -H 'Content-Type: application/json' \
  -d '{"name":"Workshop","starts_at":"2099-06-15T18:00:00Z","capacity":3}'

curl -X POST http://localhost:8000/api/events/1/bookings/ \
  -H 'Content-Type: application/json' -H 'X-User-Id: demo-user' \
  -d '{"quantity":2}'

curl -X POST http://localhost:8000/api/me/bookings/1/cancel/ \
  -H 'X-User-Id: demo-user'

curl -H 'X-User-Id: demo-user' http://localhost:8000/api/me/bookings/
```

Before cancellation, submitting the booking request a second time returns `409` with `{"code":"confirmed_booking_already_exists"}`. The same request from a different registered user returns `409` with `{"code":"insufficient_capacity","available_seats":1}`.

### Capacity under concurrent requests

A booking transaction locks the event row before checking the caller's confirmed bookings and summing the occupied seats. Cancellation acquires the same lock before changing the status. Any future write that changes occupancy or capacity must use the same event lock. The integration tests verify that requests wait for that lock and check the committed bookings.

## Import sample data

Start the Compose services, then import the three CSV files from `data/`.

```sh
docker compose exec api python manage.py import_sample_data
curl -H 'X-User-Id: usr-01' http://localhost:8000/api/me/bookings/
```

Use `--data-dir` to point to a different directory containing `users.csv`, `events.csv` and `bookings.csv`. CSV user IDs such as `usr-01` are used in `X-User-Id`. Events and bookings keep their CSV IDs in `source_id` and receive numeric IDs for the API.

The import preserves booking dates and statuses, including multiple confirmed bookings for the same user and event, and fills missing names and email addresses on existing accounts. You can run it again to add missing records while preserving existing bookings and any cancellations made through the API. A malformed record, unknown reference or capacity conflict rolls back the import.

## Development commands

```sh
docker compose exec api python manage.py check
docker compose exec api python manage.py makemigrations --check --dry-run
docker compose exec api python manage.py test
docker compose down
```

PostgreSQL data persists in the `postgres_data` volume. The values in `.env.example` are for local development. Set `DJANGO_PORT` in `.env` if port 8000 is already in use.
