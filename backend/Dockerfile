FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app
COPY migrations /app/migrations
COPY scripts /app/scripts
COPY tests /app/tests
COPY alembic.ini /app/alembic.ini

# Absolute imports rooted at `app` (and at `migrations` for Alembic) resolve
# from /app, for uvicorn, the scripts, and pytest alike.
ENV PYTHONPATH=/app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--loop", "asyncio"]
