APP_VERSION = "1.0.0"
import ssl
import os, json
RAW_LOG = []
DETECTED_STATIONS = {}
CFG_FILE = "/data/station_config.json"

ALARM_FILE = "/data/alarm_config.json"

PROFILE_FILE = "/data/ui_profile.json"

def load_ui_profile():
    st_name = os.environ.get("STATION_NAME", "My Weather Station")
    default_p = {
        "station_name": st_name,
        "sensor_label": os.environ.get("SENSOR_MODEL", "") or "SDR Sensor",
        "lat": float(os.environ.get("LATITUDE", "53.81") or 53.81),
        "lon": float(os.environ.get("LONGITUDE", "13.76") or 13.76),
        "file_prefix": "weather_station"
    }
    if os.path.exists(PROFILE_FILE):
        try:
            with open(PROFILE_FILE, "r", encoding="utf-8") as pf:
                default_p.update(json.load(pf))
        except Exception:
            pass
    return default_p

def save_ui_profile(data):
    p = load_ui_profile()
    p.update(data)
    with open(PROFILE_FILE, "w", encoding="utf-8") as pf:
        json.dump(p, pf)
    return p

LAST_ALERT_TS = {}

def ensure_uvi_col():
    try:
        conn = sqlite3.connect(DB_PATH)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(measurements)").fetchall()]
        if "uvi" not in cols:
            conn.execute("ALTER TABLE measurements ADD COLUMN uvi REAL")
            conn.commit()
        conn.close()
    except Exception:
        pass

ensure_uvi_col()

def load_alarm_cfg():
    default_cfg = {
        "webhook_url": "",
        "frost_enabled": True,
        "frost_temp": 1.0,
        "wind_enabled": True,
        "wind_bft": 6,
        "rain_enabled": False,
        "batt_enabled": True
    }
    if os.path.exists(ALARM_FILE):
        try:
            with open(ALARM_FILE, "r", encoding="utf-8") as af:
                default_cfg.update(json.load(af))
        except Exception:
            pass
    return default_cfg

def save_alarm_cfg(data):
    cfg = load_alarm_cfg()
    cfg.update(data)
    with open(ALARM_FILE, "w", encoding="utf-8") as af:
        json.dump(cfg, af)
    return cfg

def send_webhook_msg(title, msg):
    cfg = load_alarm_cfg()
    url = cfg.get("webhook_url", "").strip()
    if not url:
        return False, "Keine Webhook-URL hinterlegt"
    try:
        if "ntfy.sh" in url or "/ntfy" in url:
            req = urllib.request.Request(url, data=msg.encode("utf-8"), headers={"Title": title})
        else:
            payload = json.dumps({"text": f"{title}: {msg}", "content": f"**{title}**\n{msg}", "title": title, "message": msg}).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=6)
        return True, "Gesendet"
    except Exception as e:
        return False, str(e)

def check_weather_alerts(last):
    cfg = load_alarm_cfg()
    if not cfg.get("webhook_url", "").strip():
        return
    now = time.time()
    def trigger(key, title, text, cooldown=14400):
        if now - LAST_ALERT_TS.get(key, 0) >= cooldown:
            ok, _ = send_webhook_msg(title, text)
            if ok:
                LAST_ALERT_TS[key] = now

    t = last.get("temperature_C")
    g = last.get("wind_max_m_s") or last.get("wind_avg_m_s")
    batt = last.get("battery_ok")
    if cfg.get("frost_enabled") and t is not None and t <= float(cfg.get("frost_temp", 1.0)):
        trigger("frost", "Frostwarnung Wetterstation", f"Temperatur auf {t:.1f} °C gefallen!")
    if cfg.get("wind_enabled") and g is not None:
        limits = [0.3,1.6,3.4,5.5,8.0,10.8,13.9,17.2,20.8,24.5,28.5,32.7]
        bft = next((i for i, v in enumerate(limits) if g < v), 12)
        if bft >= int(cfg.get("wind_bft", 6)):
            trigger("wind", f"Starkwindwarnung ({bft} Bft)", f"Windböe mit {bft} Bft ({g:.1f} m/s / {g*1.94384:.1f} kn) gemessen!")
    if cfg.get("batt_enabled") and batt is not None and int(batt) == 0:
        trigger("batt", "Batteriewarnung Wetterstation", "Die Batterie der Ausseneinheit ist schwach (battery_ok = 0)!", 43200)


def load_station_cfg():
    if os.path.exists(CFG_FILE):
        try:
            with open(CFG_FILE, "r", encoding="utf-8") as cf:
                return json.load(cf)
        except Exception:
            pass
    return {"model": os.environ.get("SENSOR_MODEL", ""), "sensor_id": ""}

def get_rtl_cmd():
    cfg = load_station_cfg()
    if cfg.get("rtl_cmd"):
        return cfg["rtl_cmd"]
    dev = os.environ.get("RTL_DEVICE", "0").strip() or "0"
    freq = os.environ.get("FREQUENCY", "868.3M").strip() or "868.3M"
    sr = os.environ.get("SAMPLE_RATE", "").strip()
    sr_arg = f"-s {sr} " if sr else ""
    owrx = os.environ.get("OWRX_CONTAINER", "").strip()
    if owrx:
        return f"docker exec {owrx} rtl_433 -d {dev} -f {freq} {sr_arg}-Y classic -F json -T 35"
    return f"rtl_433 -d {dev} -f {freq} {sr_arg}-F json -T 35"

def process_rtl_packet(line):
    r = json.loads(line)
    m_name = str(r.get("model", "Unbekannt"))
    s_id = str(r.get("id", ""))
    ch = str(r.get("channel", "-"))
    ts_now = time.strftime("%Y-%m-%d %H:%M:%S")
    RAW_LOG.insert(0, {"ts": ts_now, "raw": line.strip()})
    del RAW_LOG[30:]
    weather_keys = ("temperature_C", "temperature_F", "humidity", "wind_avg_m_s", "wind_avg_km_h", "wind_max_m_s", "wind_gust_m_s", "rain_mm", "rain_in", "uv", "uvi", "light_lux", "pressure_hPa", "pressure_kPa")
    if not any(k in r for k in weather_keys):
        return None
    st_key = f"{m_name}|{s_id}"
    DETECTED_STATIONS[st_key] = {"model": m_name, "id": s_id, "channel": ch, "last_seen": ts_now}
    cfg = load_station_cfg()
    if cfg.get("model") and cfg["model"] not in m_name:
        return None
    if cfg.get("sensor_id") and cfg["sensor_id"] != s_id:
        return None
    return r

def save_station_cfg(model, sensor_id):
    cfg = load_station_cfg()
    cfg["model"] = model
    cfg["sensor_id"] = sensor_id
    with open(CFG_FILE, "w", encoding="utf-8") as cf:
        json.dump(cfg, cf)

import http.server, socketserver, subprocess, json, datetime, sqlite3, threading, time, urllib.parse, urllib.request, csv, io, math, os, shutil

PORT, DB_PATH = 8074, "/data/wetter.db"

def init_db():
    os.makedirs("/data/backups", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS measurements (ts INTEGER PRIMARY KEY, temp REAL, hum REAL, wind REAL, gust REAL, wdir INTEGER, rain REAL, batt INTEGER, press REAL)")
    conn.commit()
    conn.close()

def calc_dew_and_feels(t, h, w):
    if t is None or h is None or h <= 0:
        return None, t
    gamma = (17.62 * t) / (243.12 + t) + math.log(h / 100.0)
    dew = round((243.12 * gamma) / (17.62 - gamma), 1)
    kmh = (w or 0) * 3.6
    if t <= 10.0 and kmh > 4.8:
        feels = round(13.12 + 0.6215 * t - 11.37 * (kmh ** 0.16) + 0.3965 * t * (kmh ** 0.16), 1)
    else:
        feels = round(t, 1)
    return dew, feels

def build_forecast(latest, rows_3h):
    if not latest or latest[1] is None:
        return "⏳ Sammle Trenddaten..."
    t = latest[1]
    h = latest[2] if latest[2] is not None else 0
    w = latest[3] if latest[3] is not None else 0
    g = latest[4] if latest[4] is not None else 0
    wdir = latest[5] if latest[5] is not None else -1
    rain_now = latest[6] if latest[6] is not None else 0

    dew, _ = calc_dew_and_feels(t, h, w)
    spread = (t - dew) if dew is not None else 5.0

    first_3h = next(iter(rows_3h), None)
    dt_temp = (t - first_3h[1]) if (first_3h and first_3h[1] is not None) else 0.0
    dt_hum = (h - first_3h[3]) if (first_3h and len(first_3h) > 3 and first_3h[3] is not None) else 0.0
    rain_3h = (rain_now - first_3h[2]) if (first_3h and first_3h[2] is not None) else 0.0
    old_wdir = first_3h[4] if (first_3h and len(first_3h) > 4 and first_3h[4] is not None) else -1

    # Winddrehung (Veering = Sued -> West -> Nordwest = Frontdurchgang)
    wind_shift = ((wdir - old_wdir + 540) % 360) - 180 if (wdir >= 0 and old_wdir >= 0) else 0

    # Risiken berechnen
    rain_risk = 10
    if rain_3h > 0.2: rain_risk = 90
    else:
        if h >= 85: rain_risk += 30
        elif h >= 75: rain_risk += 15
        if dt_hum >= 10: rain_risk += 25
        if 200 <= wdir <= 315: rain_risk += 15
        if wind_shift >= 35 and dt_temp < -0.5: rain_risk += 15
    rain_risk = min(95, max(5, rain_risk))

    warnings = []
    if t <= 0.0:
        warnings.append("❄️ Luftfrost")
    elif t <= 3.0 and h < 85 and w < 2.5:
        warnings.append("🧊 Bodenfrost-Risiko")
    if spread <= 1.0 and h >= 93 and w < 2.5:
        warnings.append("🌫️ Nebelneigung")
    if g >= 10.0:
        warnings.append(f"💨 Böen {g:.1f} m/s")

    # Haupt-Wetterlage bestimmen
    if rain_3h > 0.2:
        icon, txt = "🌧️", "Regnerisch & feucht"
    elif rain_risk >= 70 or (wind_shift >= 40 and dt_temp <= -1.0):
        icon, txt = "🌦️", "Wetterumschwung • Schauer wahrscheinlich"
    elif spread <= 0.8 and h >= 95 and w < 2.0:
        icon, txt = "🌫️", "Dichter Nebel / Nieselneigung"
    elif g >= 9.0 or (210 <= wdir <= 315 and dt_temp < -1.0):
        icon, txt = "🌬️", "Windig & wechselhaft"
    elif dt_temp >= 1.2 and h < 82:
        icon, txt = "🌤️", "Wetterbesserung & milder"
    elif 50 <= wdir <= 150 and h < 75 and dt_hum <= 0:
        icon, txt = "☀️", "Beständiges, trockenes Hochdruckwetter"
    elif h < 75:
        icon, txt = "☀️", "Trocken & überwiegend freundlich"
    else:
        icon, txt = "⛅", "Wechselnd bewölkt & ruhig"

    warn_str = f" • {' • '.join(warnings)}" if warnings else ""
    return f"{icon} {txt} | Regenrisiko: {rain_risk}% | 3h-Trend: {dt_temp:+.1f}°C / {dt_hum:+.0f}% rF{warn_str}"

def is_owrx_idle():
    if "openwebrx" not in get_rtl_cmd():
        return True
    try:
        ip = subprocess.check_output("ip route | awk '/default/ {print $3}'", shell=True, text=True).strip()
        with urllib.request.urlopen(f"http://{ip}:8073/status.json", timeout=3) as resp:
            return all(s.get("clients", 0) == 0 for s in json.loads(resp.read().decode()).get("sdrs", list()))
    except Exception:
        return True

def run_single_measure():
    if not is_owrx_idle(): return False
    try:
        out = subprocess.check_output(get_rtl_cmd(), shell=True, text=True, stderr=subprocess.DEVNULL).strip()
        if out:
            last = get_last_db_row()
            conn = sqlite3.connect(DB_PATH)
            for line in out.splitlines():
                try:
                    r = process_rtl_packet(line)
                    if not r: continue
                    last.update(r)
                    conn.execute("INSERT OR REPLACE INTO measurements VALUES (?,?,?,?,?,?,?,?,?,?)", (int(time.time()), last.get("temperature_C"), last.get("humidity"), last.get("wind_avg_m_s"), last.get("wind_max_m_s"), last.get("wind_dir_deg"), last.get("rain_mm"), last.get("battery_ok"), None, last.get("uvi"))); check_weather_alerts(last)
                except Exception: pass
            conn.commit(); conn.close()
            return True
    except Exception: pass
    return False

def get_last_db_row():
    try:
        conn = sqlite3.connect(DB_PATH)
        r = conn.execute("SELECT temp, hum, wind, gust, wdir, rain, batt FROM measurements WHERE temp IS NOT NULL ORDER BY ts DESC LIMIT 1").fetchone()
        conn.close()
        if r: return {"temperature_C": r[0], "humidity": r[1], "wind_avg_m_s": r[2], "wind_max_m_s": r[3], "wind_dir_deg": r[4], "rain_mm": r[5], "battery_ok": r[6]}
    except Exception: pass
    return dict()

def collector_loop():
    last, last_bak = get_last_db_row(), ""
    while True:
        today = datetime.date.today().isoformat()
        if today != last_bak and os.path.exists(DB_PATH):
            try:
                shutil.copy2(DB_PATH, f"/data/backups/wetter_{today}.db")
                baks = sorted(os.listdir("/data/backups"))
                for old in baks[:-14]:
                    os.remove(f"/data/backups/{old}")
                last_bak = today
            except Exception:
                pass
        if is_owrx_idle():
            try:
                out = subprocess.check_output(get_rtl_cmd(), shell=True, text=True, stderr=subprocess.DEVNULL).strip()
                if out:
                    conn = sqlite3.connect(DB_PATH)
                    for line in out.splitlines():
                        try:
                            r = process_rtl_packet(line)
                            if not r:
                                continue
                            last.update(r)
                            conn.execute("INSERT OR REPLACE INTO measurements VALUES (?,?,?,?,?,?,?,?,?,?)", (int(time.time()), last.get("temperature_C"), last.get("humidity"), last.get("wind_avg_m_s"), last.get("wind_max_m_s"), last.get("wind_dir_deg"), last.get("rain_mm"), last.get("battery_ok"), None, last.get("uvi"))); check_weather_alerts(last)
                        except Exception:
                            pass
                    conn.commit()
                    conn.close()
            except Exception:
                pass
        time.sleep(240)

def query_history(rk, det=False):
    spans = {"24h": (86400, 300 if det else 900, "%H:%M"), "7d": (604800, 900 if det else 3600, "%d.%m. %H:%M"), "14d": (1209600, 1800 if det else 7200, "%d.%m. %H:%M"), "30d": (2592000, 10800 if det else 86400, "%d.%m. %H:%M" if det else "%d.%m.%Y"), "1y": (31536000, 86400, "%d.%m.%Y"), "all": (315360000, 86400, "%d.%m.%Y")}
    sp, bk, fmt = spans.get(rk, spans.get("24h"))
    now = int(time.time())
    st = now - sp
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(f"SELECT (ts/{bk})*{bk} b, ROUND(AVG(temp),1), ROUND(AVG(hum),0), ROUND(AVG(wind),1), ROUND(MAX(gust),1), MAX(rain), MIN(rain), ROUND(MAX(uvi), 1) FROM measurements WHERE ts>=? GROUP BY b ORDER BY b ASC", (st,)).fetchall()
    prev_r_row = conn.execute("SELECT rain FROM measurements WHERE ts<? AND rain IS NOT NULL ORDER BY ts DESC LIMIT 1", (st,)).fetchone()
    prev_rain = prev_r_row[0] if prev_r_row else (rows[0][6] if rows and rows[0][6] is not None else None)
    rain_vals = []
    for r in rows:
        mx, mn = r[5], r[6]
        if mx is None:
            rain_vals.append(0)
        else:
            base = prev_rain if prev_rain is not None else mn
            diff = round(mx - base, 1) if base is not None else 0
            rain_vals.append(diff if diff >= 0 else round(mx, 1))
            prev_rain = mx
    s = conn.execute("SELECT ROUND(MIN(temp),1),ROUND(MAX(temp),1),ROUND(MIN(hum),0),ROUND(MAX(hum),0),ROUND(MAX(gust),1),ROUND(MAX(rain)-MIN(rain),1) FROM measurements WHERE ts>=?", (st,)).fetchone()
    l = conn.execute("SELECT ts,temp,hum,wind,gust,wdir,rain,batt,uvi FROM measurements ORDER BY ts DESC LIMIT 1").fetchone()
    r3 = conn.execute("SELECT ts,temp,rain,hum,wdir FROM measurements WHERE ts>=? ORDER BY ts ASC LIMIT 1", (now - 10800,)).fetchall()
    conn.close()
    dew, feels = calc_dew_and_feels(l[1], l[2], l[3]) if l else (None, None)
    return {
        "latest": {"ts": datetime.datetime.fromtimestamp(l[0]).strftime("%d.%m.%Y %H:%M:%S") if l else "--", "temp": l[1] if l and l[1] is not None else "--", "hum": int(l[2]) if l and l[2] is not None else "--", "wind": l[3] if l and l[3] is not None else "--", "gust": l[4] if l and l[4] is not None else "--", "wdir": l[5] if l and l[5] is not None else "--", "rain": round(l[6], 1) if l and l[6] is not None else "--", "batt": "OK" if l and l[7] == 1 else "--", "dew": dew if dew is not None else "--", "feels": feels if feels is not None else "--", "uvi": round(l[8], 1) if l and len(l) > 8 and l[8] is not None else 0},
        "forecast": build_forecast(l, r3),
        "stats": {"tMin": s[0] if s and s[0] is not None else "--", "tMax": s[1] if s and s[1] is not None else "--", "hMin": int(s[2]) if s and s[2] is not None else "--", "hMax": int(s[3]) if s and s[3] is not None else "--", "gMax": s[4] if s and s[4] is not None else "--", "rSum": round(s[5], 1) if s and s[5] is not None and s[5] >= 0 else 0},
        "labels": list(datetime.datetime.fromtimestamp(r[0]).strftime(fmt) for r in rows),
        "temp": list(r[1] for r in rows),
        "dew": list(calc_dew_and_feels(r[1], r[2], 0)[0] for r in rows),
        "hum": list(r[2] for r in rows),
        "wind": list(r[3] for r in rows),
        "gust": list(r[4] for r in rows),
        "rain": rain_vals,
        "uvi": list(round(r[7], 1) if len(r) > 7 and r[7] is not None else 0 for r in rows)
    }

class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path == "/api/restart_sdr":
            import socket, http.client, time, subprocess
            class DockerSock(http.client.HTTPConnection):
                def __init__(self): super().__init__("localhost")
                def connect(self):
                    self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    self.sock.settimeout(15)
                    self.sock.connect("/var/run/docker.sock")
            restarted = []
            errors = []
            try:
                conn = DockerSock()
                conn.request("GET", "/containers/json")
                resp = conn.getresponse()
                containers = json.loads(resp.read().decode("utf-8")) if resp.status == 200 else []
                conn.close()
                for c in containers:
                    names = [n.lstrip("/") for n in c.get("Names", [])]
                    cname = names[0] if names else c.get("Id", "")[:12]
                    if any(k in cname.lower() for k in ("openwebrx", "rtl_433", "rtl433", "sdr")):
                        if "wetter-dashboard" in cname.lower():
                            continue
                        try:
                            if "openwebrx" in cname.lower():
                                c1 = DockerSock()
                                payload = json.dumps({"Cmd": ["pkill", "-9", "-f", "sdrplay_apiService"], "AttachStdout": False, "AttachStderr": False})
                                c1.request("POST", f"/containers/{cname}/exec", body=payload, headers={"Content-Type": "application/json"})
                                r1 = c1.getresponse()
                                eid = json.loads(r1.read().decode("utf-8")).get("Id") if r1.status in (200, 201) else None
                                c1.close()
                                if eid:
                                    c2 = DockerSock()
                                    c2.request("POST", f"/exec/{eid}/start", body='{"Detach":true}', headers={"Content-Type": "application/json"})
                                    c2.getresponse().read()
                                    c2.close()
                                    time.sleep(2)
                            c3 = DockerSock()
                            c3.request("POST", f"/containers/{cname}/restart?t=2")
                            r3 = c3.getresponse()
                            r3.read()
                            c3.close()
                            restarted.append(cname)
                        except Exception as ex:
                            errors.append(f"{cname}: {ex}")
            except Exception as ex:
                errors.append(str(ex))
            try:
                subprocess.run(["pkill", "-HUP", "rtl_433"], check=False)
            except Exception:
                pass
            res = {"ok": True, "restarted": restarted, "errors": errors}
            data = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if self.path == "/api/bg_upload":
            import base64
            try:
                ln = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(ln).decode("utf-8"))
                os.makedirs("/data/backgrounds", exist_ok=True)
                raw_name = os.path.basename(body.get("name", "bg.jpg"))
                safe_name = f"{int(time.time())}_" + ("".join(c if c.isalnum() or c in ".-_" else "_" for c in raw_name) or "bg.jpg")
                b64 = body.get("data", "").split(",", 1)[-1]
                with open(f"/data/backgrounds/{safe_name}", "wb") as bf:
                    bf.write(base64.b64decode(b64))
                res = {"ok": True, "url": f"/backgrounds/{safe_name}", "name": raw_name}
            except Exception as ex:
                res = {"ok": False, "error": str(ex)}
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps(res).encode("utf-8"))
            return
        if self.path == "/api/bg_delete":
            try:
                ln = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(ln).decode("utf-8"))
                fn = os.path.basename(body.get("url", ""))
                fp = f"/data/backgrounds/{fn}"
                if fn and os.path.exists(fp): os.remove(fp)
                res = {"ok": True}
            except Exception as ex:
                res = {"ok": False, "error": str(ex)}
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps(res).encode("utf-8"))
            return
        if self.path == "/api/profile":
            try:
                ln = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(ln).decode("utf-8"))
                p = save_ui_profile(body)
                res = {"ok": True, "profile": p}
            except Exception as ex:
                res = {"ok": False, "error": str(ex)}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(res).encode("utf-8"))
            return
        if self.path == "/api/restore":
            import io, zipfile
            try:
                ln = int(self.headers.get("Content-Length", 0))
                raw_zip = self.rfile.read(ln)
                ui_settings = {}
                with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
                    names = zf.namelist()
                    if "wetter.db" in names:
                        tmp_db = "/data/wetter_restore.db"
                        with open(tmp_db, "wb") as tf:
                            tf.write(zf.read("wetter.db"))
                        chk = sqlite3.connect(tmp_db)
                        chk.execute("SELECT COUNT(*) FROM measurements").fetchone()
                        chk.close()
                        os.replace(tmp_db, DB_PATH)
                    if "station_config.json" in names:
                        with open(CFG_FILE, "wb") as cf:
                            cf.write(zf.read("station_config.json"))
                    if "alarm_config.json" in names:
                        with open(ALARM_FILE, "wb") as af:
                            af.write(zf.read("alarm_config.json"))
                    if "ui_profile.json" in names:
                        with open(PROFILE_FILE, "wb") as pf:
                            pf.write(zf.read("ui_profile.json"))
                    if "browser_settings.json" in names:
                        ui_settings = json.loads(zf.read("browser_settings.json").decode("utf-8"))
                res = {"ok": True, "ui": ui_settings}
            except Exception as ex:
                res = {"ok": False, "error": str(ex)}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(res).encode("utf-8"))
            return
        if self.path == "/api/alarms":
            ln = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(ln).decode("utf-8"))
            cfg = save_alarm_cfg(body)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True, "cfg": cfg}).encode("utf-8"))
            return

    def do_GET(self):
        if self.path == "/api/records":
            try:
                conn = sqlite3.connect(DB_PATH)
                def get_ext(col, order):
                    row = conn.execute(f"SELECT {col}, ts FROM measurements WHERE {col} IS NOT NULL ORDER BY {col} {order} LIMIT 1").fetchone()
                    if not row: return None
                    return {"val": round(float(row[0]), 1), "ts": time.strftime("%d.%m.%Y %H:%M", time.localtime(row[1]))}
                cnt = conn.execute("SELECT COUNT(*), MIN(ts) FROM measurements").fetchone()
                since = time.strftime("%d.%m.%Y", time.localtime(cnt[1])) if (cnt and cnt[1]) else "-"
                res = {
                    "count": cnt[0] if cnt else 0,
                    "since": since,
                    "t_min": get_ext("temp", "ASC"),
                    "t_max": get_ext("temp", "DESC"),
                    "g_max": get_ext("gust", "DESC"),
                    "h_max": get_ext("hum", "DESC"),
                    "uv_max": get_ext("uvi", "DESC")
                }
                conn.close()
            except Exception as ex:
                res = {"count": 0, "since": str(ex), "t_min": None, "t_max": None, "g_max": None, "h_max": None, "uv_max": None}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(res).encode("utf-8"))
            return
        if self.path.startswith("/api/windrose"):
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            rng = qs.get("range", ["24h"])[0]
            sec = {"24h":86400,"7d":604800,"14d":1209600,"30d":2592000,"1y":31536000,"all":315360000}.get(rng, 86400)
            conn = sqlite3.connect(DB_PATH)
            rows = conn.execute("SELECT wdir FROM measurements WHERE ts>=? AND wdir IS NOT NULL", (int(time.time())-sec,)).fetchall()
            conn.close()
            bins = [0]*16
            for (d,) in rows:
                bins[int(round(d/22.5)) % 16] += 1
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"bins": bins, "total": len(rows)}).encode("utf-8"))
            return
        if self.path.startswith("/api/backup"):
            import io, zipfile, base64
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            ui_b64 = qs.get("ui", [""])[0]
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                if os.path.exists(DB_PATH):
                    tmp_db = "/data/wetter_backup.db"
                    src = sqlite3.connect(DB_PATH)
                    dst = sqlite3.connect(tmp_db)
                    src.backup(dst)
                    dst.close(); src.close()
                    zf.write(tmp_db, "wetter.db")
                    os.remove(tmp_db)
                if os.path.exists(CFG_FILE):
                    zf.write(CFG_FILE, "station_config.json")
                if os.path.exists(ALARM_FILE):
                    zf.write(ALARM_FILE, "alarm_config.json")
                if os.path.exists(PROFILE_FILE):
                    zf.write(PROFILE_FILE, "ui_profile.json")
                if ui_b64:
                    try:
                        zf.writestr("browser_settings.json", base64.b64decode(ui_b64).decode("utf-8"))
                    except Exception:
                        pass
            data_bytes = buf.getvalue()
            raw_pfx = load_ui_profile().get("file_prefix", "wetter_bargischow")
            pfx = "".join(c if c.isalnum() or c in "-_" else "_" for c in raw_pfx).strip("_") or "wetter_backup"
            fname = f"{pfx}_{time.strftime('%Y-%m-%d_%H-%M')}.zip"
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Content-Length", str(len(data_bytes)))
            self.end_headers()
            self.wfile.write(data_bytes)
            return
        if self.path == "/api/alarms":
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps(load_alarm_cfg()).encode("utf-8"))
            return
        if self.path == "/api/test_alarm":
            ok, info = send_webhook_msg("Test-Alarm Wetterstation", "Deine Push-Benachrichtigungen für die Wetterstation sind aktiv!")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"ok": ok, "info": info}).encode("utf-8"))
            return

        if self.path == "/api/clear_raw":
            RAW_LOG.clear()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok": true}')
            return
        if self.path == "/api/raw":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"raw": RAW_LOG}).encode("utf-8"))
            return
        if self.path == "/api/stations":
            try:
                now_ts = datetime.now()
                act = load_station_cfg() or {}
                act_m = act.get("model", "")
                act_id = str(act.get("sensor_id", ""))
                stale = []
                for k, v in list(DETECTED_STATIONS.items()):
                    if v.get("model") == act_m and str(v.get("id", "")) == act_id:
                        continue
                    ls = v.get("last_seen", "")
                    if ls:
                        try:
                            if (now_ts - datetime.strptime(ls, "%Y-%m-%d %H:%M:%S")).total_seconds() > 3600:
                                stale.append(k)
                        except Exception:
                            pass
                for k in stale:
                    DETECTED_STATIONS.pop(k, None)
            except Exception:
                pass
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"stations": list(DETECTED_STATIONS.values()), "active": load_station_cfg()}).encode("utf-8"))
            return
        if self.path.startswith("/api/select_station"):
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            m = qs.get("model", [""])[0]
            sid = qs.get("id", [""])[0]
            save_station_cfg(m, sid)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True, "active": load_station_cfg()}).encode("utf-8"))
            return
        p = urllib.parse.urlparse(self.path)
        if p.path == "/api/bg_list":
            os.makedirs("/data/backgrounds", exist_ok=True)
            files = sorted(os.listdir("/data/backgrounds"))
            items = [{"url": f"/backgrounds/{fn}", "name": fn.split("_", 1)[-1] if "_" in fn else fn} for fn in files]
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"items": items}).encode("utf-8"))
            return
        if p.path.startswith("/backgrounds/"):
            fn = os.path.basename(p.path)
            fp = f"/data/backgrounds/{fn}"
            if os.path.isfile(fp):
                ct = "image/png" if fn.lower().endswith(".png") else ("image/webp" if fn.lower().endswith(".webp") else "image/jpeg")
                self.send_response(200); self.send_header("Content-Type", ct); self.end_headers()
                self.wfile.write(open(fp, "rb").read())
                return
        if p.path == "/chart.js":
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()
            self.wfile.write(open("/data/chart.js", "rb").read())
        elif p.path == "/refresh":
            ok = run_single_measure()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"ok": ok}).encode())
        elif p.path == "/api":
            qs = urllib.parse.parse_qs(p.query)
            rk = next(iter(qs.get("range", ("24h",))), "24h")
            det = next(iter(qs.get("detail", ("0",))), "0") == "1"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(query_history(rk, det)).encode("utf-8"))
        elif p.path == "/csv":
            import io, csv
            conn = sqlite3.connect(DB_PATH)
            rows = conn.execute("SELECT ts,temp,hum,wind,gust,wdir,rain,batt,uvi FROM measurements ORDER BY ts ASC").fetchall()
            conn.close()
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";")
            w.writerow(("Datum_Uhrzeit", "Temperatur_C", "Taupunkt_C", "Gefuehlt_C", "Luftfeuchte_Prozent", "Wind_ms", "Boeen_ms", "Windrichtung_Grad", "Regen_Gesamt_mm", "Batterie", "UV_Index"))
            for r in rows:
                dew, feels = calc_dew_and_feels(r[1], r[2], r[3])
                w.writerow((time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r[0])), r[1], dew, feels, r[2], r[3], r[4], r[5], r[6], r[7], r[8]))
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            pfx_csv = "".join(c if c.isalnum() or c in "-_" else "_" for c in load_ui_profile().get("file_prefix", "wetter_bargischow")).strip("_") or "wetter_export"
            self.send_header("Content-Disposition", f"attachment; filename={pfx_csv}_{time.strftime('%Y-%m-%d_%H-%M')}.csv")
            self.end_headers()
            self.wfile.write(buf.getvalue().encode("utf-8-sig"))
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(open("/data/index.html", "rb").read())

init_db()
threading.Thread(target=collector_loop, daemon=True).start()
with socketserver.TCPServer(("", PORT), Handler) as httpd:
    httpd.serve_forever()
