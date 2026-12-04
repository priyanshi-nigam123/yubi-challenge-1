# Pinned base image + pinned requirements.txt => reproducible build.
FROM python:3.12.10-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONHASHSEED=0 PYTHONPATH=/app/src
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Default: end-to-end run on sample data (~30 s). Tests: docker run --rm yubi-bond-engine python -m pytest
CMD ["python", "-m", "bondengine.run"]
