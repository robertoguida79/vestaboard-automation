import datetime
import requests

# Coordinates for Los Angeles, Rome, and Seoul
CITIES = [
    {"label": "LA", "lat": 34.0522, "lon": -118.2437, "color": 67},     # Blue
    {"label": "ROME", "lat": 41.9028, "lon": 12.4964, "color": 66},     # Green
    {"label": "SEOUL", "lat": 37.5665, "lon": 126.9780, "color": 64},   # Orange
]

# WMO Weather interpretation codes mapped to short Vestaboard labels
WMO_LABELS = {
    0: "CLEAR",
    1: "MOSTLY CLR",
    2: "PT CLOUDY",
    3: "OVERCAST",
    45: "FOGGY",
    48: "FOGGY",
    51: "DRIZZLE",
    53: "DRIZZLE",
    55: "DRIZZLE",
    61: "LIGHT RAIN",
    63: "RAIN",
    65: "HEAVY RAIN",
    71: "LIGHT SNOW",
    73: "SNOW",
    75: "HEAVY SNOW",
    80: "SHOWERS",
    81: "SHOWERS",
    82: "HVY SHOWER",
    95: "T-STORM",
    96: "T-STORM",
    99: "T-STORM",
}


def build_weather_board(encode_row_fn, tz) -> tuple[str, list[list[int]]]:
    WHITE = 69
    rows = [
        encode_row_fn("WORLD WEATHER", left_color=WHITE, right_color=WHITE, center=True),
        [0] * 22,
    ]
    sig_parts = []

    for city in CITIES:
        url = (
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={city['lat']}&longitude={city['lon']}"
            f"&current=temperature_2m,weather_code"
            f"&temperature_unit=fahrenheit"
        )
        try:
            resp = requests.get(url, timeout=10).json()
            current = resp["current"]
            temp_f = round(current["temperature_2m"])
            code = int(current["weather_code"])
            cond = WMO_LABELS.get(code, "CLEAR")
        except Exception as e:
            print(f"Weather fetch failed for {city['label']}: {e}")
            temp_f = "--"
            cond = "N/A"

        temp_str = f"{temp_f}F" if temp_f != "--" else "--"
        # Format: [COLOR] CITY(6)  TEMP(5)  CONDITION(10) = 22 chars
        line = f"  {city['label']:<6}{temp_str:>4}  {cond:<9}"
        rows.append(encode_row_fn(line, left_color=city["color"]))
        sig_parts.append(f"{city['label']}:{temp_str}:{cond}")

    rows.append([0] * 22)
    today_str = datetime.datetime.now(tz).strftime("%Y-%m-%d")
    return f"WEATHER|{today_str}|{'|'.join(sig_parts)}", rows
