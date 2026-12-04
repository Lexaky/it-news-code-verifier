# FastAPI Backend serving REST API + pre-built React/Tailwind SPA (frontend/dist)
# To rebuild frontend assets: cd frontend && npm install && npm run build
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY services/backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY services/shared /app/shared
COPY services/backend /app/backend
COPY frontend/dist /app/static

EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
