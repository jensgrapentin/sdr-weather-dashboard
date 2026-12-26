import http.server, socketserver, subprocess, json, datetime, sqlite3, threading, time, urllib.parse, urllib.request, csv, io, math, os, shutil

PORT = int(os.getenv("PORT", "8074"))
DB_PATH = os.getenv("DB_PATH", "/data/wetter.db")
STATION_NAME = os.getenv("STATION_NAME", "Meine Wetterstation")
LATITUDE = float(os.getenv("LATITUDE", "53.81"))
LONGITUDE = float(os.getenv("LONGITUDE", "13.76"))
FREQUENCY = os.getenv("FREQUENCY", "868.3M")
SAMPLE_RATE = os.getenv("SAMPLE_RATE", "1000k")
SENSOR_MODEL = os.getenv("SENSOR_MODEL", "")
RTL_DEVICE = os.getenv("RTL_DEVICE", "")
OWRX_CONTAINER = os.getenv("OWRX_CONTAINER", "")
OWRX_URL = os.getenv("OWRX_URL", "")

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    os.makedirs(os.path.join(os.path.dirname(DB_PATH), "backups"), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS measurements (ts INTEGER PRIMARY KEY, temp REAL, hum REAL, wind REAL, gust REAL, wdir INTEGER, rain REAL, batt INTEGER, press REAL)")
    conn.commit(); conn.close()

def get_last_db_row():
    try:
        conn = sqlite3.connect(DB_PATH)
        r = conn.execute("SELECT temp, hum, wind, gust, wdir, rain, batt, press FROM measurements WHERE temp IS NOT NULL ORDER BY ts DESC LIMIT 1").fetchone()
        conn.close()
        if r: return {"temperature_C": r[0], "humidity": r[1], "wind_avg_m_s": r[2], "wind_max_m_s": r[3], "wind_dir_deg": r[4], "rain_mm": r[5], "battery_ok": r[6], "pressure_hPa": r[7]}
    except Exception: pass
    return dict()

def calc_dew_and_feels(t, h, w):
    if t is None or h is None or h <= 0: return None, t
    gamma = (17.62 * t) / (243.12 + t) + math.log(h / 100.0)
    dew = round((243.12 * gamma) / (17.62 - gamma), 1)
    kmh = (w or 0) * 3.6
    feels = round(13.12 + 0.6215 * t - 11.37 * (kmh ** 0.16) + 0.3965 * t * (kmh ** 0.16), 1) if (t <= 10.0 and kmh > 4.8) else round(t, 1)
    return dew, feels

def build_forecast(latest, rows_3h):
    if not latest or latest[1] is None: return "⏳ Sammle Trenddaten..."
    t, h, w, g, wdir, rain_now = latest[1], latest[2] or 0, latest[3] or 0, latest[4] or 0, latest[5] or 0, latest[6] or 0
    dew, _ = calc_dew_and_feels(t, h, w)
    spread = (t - dew) if dew is not None else 5.0
    first_3h = next(iter(rows_3h), None)
    dt_temp = (t - first_3h[1]) if first_3h and first_3h[1] is not None else 0.0
    rain_3h = (rain_now - first_3h[2]) if first_3h and first_3h[2] is not None else 0.0
    if rain_3h > 0.2: icon, txt = "🌧️", "Regnerisch & feucht"
    elif spread <= 0.8 and h >= 95: icon, txt = "🌫️", "Nebel / Hohe Nieselneigung"
    elif g >= 8.0 or (200 <= wdir <= 310 and dt_temp < -1.0): icon, txt = "🌬️", "Windig & wechselhaft"
    elif dt_temp >= 1.2 and h < 85: icon, txt = "🌤️", "Wetterbesserung & milder"
    elif dt_temp <= -1.5 and t <= 2.0: icon, txt = "❄️", "Abkühlung • Frostgefahr"
    elif h < 75: icon, txt = "☀️", "Trocken & überwiegend freundlich"
    else: icon, txt = "⛅", "Wechselnd bewölkt & ruhig"
    return f"{icon} {txt} (Temp-Trend 3h: {dt_temp:+.1f} °C • Taupunkt: {dew} °C)"

def is_owrx_idle():
    if not OWRX_URL: return True
    try:
        with urllib.request.urlopen(f"{OWRX_URL.rstrip('/')}/status.json", timeout=3) as resp:
            return all(s.get("clients", 0) == 0 for s in json.loads(resp.read().decode()).get("sdrs", list()))
    except Exception: return True

def run_single_measure():
    if not is_owrx_idle(): return False
    dev_arg = f"-d {RTL_DEVICE}" if RTL_DEVICE else ""
    base_cmd = f"rtl_433 {dev_arg} -f {FREQUENCY} -s {SAMPLE_RATE} -Y classic -F json -T 35"
    cmd = f"docker exec {OWRX_CONTAINER} {base_cmd}" if OWRX_CONTAINER else base_cmd
    try:
        out = subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL).strip()
        if out:
            last = get_last_db_row()
            conn = sqlite3.connect(DB_PATH)
            for line in out.splitlines():
                try:
                    r = json.loads(line)
                    if SENSOR_MODEL and SENSOR_MODEL.lower() not in r.get("model", "").lower(): continue
                    if not any(k in r for k in ("temperature_C", "humidity", "wind_avg_m_s", "rain_mm")): continue
                    last.update(r)
                    pr = last.get("pressure_hPa") or last.get("barom_hPa") or last.get("pressure")
                    conn.execute("INSERT OR REPLACE INTO measurements VALUES (?,?,?,?,?,?,?,?,?)", (int(time.time()), last.get("temperature_C"), last.get("humidity"), last.get("wind_avg_m_s"), last.get("wind_max_m_s"), last.get("wind_dir_deg"), last.get("rain_mm"), last.get("battery_ok"), pr))
                except Exception: pass
            conn.commit(); conn.close()
            return True
    except Exception: pass
    return False

def collector_loop():
    last_bak = ""
    bak_dir = os.path.join(os.path.dirname(DB_PATH), "backups")
    while True:
        today = datetime.date.today().isoformat()
        if today != last_bak and os.path.exists(DB_PATH):
            try:
                shutil.copy2(DB_PATH, os.path.join(bak_dir, f"wetter_{today}.db"))
                for old in sorted(os.listdir(bak_dir))[:-14]: os.remove(os.path.join(bak_dir, old))
                last_bak = today
            except Exception: pass
        run_single_measure()
        time.sleep(240)

def query_history(rk, det=False):
    spans = {"24h":(86400,300 if det else 900,"%H:%M"),"7d":(604800,900 if det else 3600,"%d.%m. %H:%M"),"14d":(1209600,1800 if det else 7200,"%d.%m. %H:%M"),"30d":(2592000,10800 if det else 86400,"%d.%m. %H:%M" if det else "%d.%m.%Y"),"1y":(31536000,86400,"%d.%m.%Y")}
    sp, bk, fmt = spans.get(rk, spans["24h"])
    now = int(time.time()); st = now - sp
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(f"SELECT (ts/{bk})*{bk} b, ROUND(AVG(temp),1), ROUND(AVG(hum),0), ROUND(AVG(wind),1), ROUND(MAX(gust),1), MAX(rain)-MIN(rain) FROM measurements WHERE ts>=? GROUP BY b ORDER BY b ASC", (st,)).fetchall()
    s = conn.execute("SELECT ROUND(MIN(temp),1),ROUND(MAX(temp),1),ROUND(MIN(hum),0),ROUND(MAX(hum),0),ROUND(MAX(gust),1),ROUND(MAX(rain)-MIN(rain),1) FROM measurements WHERE ts>=?", (st,)).fetchone()
    l = conn.execute("SELECT ts,temp,hum,wind,gust,wdir,rain,batt FROM measurements ORDER BY ts DESC LIMIT 1").fetchone()
    r3 = conn.execute("SELECT ts,temp,rain FROM measurements WHERE ts>=? ORDER BY ts ASC LIMIT 1", (now - 10800,)).fetchall()
    conn.close()
    dew, feels = calc_dew_and_feels(l[1], l[2], l[3]) if l else (None, None)
    return {
        "station": STATION_NAME, "sensor": SENSOR_MODEL or FREQUENCY,
        "latest": {"ts":datetime.datetime.fromtimestamp(l[0]).strftime("%d.%m.%Y %H:%M:%S") if l else "--","temp":l[1] if l and l[1] is not None else "--","hum":int(l[2]) if l and l[2] is not None else "--","wind":l[3] if l and l[3] is not None else "--","gust":l[4] if l and l[4] is not None else "--","wdir":l[5] if l and l[5] is not None else "--","rain":round(l[6],1) if l and l[6] is not None else "--","batt":"OK" if l and l[7]==1 else "--","dew":dew if dew is not None else "--","feels":feels if feels is not None else "--"},
        "forecast": build_forecast(l, r3),
        "stats": {"tMin":s[0] if s and s[0] is not None else "--","tMax":s[1] if s and s[1] is not None else "--","hMin":int(s[2]) if s and s[2] is not None else "--","hMax":int(s[3]) if s and s[3] is not None else "--","gMax":s[4] if s and s[4] is not None else "--","rSum":round(s[5],1) if s and s[5] is not None and s[5]>=0 else 0},
        "labels": list(datetime.datetime.fromtimestamp(r[0]).strftime(fmt) for r in rows),
        "temp":list(r[1] for r in rows),"dew":list(calc_dew_and_feels(r[1], r[2], 0)[0] for r in rows),"hum":list(r[2] for r in rows),"wind":list(r[3] for r in rows),"gust":list(r[4] for r in rows),"rain":list(round(r[5],1) if r[5] is not None and r[5]>=0 else 0 for r in rows)
    }

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        if p.path == "/chart.js":
            self.send_response(200); self.send_header("Content-Type", "application/javascript"); self.end_headers()
            self.wfile.write(open("/app/chart.js", "rb").read())
        elif p.path == "/refresh":
            ok = run_single_measure()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"ok": ok}).encode())
        elif p.path == "/api":
            qs = urllib.parse.parse_qs(p.query)
            rk = next(iter(qs.get("range", ("24h",))), "24h")
            det = next(iter(qs.get("detail", ("0",))), "0") == "1"
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps(query_history(rk, det)).encode("utf-8"))
        elif p.path == "/csv":
            conn = sqlite3.connect(DB_PATH)
            rows = conn.execute("SELECT ts,temp,hum,wind,gust,wdir,rain,batt FROM measurements ORDER BY ts ASC").fetchall()
            conn.close()
            buf = io.StringIO(); w = csv.writer(buf, delimiter=";")
            w.writerow(("Datum_Uhrzeit","Temperatur_C","Taupunkt_C","Gefuehlt_C","Luftfeuchte_Prozent","Wind_ms","Boeen_ms","Windrichtung_Grad","Regen_Gesamt_mm","Batterie"))
            for r in rows:
                dew, feels = calc_dew_and_feels(r[1], r[2], r[3])
                w.writerow((datetime.datetime.fromtimestamp(r[0]).strftime("%Y-%m-%d %H:%M:%S"), r[1], dew, feels, r[2], r[3], r[4], r[5], r[6], r[7]))
            self.send_response(200); self.send_header("Content-Type", "text/csv; charset=utf-8"); self.send_header("Content-Disposition", "attachment; filename=wetter_export.csv"); self.end_headers()
            self.wfile.write(buf.getvalue().encode("utf-8-sig"))
        else:
            html = open("/app/index.html", encoding="utf-8").read()
            html = html.replace("<script>", f"<script>window.ST_LAT={LATITUDE};window.ST_LON={LONGITUDE};")
            html = html.replace('<span id="stTitle">Wetterstation</span>', STATION_NAME).replace('<span id="stSensor">SDR</span>', SENSOR_MODEL or FREQUENCY)
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(html.encode("utf-8"))

init_db()
threading.Thread(target=collector_loop, daemon=True).start()
with socketserver.TCPServer(("", PORT), Handler) as httpd:
    httpd.serve_forever()
