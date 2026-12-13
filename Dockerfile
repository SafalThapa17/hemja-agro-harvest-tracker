# Public demo image (Hugging Face Spaces, or any Docker host).
# Runs on made-up demo data only; see db_path.py for what public mode switches off.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*
ENV TZ=Asia/Kathmandu

RUN useradd -m -u 1000 user
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user . .
USER user

ENV HARVEST_PUBLIC=1 \
    PORT=7860 \
    PYTHONUNBUFFERED=1
EXPOSE 7860

# One worker so every request sees the same demo database; threads for concurrency.
CMD gunicorn --workers 1 --threads 8 --timeout 120 --bind 0.0.0.0:${PORT} "app:create_app()"
