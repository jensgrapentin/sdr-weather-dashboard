#!/bin/sh
if [ -x /opt/sdrplay_api/sdrplay_apiService ]; then
  /opt/sdrplay_api/sdrplay_apiService &
  sleep 2
elif command -v sdrplay_apiService >/dev/null 2>&1; then
  sdrplay_apiService &
  sleep 2
fi
exec python3 /app/app.py
