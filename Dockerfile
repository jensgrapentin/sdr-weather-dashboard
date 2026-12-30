FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends rtl-433 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY app.py index.html chart.js /data/
CMD ["python3", "/data/app.py"]
