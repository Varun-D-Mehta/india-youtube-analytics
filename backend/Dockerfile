FROM python:3.12-slim AS base

# Create non-root user matching docker-compose hardening
RUN groupadd -g 1000 app && useradd -u 1000 -g 1000 -m -d /home/app app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
RUN chown app:app /app

USER app
ENV PATH="/home/app/.local/bin:${PATH}"

# Install deps first so Docker layer caching works.
# --user installs into /home/app/.local, already owned by app.
COPY --chown=app:app requirements.txt .
RUN pip install --user -r requirements.txt

# Copy source (all COPY --chown so ownership is correct from the start)
COPY --chown=app:app src ./src
COPY --chown=app:app data ./data
COPY --chown=app:app alembic ./alembic
COPY --chown=app:app alembic.ini .

EXPOSE 8000

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
