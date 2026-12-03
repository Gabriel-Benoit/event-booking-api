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

Expected response is `{"status":"ok"}`. This endpoint checks that the API process responds.

## Development commands

```sh
docker compose exec api python manage.py check
docker compose exec api python manage.py test
docker compose down
```

PostgreSQL data persists in the `postgres_data` volume. The values in `.env.example` are for local development. Set `DJANGO_PORT` in `.env` if port 8000 is already in use.
