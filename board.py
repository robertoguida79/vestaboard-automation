import datetime
import json
import os
import random
import textwrap
from zoneinfo import ZoneInfo
import requests
import yfinance as yf
from weather import build_weather_board

VESTABOARD_TOKEN = os.environ["VESTABOARD_TOKEN"]
STATE_FILE = "state.json"
QUOTES_FILE = "quotes.json"
TZ = ZoneInfo("America/Los_Angeles")

CHAR_MAP = {
    " ": 0, **{chr(i): i - 64 for i in range(65, 91)},
    "1": 27, "2": 28, "3": 29, "4": 30, "5": 31,
    "6": 32, "7": 33, "8": 34, "9": 35, "0": 36,
    "!": 37, "@": 38, "#": 39, "$": 40, "(": 41, ")": 42,
    "-": 44, "+": 46, "&": 47, "=": 48, ";": 49, ":": 50,
    "'": 52, '"': 53, "%": 54, ",": 55, ".": 56, "/": 59,
    "?": 60, "°": 62,
}
RED, ORANGE, YELLOW, GREEN, BLUE, VIOLET, WHITE, BLACK = 63, 64, 65, 66, 67, 68, 69, 70


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "last_signature": "",
        "last_quote_slot": "",
        "last_weather_date": "",
        "last_market_date": "",
        "used_quotes": [],
    }


def save_state(state: dict) -> None:
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def encode_row(text: str, left_color: int | None = None, right_color: int | None = None, center: bool = False) -> list[int]:
    clean = text.upper().replace("’", "'").replace("“", '"').replace("”", '"').replace("—", "-")
    clean = clean[:22].center(22) if center else clean[:22].ljust(22)
    row = [CHAR_MAP.get(ch, 0) for ch in clean]
    if left_color is not None:
        row[0] = left_color
    if right_color is not None:
        row[-1] = right_color
    return row


def send_to_vestaboard(grid: list[list[int]], signature: str, state: dict) -> bool:
    if state.get("last_signature") == signature:
        print(f"No state change ({signature}); skipping board update.")
        return False

    resp = requests.post(
        "https://cloud.vestaboard.com/",
        headers={"X-Vestaboard-Token": VESTABOARD_TOKEN},
        json={"characters": grid},
        timeout=15,
    )
    resp.raise_for_status()
    state["last_signature"] = signature
    print(f"Updated Vestaboard: {signature}")
    return True


# ---------------------------------------------------------
# 1. AS ROMA LIVE SCORE (Serie A & UEFA Champions League)
# ---------------------------------------------------------
def check_roma_match() -> tuple[str, list[list[int]]] | None:
    endpoints = [
        ("SERIE A", "https://site.api.espn.com/apis/site/v2/sports/soccer/ita.1/scoreboard"),
        ("CHAMPIONS LEAGUE", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions/scoreboard"),
    ]
    now_utc = datetime.datetime.now(datetime.timezone.utc)

    for comp_name, url in endpoints:
        try:
            data = requests.get(url, timeout=10).json()
        except Exception as e:
            print(f"ESPN fetch failed ({comp_name}): {e}")
            continue

        for event in data.get("events", []):
            comp = event.get("competitions", [{}])[0]
            competitors = comp.get("competitors", [])
            if not any("roma" in c.get("team", {}).get("displayName", "").lower() for c in competitors):
                continue

            status_type = comp.get("status", {}).get("type", {})
            match_state = status_type.get("state")
            detail = status_type.get("shortDetail", "")

            show_post = False
            if match_state == "post":
                start_str = event.get("date", "")
                if start_str:
                    start_dt = datetime.datetime.fromisoformat(start_str.replace("Z", "+00:00"))
                    if (now_utc - start_dt) <= datetime.timedelta(hours=3):
                        show_post = True

            if match_state == "in" or show_post:
                home = next(c for c in competitors if c.get("homeAway") == "home")
                away = next(c for c in competitors if c.get("homeAway") == "away")
                h_name = home["team"].get("shortDisplayName", "HOME")[:15]
                a_name = away["team"].get("shortDisplayName", "AWAY")[:15]
                h_score = home.get("score", "0")
                a_score = away.get("score", "0")

                signature = f"ROMA|{comp_name}|{h_name}:{h_score}-{a_name}:{a_score}|{detail}"
                grid = [
                    encode_row(comp_name, left_color=RED, right_color=YELLOW, center=True),
                    [0] * 22,
                    encode_row(f"  {h_name:<15} {h_score:>2}", left_color=RED if "roma" in h_name.lower() else None),
                    encode_row(f"  {a_name:<15} {a_score:>2}", left_color=RED if "roma" in a_name.lower() else None),
                    [0] * 22,
                    encode_row(detail, left_color=YELLOW, right_color=RED, center=True),
                ]
                return signature, grid
    return None


# ---------------------------------------------------------
# 2. MARKET CLOSE (SPX, TSLA, ICE, NVDA)
# ---------------------------------------------------------
def build_market_close() -> tuple[str, list[list[int]]]:
    tickers = {
        "SPX": "^GSPC",
        "TSLA": "TSLA",
        "ICE": "ICE",
        "NVDA": "NVDA",
    }
    rows = [
        encode_row("MARKET CLOSE", left_color=WHITE, right_color=WHITE, center=True),
    ]
    sig_parts = []

    for label, symbol in tickers.items():
        hist = yf.Ticker(symbol).history(period="5d")
        prev_close, last_close = hist["Close"].iloc[-2], hist["Close"].iloc[-1]
        pct = ((last_close - prev_close) / prev_close) * 100
        color = GREEN if pct >= 0 else RED
        price_str = f"{last_close:,.0f}" if label == "SPX" else f"{last_close:,.2f}"
        line = f"  {label:<4}{price_str:>7}{pct:>+8.2f}%"
        rows.append(encode_row(line, left_color=color))
        sig_parts.append(f"{label}:{price_str}:{pct:+.2f}%")

    rows.append([0] * 22)
    today_str = datetime.datetime.now(TZ).strftime("%Y-%m-%d")
    return f"MARKET|{today_str}|{'|'.join(sig_parts)}", rows


# ---------------------------------------------------------
# 3. MOTIVATIONAL QUOTES
# ---------------------------------------------------------
def get_quote(state: dict) -> tuple[str, str]:
    pool = []
    if os.path.exists(QUOTES_FILE):
        with open(QUOTES_FILE, "r", encoding="utf-8") as f:
            pool = json.load(f)

    valid = [q for q in pool if len(q["text"]) <= 105]
    used = set(state.get("used_quotes", []))
    remaining = [q for q in valid if q["text"] not in used]

    if remaining:
        choice = random.choice(remaining)
        used.add(choice["text"])
        state["used_quotes"] = list(used)[-200:]
        return choice["text"], choice.get("author", "")

    for _ in range(5):
        r = requests.get("https://dummyjson.com/quotes/random", timeout=10).json()
        if len(r.get("quote", "")) <= 105:
            return r["quote"], r.get("author", "")
    return "Focus on the step in front of you, not the whole mountain.", ""


def build_quote_grid(text: str, author: str) -> list[list[int]]:
    lines = textwrap.wrap(text, width=22)

    if len(lines) <= 4:
        while len(lines) < 4:
            lines.append("")
        grid = [[0] * 22]
    else:
        lines = lines[:5]
        grid = []

    for line in lines:
        grid.append(encode_row(line, center=True))

    author_line = f"- {author}"[:20] if author else ""
    grid.append(encode_row(author_line, left_color=BLUE, right_color=BLUE, center=True))
    return grid


def main() -> None:
    now_pt = datetime.datetime.now(TZ)
    today_str = now_pt.strftime("%Y-%m-%d")
    state = load_state()

    # Priority 1: AS Roma live or recently finished match
    roma = check_roma_match()
    if roma:
        sig, grid = roma
        if send_to_vestaboard(grid, sig, state):
            save_state(state)
        return

    # Quiet hours check (10:30 PM - 7:30 AM PT)
    minutes_since_midnight = now_pt.hour * 60 + now_pt.minute
    if minutes_since_midnight >= (22 * 60 + 30) or minutes_since_midnight < (7 * 60 + 30):
        print("Quiet hours active; skipping update.")
        return

    # Priority 2: Morning World Weather (posts once per day between 8:00 AM and 10:30 AM PT)
    if (8 * 60) <= minutes_since_midnight < (10 * 60 + 30) and state.get("last_weather_date") != today_str:
        sig, grid = build_weather_board(encode_row, TZ)
        if send_to_vestaboard(grid, sig, state):
            state["last_weather_date"] = today_str
            save_state(state)
        return

    # Keep weather on screen until 9:00 AM PT so quotes don't overwrite it early
    if (8 * 60) <= minutes_since_midnight < (9 * 60):
        print("Weather window active until 9:00 AM PT; holding display.")
        return

    # Priority 3: Weekday Market Close (posts once per day between 1:05 PM and 3:00 PM PT)
    if (
        now_pt.weekday() < 5
        and (13 * 60 + 5) <= minutes_since_midnight <= (15 * 60)
        and state.get("last_market_date") != today_str
    ):
        sig, grid = build_market_close()
        if send_to_vestaboard(grid, sig, state):
            state["last_market_date"] = today_str
            save_state(state)
        return

    # Hold market close on screen until 1:40 PM PT
    if now_pt.weekday() < 5 and (13 * 60 + 5) <= minutes_since_midnight <= (13 * 60 + 40):
        print("Market close window active until 1:40 PM PT; holding display.")
        return

    # Priority 4: Motivational Quote every 30-minute slot
    slot = f"{today_str}-{now_pt.hour:02d}-{'00' if now_pt.minute < 30 else '30'}"
    if state.get("last_quote_slot") != slot:
        text, author = get_quote(state)
        grid = build_quote_grid(text, author)
        if send_to_vestaboard(grid, f"QUOTE|{slot}|{text[:20]}", state):
            state["last_quote_slot"] = slot
            save_state(state)


if __name__ == "__main__":
    main()
