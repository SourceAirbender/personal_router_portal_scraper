# Dockerfile (ONLINE Flask Toggle API for PiVPN with Chrome for Testing 142)
FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive

WORKDIR /app


RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 \
    libgdk-pixbuf-2.0-0 \
    libgtk-3-0 \
    libx11-6 \
    libx11-xcb1 \
    libxcb1 \
    libxcomposite1 \
    libxcursor1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxi6 \
    libxrandr2 \
    libxrender1 \
    libxtst6 \
    libdrm2 \
    libgbm1 \
    libasound2 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libatspi2.0-0 \
    libxkbcommon0 \
    libpango-1.0-0 \
    libharfbuzz0b \
    fonts-liberation \
    xdg-utils \
    ca-certificates \
    curl \
    unzip \
 && rm -rf /var/lib/apt/lists/*

# ----------------------------------------------------
# Python deps 
# ----------------------------------------------------
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# ----------------------------------------------------
# Fetch Chrome for Testing + Chromedriver (Linux x64)
# Version: 142.0.7444.175 (stable)
# ----------------------------------------------------
ARG CHROME_VERSION=142.0.7444.175
ARG CFT_BASE_URL=https://storage.googleapis.com/chrome-for-testing-public

RUN mkdir -p /app/bin \
 && curl -L "${CFT_BASE_URL}/${CHROME_VERSION}/linux64/chrome-linux64.zip" -o /tmp/chrome-linux64.zip \
 && unzip /tmp/chrome-linux64.zip -d /tmp/ \
 && mv /tmp/chrome-linux64 /app/bin/chrome-linux64 \
 && rm -f /tmp/chrome-linux64.zip \
 \
 && curl -L "${CFT_BASE_URL}/${CHROME_VERSION}/linux64/chromedriver-linux64.zip" -o /tmp/chromedriver-linux64.zip \
 && unzip /tmp/chromedriver-linux64.zip -d /tmp/ \
 && mv /tmp/chromedriver-linux64/chromedriver /app/bin/chromedriver \
 && rm -rf /tmp/chromedriver-linux64 /tmp/chromedriver-linux64.zip \
 \
 && chmod -R a+rX /app/bin \
 && chmod +x /app/bin/chrome-linux64/chrome /app/bin/chromedriver \
 \
 # Build-time sanity check
 && /app/bin/chrome-linux64/chrome --version \
 && /app/bin/chromedriver --version

# ----------------------------------------------------
# Application stuffs
# ----------------------------------------------------
COPY scraper_archer_router.py prometheus_router_exporter.py ./


ENV FLASK_PORT=5000 \
    HEADLESS=True \
    STATE_FILE=/data/client_state.json \
    DEBUG_DIR=/data/debug \
    LOG_LEVEL=INFO \
    BROWSER_BINARY_LINUX=/app/bin/chrome-linux64/chrome \
    CHROMEDRIVER_PATH_LINUX=/app/bin/chromedriver

VOLUME ["/data"]

CMD ["python", "prometheus_router_exporter.py"]
