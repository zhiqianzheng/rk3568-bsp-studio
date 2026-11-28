"""Current conditions and a local-time five-day forecast from Open-Meteo."""

from datetime import datetime
import json
from pathlib import Path
from threading import Thread
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PyQt5.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

SETTINGS = Path("/var/lib/rk3568-weather/settings.json")
WEATHER_CODES = {
    0: "晴", 1: "大致晴朗", 2: "多云", 3: "阴", 45: "雾", 48: "冻雾",
    51: "小毛毛雨", 53: "毛毛雨", 55: "强毛毛雨", 56: "冻毛毛雨", 57: "冻毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "强冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒", 80: "小阵雨", 81: "阵雨",
    82: "强阵雨", 85: "阵雪", 86: "强阵雪", 95: "雷阵雨", 96: "雷雨伴冰雹", 99: "强雷雨伴冰雹",
}


def fetch_json(url, **query):
    request = Request(url + "?" + urlencode(query),
                      headers={"User-Agent": "RK3568-Qt-Weather/1.0 (personal embedded project)"})
    with urlopen(request, timeout=6) as response:
        return json.loads(response.read(256_000))


def city_results(name):
    data = fetch_json("https://geocoding-api.open-meteo.com/v1/search",
                      name=name, language="zh", count=5)
    return [{
        "name": " · ".join(dict.fromkeys(filter(None, (row["name"], row.get("admin1"), row.get("country"))))),
        "latitude": row["latitude"], "longitude": row["longitude"],
        "timezone": row.get("timezone", ""), "source": "城市搜索",
    } for row in data.get("results", [])]


def open_meteo_forecast(place):
    data = fetch_json(
        "https://api.open-meteo.com/v1/forecast",
        latitude=round(place["latitude"], 2), longitude=round(place["longitude"], 2),
        timezone="auto", forecast_days=5,
        current="temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    )
    current = data["current"]
    days = data["daily"]
    values = [{
        "date": day, "condition": WEATHER_CODES.get(code, "—"), "high": high, "low": low, "rain": rain,
    } for day, code, high, low, rain in zip(days["time"], days["weather_code"], days["temperature_2m_max"],
                                           days["temperature_2m_min"], days["precipitation_probability_max"])]
    return {"condition": WEATHER_CODES.get(current["weather_code"], "—"),
            "temperature": current["temperature_2m"], "feels": current["apparent_temperature"],
            "humidity": current["relative_humidity_2m"], "wind": current["wind_speed_10m"],
            "updated": current["time"].replace("T", " "), "timezone": data["timezone"],
            "provider": "Open-Meteo", "days": values}


def met_condition(symbol):
    if "thunder" in symbol:
        return "雷阵雨"
    if "sleet" in symbol:
        return "雨夹雪"
    if "snow" in symbol:
        return "降雪"
    if "rain" in symbol:
        return "降雨"
    return {"clearsky": "晴", "fair": "大致晴朗", "partlycloudy": "多云",
            "cloudy": "阴", "fog": "雾"}.get(symbol.split("_")[0], "—")


def met_forecast(place):
    data = fetch_json("https://api.met.no/weatherapi/locationforecast/2.0/compact",
                      lat=round(place["latitude"], 2), lon=round(place["longitude"], 2))
    zone = ZoneInfo(place.get("timezone") or "UTC")
    series = data["properties"]["timeseries"]
    grouped = {}
    for point in series:
        moment = datetime.fromisoformat(point["time"].replace("Z", "+00:00")).astimezone(zone)
        readings = point["data"]
        details = readings["instant"]["details"]
        interval = readings.get("next_1_hours") or readings.get("next_6_hours") or {}
        condition = met_condition(interval.get("summary", {}).get("symbol_code", ""))
        rain = interval.get("details", {}).get("probability_of_precipitation")
        entry = (moment, details["air_temperature"], condition, rain, details)
        grouped.setdefault(moment.date(), []).append(entry)
    values = []
    for date, rows in list(grouped.items())[:5]:
        temps = [row[1] for row in rows]
        chances = [row[3] for row in rows if row[3] is not None]
        representative = min(rows, key=lambda row: abs(row[0].hour - 13))
        values.append({"date": date.isoformat(), "high": max(temps), "low": min(temps),
                       "condition": representative[2], "rain": max(chances, default=None)})
    moment, temp, condition, _, details = next(iter(grouped.values()))[0]
    return {"condition": condition, "temperature": temp, "feels": None,
            "humidity": round(details["relative_humidity"]),
            "wind": round(details["wind_speed"] * 3.6),
            "updated": moment.strftime("%Y-%m-%d %H:%M %Z"), "timezone": place.get("timezone", ""),
            "provider": "MET Norway", "days": values}


def forecast(place):
    try:
        return open_meteo_forecast(place)
    except OSError as error:
        print(f"Open-Meteo fallback: {error}", flush=True)
        return met_forecast(place)


class Weather(QObject):
    changed = pyqtSignal()
    clockChanged = pyqtSignal()
    result = pyqtSignal(int, str, object)

    def __init__(self, gnss):
        super().__init__()
        self.gnss = gnss
        self.place = {}
        self.matches = []
        self.report = {}
        self.status = "用北斗定位，或搜索城市"
        self.busy = False
        self.locating = False
        self.generation = 0
        self.fetched = 0
        self.clock_zone = ""
        self.time_display = ""
        try:
            prefs = json.loads(SETTINGS.read_text())
            self.place = prefs.get("place", {})
            self.clock_zone = prefs.get("clock_zone", "")
        except (OSError, ValueError):
            pass
        self.result.connect(self.receive)
        self.gnss.changed.connect(self.gnss_changed)
        self.locate_timeout = QTimer(self, singleShot=True, interval=45000)
        self.locate_timeout.timeout.connect(self.no_fix)
        self.clock_timer = QTimer(self, interval=1000)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start()
        self.update_clock()

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return {"place": self.place, "matches": self.matches, "report": self.report,
                "status": self.status, "busy": self.busy, "locating": self.locating}

    @pyqtProperty(str, notify=clockChanged)
    def clock(self):
        return self.time_display

    def update_clock(self):
        try:
            zone = ZoneInfo(self.clock_zone) if self.clock_zone else None
        except (ValueError, ZoneInfoNotFoundError):
            zone = None
        now = datetime.now(zone).astimezone() if zone is None else datetime.now(zone)
        label = now.strftime("%H:%M  %Z")
        if label != self.time_display:
            self.time_display = label
            self.clockChanged.emit()

    def save(self):
        try:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            pending = SETTINGS.with_suffix(".tmp")
        except OSError:
            return
        try:
            with pending.open("w", encoding="utf-8") as stream:
                json.dump({"place": self.place, "clock_zone": self.clock_zone}, stream, ensure_ascii=False)
            pending.replace(SETTINGS)
        except OSError:
            pass

    @pyqtSlot(bool)
    def set_active(self, active):
        if active and self.place and (not self.report or time.monotonic() - self.fetched > 900):
            self.refresh()
        elif not active:
            self.cancel_location()

    def cancel_location(self):
        if self.locating:
            self.locating = False
            self.locate_timeout.stop()
            self.gnss.set_active(False)
            self.changed.emit()

    @pyqtSlot()
    def locate(self):
        if self.locating:
            self.no_fix()
            return
        self.generation += 1
        self.busy = False
        self.matches = []
        self.locating = True
        self.status = "北斗搜星中，最多等待 45 秒"
        self.locate_timeout.start()
        self.changed.emit()
        self.gnss.set_active(True)

    def gnss_changed(self):
        if not self.locating:
            return
        state = self.gnss.state
        if state.get("fix") and "latitude" in state and "longitude" in state:
            self.cancel_location()
            self.choose({"name": "当前位置", "source": "北斗定位",
                         "latitude": round(state["latitude"], 2), "longitude": round(state["longitude"], 2)})

    def no_fix(self):
        self.cancel_location()
        self.status = "暂未取得北斗定位，可以搜索城市"
        self.changed.emit()

    @pyqtSlot(str)
    def search(self, text):
        name = text.strip()
        if len(name) < 2:
            self.status = "输入至少两个字符，例如 Shenzhen"
            self.changed.emit()
            return
        self.cancel_location()
        self.matches = []
        self.request("search", city_results, name, "正在搜索城市…")

    @pyqtSlot(int)
    def select(self, index):
        if 0 <= index < len(self.matches):
            self.choose(self.matches[index])

    def choose(self, place):
        self.cancel_location()
        self.matches = []
        self.report = {}
        self.place = place
        self.fetched = 0
        self.save()
        self.refresh()

    @pyqtSlot()
    def refresh(self):
        if self.place:
            self.request("forecast", forecast, dict(self.place), "正在更新天气…")

    @pyqtSlot()
    def set_clock_zone(self):
        zone = self.report.get("timezone")
        if zone:
            self.clock_zone = zone
            self.save()
            self.update_clock()

    def request(self, kind, method, arg, status):
        self.generation += 1
        generation = self.generation
        self.busy = True
        self.status = status
        self.changed.emit()

        def work():
            try:
                value = method(arg)
            except (OSError, ValueError, KeyError, TypeError) as error:
                print(f"Weather {kind}: {error}", flush=True)
                value = None
            self.result.emit(generation, kind, value)

        Thread(target=work, daemon=True).start()

    def receive(self, generation, kind, value):
        if generation != self.generation:
            return
        self.busy = False
        if value is None:
            self.status = "更新失败，请检查互联网连接后重试"
        elif kind == "search":
            self.matches = value
            self.status = "选择要查看的城市" if value else "没有找到城市，试试拼音或英文名"
        else:
            self.report = value
            self.fetched = time.monotonic()
            self.status = ""
        self.changed.emit()
