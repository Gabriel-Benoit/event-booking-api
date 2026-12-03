FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN adduser --disabled-password --gecos "" django
COPY manage.py .
COPY config/ config/
COPY account/ account/
COPY booking/ booking/
COPY data/ data/

USER django

EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
