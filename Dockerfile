FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STORE_DB_PATH=/data/store.sqlite3

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --system store \
    && useradd --system --gid store store \
    && install -d -o store -g store /data

COPY vegetable_store/ ./vegetable_store/
USER store
EXPOSE 8000

CMD ["python", "-m", "uvicorn", "vegetable_store.main:app", "--host", "0.0.0.0", "--port", "8000"]
