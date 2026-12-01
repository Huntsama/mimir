FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-ocr.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-ocr.txt
COPY mimir ./mimir
COPY web ./web
COPY scripts ./scripts
# The index is not part of the image (data/ is not in the repository): mount it at /app/data.
RUN useradd -m -u 1000 mimir && mkdir -p /app/data && chown -R mimir /app
USER mimir
EXPOSE 8080
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8080/api/health')"
# One worker: the in-memory backend keeps the index in the process, so each extra worker would hold its own copy
# and miss uploads made through the others. The rate limit in api.py is per process too.
CMD ["uvicorn", "mimir.api:app", "--host", "0.0.0.0", "--port", "8080"]
