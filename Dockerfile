FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY docs/data.json ./docs/data.json
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "backend.server"]
