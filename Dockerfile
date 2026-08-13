FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend/app /app/app
COPY backend/alembic.ini /app/alembic.ini
COPY backend/migrations /app/migrations
COPY scripts /app/scripts
COPY frontend /app/frontend
COPY .streamlit /app/.streamlit

ENV PYTHONPATH=/app

# Default command runs the API. The frontend service overrides it in
# docker-compose.yml to run Streamlit from this same image.
EXPOSE 8000 8501
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--loop", "asyncio"]
