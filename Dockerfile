FROM python:3.14-slim

RUN apt-get update && apt-get install -y \
    sqlite3 \
    git \
    grep \
    procps \
    curl \
    ripgrep \
    jq \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY frontend/ ./frontend/

COPY start.sh .
RUN chmod +x start.sh

CMD ["./start.sh"]
