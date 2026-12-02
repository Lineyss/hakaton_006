FROM python:3.15.2-slim

EXPOSE 8000

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libcurl4-openssl-dev \
    libssl-dev \
    libglib2.0-0 \
    libnss3 \
    libatk-bridge2.0-0 \
    libxkbcommon0 \
    libgbm1 \
    libasound2 \
    libgtk-3-0 \
    libxcomposite1 \
    libxdamage1 \
    libxrandr2 \
    libxinerama1 \
    libxcursor1 \
    libxss1 \
    libxext6 \
    libxrender1 \
    libdbus-1-3 \
    libdrm2 \
    libpango-1.0-0 \
    libcairo2 \
    fonts-liberation \
    libatspi2.0-0 \
    libx11-xcb1 \
    libxcb1 \
    libxfixes3 \
    xvfb \ 
    xauth \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY . .

RUN pip install --no-cache-dir -r req.txt
    
RUN patchright install chromium

RUN mkdir -p /app/output

CMD ["python", "app.py"]
