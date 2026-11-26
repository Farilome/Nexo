FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    NEXO_ENV=production NEXO_HOST=0.0.0.0 NEXO_PORT=8000
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
RUN useradd --system --uid 10001 --no-create-home nexo
COPY dominio ./dominio
COPY servicios ./servicios
COPY web ./web
USER nexo
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:%s/health'%os.environ['NEXO_PORT'],timeout=2)"
# Un único proceso: las sesiones y el límite de tasa viven en memoria.
CMD ["python", "-m", "web"]
