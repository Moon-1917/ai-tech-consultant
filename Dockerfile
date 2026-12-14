FROM node:24-bookworm-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/tmp/businesslabs-data \
    KNOWLEDGE_DAILY_SYNC=0 \
    KNOWLEDGE_VISION=0 \
    LLM_PROVIDER=gemini \
    PUBLIC_DEMO=1 \
    CONSULTANT_BIND_HOST=0.0.0.0 \
    CONSULTANT_ALLOWED_HOSTS=*

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN python3 -m venv /app/.venv \
    && /app/.venv/bin/pip install --no-cache-dir -r requirements.txt

COPY . .
RUN npm ci --prefix task2-inbox-agent \
    && npm ci --prefix frontend \
    && npm --prefix task2-inbox-agent run build \
    && npm --prefix frontend run build

EXPOSE 10000
CMD ["/app/.venv/bin/python", "start.py", "--serve"]
