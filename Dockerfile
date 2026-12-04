FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt && python -m playwright install --with-deps chromium
COPY backend ./backend
COPY docs/data.json ./docs/data.json
COPY docs/contests.json ./docs/contests.json
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "backend.server"]
