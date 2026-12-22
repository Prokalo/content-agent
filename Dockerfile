FROM python:3.13-slim

RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY content_agent ./content_agent

ENV DATA_DIR=/data PYTHONUNBUFFERED=1
# One worker on purpose: the scheduler runs inside it.
CMD ["sh", "-c", "gunicorn -w 1 --threads 4 --timeout 120 -b 0.0.0.0:${PORT:-8000} content_agent.app:app"]
