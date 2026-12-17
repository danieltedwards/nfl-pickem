# GRIDIRON OS - one container: FastAPI web app + background job worker (separate processes per job).
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src MPLBACKEND=Agg
WORKDIR /app
COPY requirements.lock.txt requirements-app.txt ./
RUN pip install --no-cache-dir -r requirements.lock.txt -r requirements-app.txt
COPY pyproject.toml README.md ./
COPY configs ./configs
COPY src ./src
COPY data ./data
COPY artifacts ./artifacts
COPY deploy/entrypoint.sh /entrypoint.sh
# Mutable state (raw nflverse cache, refreshed features, prediction versions, SQLite) lives on a
# persistent disk mounted at NFL_PICKEM_ROOT; the entrypoint seeds it from the image on first boot.
ENV NFL_PICKEM_ROOT=/var/gridiron PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=10s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/healthz')"
CMD ["/entrypoint.sh"]
