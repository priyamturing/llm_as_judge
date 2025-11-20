FROM python:3.14-slim

# 1. Install System Dependencies
# sqlite3 is REQUIRED for the agent to query the DB via shell
# git/grep/procps are required for code navigation
RUN apt-get update && apt-get install -y \
    sqlite3 \
    git \
    grep \
    procps \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 2. Python Deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 3. Copy Source Code
COPY src/ ./src/
COPY static/ ./static/

# 4. Startup Script
COPY start.sh .
RUN chmod +x start.sh

CMD ["./start.sh"]