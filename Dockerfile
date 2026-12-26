FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 rtl-433 soapysdr-module-rtlsdr tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY app.py index.html chart.js /app/
ENV PORT=8074 DB_PATH=/data/wetter.db STATION_NAME="Meine Wetterstation" LATITUDE=53.81 LONGITUDE=13.76 FREQUENCY=868.3M SAMPLE_RATE=1000k SENSOR_MODEL="" RTL_DEVICE="" OWRX_CONTAINER="" OWRX_URL=""
EXPOSE 8074
VOLUME ["/data"]
CMD ["python3", "/app/app.py"]
