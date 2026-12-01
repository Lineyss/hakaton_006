FROM python:3.15.2-slim

EXPOSE 8000

WORKDIR /app
COPY . .

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libcurl4-openssl-dev \
    libssl-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir -r req.txt

RUN mkdir -p /app/output

CMD ["python", "app.py"]
