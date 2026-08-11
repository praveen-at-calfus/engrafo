FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir "streamlit>=1.32" "requests==2.32.3"

COPY frontend/ /app/frontend/
COPY .streamlit /app/.streamlit

EXPOSE 8501

CMD ["streamlit", "run", "frontend/streamlit_app.py", \
     "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
