FROM python:3.12-slim AS base

# Create non-root user matching docker-compose hardening
RUN groupadd -g 1000 app && useradd -u 1000 -g 1000 -m -d /home/app app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install deps first so Docker layer caching works
COPY requirements.txt .
RUN pip install -r requirements.txt

# Copy source
COPY src ./src
COPY data ./data
COPY alembic ./alembic
COPY alembic.ini .

# Ownership
RUN chown -R app:app /app

USER app

EXPOSE 8000

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
