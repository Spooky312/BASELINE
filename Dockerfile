# Baseline — self-hosted Garmin + Apple Health dashboard.
FROM python:3.15-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # /data is the mounted volume: database, CSVs and the cached bearer token.
    HOME=/data \
    GARMIN_DB=/data/garmin.db \
    GARMIN_CSV_DIR=/data/csv \
    GARMIN_KEY_FILE=/data/.config/garmin/connect-personal-api-key \
    # Where compose mounts the off-machine backup folder (BACKUP_MIRROR in .env).
    BACKUP_MIRROR_MOUNT=/mirror \
    # Must listen on all interfaces for Docker's port mapping to reach it.
    # compose publishes it to the host's loopback only.
    HOST=0.0.0.0 \
    PORT=8765 \
    NO_BROWSER=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY baseline/ ./baseline/
COPY server.py pull.py import_apple_health.py backup.py ./
COPY web/ ./web/

EXPOSE 8765
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request as u,sys; sys.exit(0 if u.urlopen('http://127.0.0.1:8765/api/state',timeout=4).status==200 else 1)"

# The SDK caches its bearer token under $HOME; make sure the path exists on the
# mounted volume before the server starts.
CMD ["sh", "-c", "mkdir -p \"$HOME/.config/garmin\" && exec python -m baseline.dashboard.server"]
