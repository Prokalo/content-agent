FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Headless Chromium renders the picture frames (content_agent/frame.py).
RUN python -m playwright install --with-deps chromium
COPY content_agent ./content_agent

ENV DATA_DIR=/data PYTHONUNBUFFERED=1
# One worker on purpose: the scheduler runs inside it.
CMD ["sh", "-c", "gunicorn -w 1 --threads 4 --timeout 120 -b 0.0.0.0:${PORT:-8000} content_agent.app:app"]
