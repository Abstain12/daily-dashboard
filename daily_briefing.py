#!/usr/bin/env python3
"""
Daily Wire Briefing Dashboard Generator
----------------------------------------
Pulls live stock/crypto prices and weather, then renders a wire-service-style
HTML dashboard you can open in a browser.

SETUP (give this whole repo/file to Claude Code and ask it to):
  1. pip install -r requirements.txt (see bottom of this file for the list)
  2. Set environment variables for any optional API keys (see CONFIG section)
  3. Set up a cron job (Mac/Linux) or Task Scheduler (Windows) to run this
     every morning, e.g.:
        0 7 * * * /usr/bin/python3 /path/to/daily_briefing.py
  4. Open the generated dashboard.html in a browser and bookmark it.
     Re-running the script (or hitting "Refresh" if you wire up a button
     that re-triggers the script server-side) regenerates fresh data.

NEWS / RECAP SECTIONS (stocks news blurbs, sports recaps, Nintendo/MTG news):
  Free price APIs do NOT include "what happened yesterday" narrative text.
  You have two options, both supported below:
    A) Set a NEWSAPI_KEY (https://newsapi.org, free tier available) and the
       script will pull headlines automatically into each section.
    B) Leave NEWSAPI_KEY unset — the script will leave placeholder text and
       you can paste in news blurbs manually (e.g. from a daily chat with
       Claude) before opening the dashboard.
"""

import os
import json
import datetime
from pathlib import Path

import requests
import yfinance as yf

# =========================== CONFIG ===========================

# Optional: set this env var to auto-pull news headlines.
# Get a free key at https://newsapi.org
NEWSAPI_KEY = os.environ.get("NEWSAPI_KEY", "")

# Optional: set this env var to auto-pull weather.
# Get a free key at https://openweathermap.org/api
OPENWEATHER_KEY = os.environ.get("OPENWEATHER_KEY", "")
WEATHER_CITY = "Charlotte,NC,US"
WEATHER_LAT = 35.2271
WEATHER_LON = -80.8431

STOCK_TICKERS = {
    "AMZN": "Amazon",
    "GOOGL": "Google (Alphabet)",
    "QQQ": "QQQ (Invesco Nasdaq-100 ETF)",
    "VOO": "VOO (Vanguard S&P 500 ETF)",
    "NOK": "Nokia",
    "CHYM": "Chime",
    "DNN": "Denison Mines",
    "HOVR": "New Horizon Aircraft (HOVR)",
    "SPCX": "SpaceX",        # update/remove if ticker changes or it's still private
    "NRDY": "Nerdy",
}

CRYPTO_IDS = {
    "bitcoin": "Bitcoin (BTC)",
    "dogecoin": "Dogecoin (DOGE)",
}

SPORTS_TEAMS = [
    "Duke Blue Devils basketball",
    "Duke Blue Devils football",
    "Villanova Wildcats basketball",
    "Chicago Cubs",
    "Chicago Bulls",
    "Chicago Bears",
    "UFC",
]

OUTPUT_FILE = Path(__file__).parent / "dashboard.html"

# =========================== DATA FETCHING ===========================


def fetch_stock_data():
    """Pull current price + daily change for each ticker via yfinance."""
    results = {}
    for ticker, label in STOCK_TICKERS.items():
        try:
            t = yf.Ticker(ticker)
            info = t.fast_info
            price = info.get("last_price")
            prev_close = info.get("previous_close")
            change_pct = None
            if price and prev_close:
                change_pct = round((price - prev_close) / prev_close * 100, 2)
            results[ticker] = {
                "label": label,
                "price": round(price, 2) if price else None,
                "change_pct": change_pct,
                "news": None,  # filled in by fetch_news() if NEWSAPI_KEY is set
            }
        except Exception as e:
            results[ticker] = {"label": label, "price": None, "change_pct": None, "news": None, "error": str(e)}
    return results


def fetch_crypto_data():
    """Pull current price + 24h change from CoinGecko (no key required)."""
    ids = ",".join(CRYPTO_IDS.keys())
    url = (
        f"https://api.coingecko.com/api/v3/simple/price"
        f"?ids={ids}&vs_currencies=usd&include_24hr_change=true"
    )
    results = {}
    try:
        resp = requests.get(url, timeout=10)
        data = resp.json()
        for cid, label in CRYPTO_IDS.items():
            entry = data.get(cid, {})
            results[cid] = {
                "label": label,
                "price": entry.get("usd"),
                "change_pct": round(entry.get("usd_24h_change", 0), 2) if entry.get("usd_24h_change") is not None else None,
                "news": None,
            }
    except Exception as e:
        for cid, label in CRYPTO_IDS.items():
            results[cid] = {"label": label, "price": None, "change_pct": None, "news": None, "error": str(e)}
    return results


def fetch_weather():
    """Pull today's high/low + conditions for Charlotte, NC."""
    if not OPENWEATHER_KEY:
        return {"high": None, "low": None, "condition": "Set OPENWEATHER_KEY to enable auto weather."}
    try:
        url = (
            f"https://api.openweathermap.org/data/2.5/forecast"
            f"?lat={WEATHER_LAT}&lon={WEATHER_LON}&units=imperial&appid={OPENWEATHER_KEY}"
        )
        resp = requests.get(url, timeout=10)
        data = resp.json()
        today = datetime.date.today().isoformat()
        todays_entries = [e for e in data.get("list", []) if e["dt_txt"].startswith(today)]
        if not todays_entries:
            return {"high": None, "low": None, "condition": "No forecast data returned."}
        highs = [e["main"]["temp_max"] for e in todays_entries]
        lows = [e["main"]["temp_min"] for e in todays_entries]
        condition = todays_entries[len(todays_entries) // 2]["weather"][0]["description"].title()
        return {"high": round(max(highs)), "low": round(min(lows)), "condition": condition}
    except Exception as e:
        return {"high": None, "low": None, "condition": f"Error: {e}"}


def fetch_news_for_query(query, page_size=2):
    """Pull a couple of recent headlines for a given query via NewsAPI."""
    if not NEWSAPI_KEY:
        return None
    try:
        url = (
            f"https://newsapi.org/v2/everything"
            f"?q={requests.utils.quote(query)}&sortBy=publishedAt&pageSize={page_size}"
            f"&language=en&apiKey={NEWSAPI_KEY}"
        )
        resp = requests.get(url, timeout=10)
        data = resp.json()
        articles = data.get("articles", [])
        return [{"title": a["title"], "source": a["source"]["name"], "url": a["url"]} for a in articles]
    except Exception:
        return None


def attach_news(stock_data, crypto_data):
    if not NEWSAPI_KEY:
        return stock_data, crypto_data
    for ticker, entry in stock_data.items():
        entry["news"] = fetch_news_for_query(f"{entry['label']} stock")
    for cid, entry in crypto_data.items():
        entry["news"] = fetch_news_for_query(entry["label"])
    return stock_data, crypto_data


def fetch_sports_news():
    """Pull recent headlines per team/league if NEWSAPI_KEY is set."""
    results = {}
    for team in SPORTS_TEAMS:
        results[team] = fetch_news_for_query(team, page_size=1) if NEWSAPI_KEY else None
    return results


def fetch_topic_news(topic):
    return fetch_news_for_query(topic, page_size=2) if NEWSAPI_KEY else None


# =========================== HTML RENDERING ===========================

def fmt_price(price, decimals=2):
    if price is None:
        return "—"
    return f"${price:,.{decimals}f}"


def fmt_change(pct):
    if pct is None:
        return ""
    arrow = "▲" if pct >= 0 else "▼"
    cls = "up" if pct >= 0 else "down"
    return f'<span class="{cls}">{arrow} {abs(pct)}%</span>'


def render_news_block(news):
    if news is None:
        return '<p class="placeholder">[ Paste news blurb here, or set NEWSAPI_KEY for auto headlines ]</p>'
    if not news:
        return '<p class="placeholder">No recent headlines found.</p>'
    items = "".join(
        f'<li><a href="{a["url"]}" target="_blank">{a["title"]}</a> <span class="src">— {a["source"]}</span></li>'
        for a in news
    )
    return f"<ul class='news-list'>{items}</ul>"


def render_stock_card(ticker, entry):
    return f"""
    <div class="card">
      <div class="card-header">
        <span class="ticker">{ticker}</span>
        <span class="label">{entry['label']}</span>
      </div>
      <div class="price-row">
        <span class="price">{fmt_price(entry['price'])}</span>
        {fmt_change(entry['change_pct'])}
      </div>
      {render_news_block(entry['news'])}
    </div>
    """


def render_crypto_card(cid, entry):
    return f"""
    <div class="card">
      <div class="card-header">
        <span class="ticker">{entry['label']}</span>
      </div>
      <div class="price-row">
        <span class="price">{fmt_price(entry['price'], 4 if entry['price'] and entry['price'] < 1 else 2)}</span>
        {fmt_change(entry['change_pct'])}
      </div>
      {render_news_block(entry['news'])}
    </div>
    """


def render_sports_section(sports_news):
    items = ""
    for team, news in sports_news.items():
        items += f"""
        <div class="card">
          <div class="card-header"><span class="label">{team}</span></div>
          {render_news_block(news)}
        </div>
        """
    return items


def render_topic_section(title, news):
    return f"""
    <div class="card wide">
      <div class="card-header"><span class="label">{title}</span></div>
      {render_news_block(news)}
    </div>
    """


def render_dashboard(stock_data, crypto_data, weather, sports_news, nintendo_news, mtg_news):
    today_str = datetime.date.today().strftime("%A, %B %d, %Y")
    now_str = datetime.datetime.now().strftime("%I:%M %p")

    stock_cards = "".join(render_stock_card(t, e) for t, e in stock_data.items())
    crypto_cards = "".join(render_crypto_card(c, e) for c, e in crypto_data.items())
    sports_cards = render_sports_section(sports_news)
    nintendo_card = render_topic_section("Nintendo", nintendo_news)
    mtg_card = render_topic_section("Magic: The Gathering", mtg_news)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Daily Wire Briefing — {today_str}</title>
<style>
  :root {{
    --bg: #0f1115;
    --card-bg: #1a1d24;
    --border: #2a2e38;
    --text: #e6e8eb;
    --muted: #9aa0aa;
    --up: #3ecf6e;
    --down: #e05c5c;
    --accent: #d4af37;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    background: var(--bg);
    color: var(--text);
    font-family: 'Georgia', 'Times New Roman', serif;
    margin: 0;
    padding: 24px;
  }}
  header {{
    text-align: center;
    border-bottom: 3px double var(--accent);
    padding-bottom: 12px;
    margin-bottom: 24px;
  }}
  header h1 {{
    margin: 0;
    letter-spacing: 4px;
    font-size: 28px;
    text-transform: uppercase;
  }}
  header .sub {{
    color: var(--muted);
    font-size: 14px;
    margin-top: 4px;
  }}
  section {{ margin-bottom: 32px; }}
  section h2 {{
    font-size: 16px;
    text-transform: uppercase;
    letter-spacing: 2px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 6px;
    color: var(--accent);
  }}
  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
    gap: 14px;
  }}
  .card {{
    background: var(--card-bg);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 14px 16px;
  }}
  .card.wide {{ grid-column: 1 / -1; }}
  .card-header {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-bottom: 6px;
  }}
  .ticker {{ font-weight: bold; font-size: 15px; }}
  .label {{ color: var(--muted); font-size: 13px; }}
  .price-row {{ display: flex; align-items: baseline; gap: 8px; margin-bottom: 8px; }}
  .price {{ font-size: 20px; font-weight: bold; }}
  .up {{ color: var(--up); font-size: 13px; }}
  .down {{ color: var(--down); font-size: 13px; }}
  .news-list {{ margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.5; }}
  .news-list a {{ color: var(--text); text-decoration: none; }}
  .news-list a:hover {{ text-decoration: underline; }}
  .news-list .src {{ color: var(--muted); }}
  .placeholder {{ color: var(--muted); font-style: italic; font-size: 13px; margin: 0; }}
  .weather-box {{
    background: var(--card-bg);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 16px;
    text-align: center;
    font-size: 16px;
  }}
  footer {{
    text-align: center;
    color: var(--muted);
    font-size: 12px;
    margin-top: 32px;
  }}
</style>
</head>
<body>

<header>
  <h1>Daily Wire Briefing</h1>
  <div class="sub">{today_str} &middot; Generated {now_str}</div>
</header>

<section>
  <h2>Weather — Charlotte, NC</h2>
  <div class="weather-box">
    High {weather['high'] if weather['high'] is not None else '—'}&deg;F /
    Low {weather['low'] if weather['low'] is not None else '—'}&deg;F &mdash;
    {weather['condition']}
  </div>
</section>

<section>
  <h2>Stocks</h2>
  <div class="grid">
    {stock_cards}
  </div>
</section>

<section>
  <h2>Crypto</h2>
  <div class="grid">
    {crypto_cards}
  </div>
</section>

<section>
  <h2>Sports</h2>
  <div class="grid">
    {sports_cards}
  </div>
</section>

<section>
  <h2>Gaming & Hobbies</h2>
  <div class="grid">
    {nintendo_card}
    {mtg_card}
  </div>
</section>

<footer>
  Prices via Yahoo Finance / CoinGecko. News via NewsAPI (if configured).
  Re-run daily_briefing.py to refresh.
</footer>

</body>
</html>
"""
    return html


# =========================== MAIN ===========================

def main():
    print("Fetching stock data...")
    stock_data = fetch_stock_data()

    print("Fetching crypto data...")
    crypto_data = fetch_crypto_data()

    if NEWSAPI_KEY:
        print("Fetching news headlines...")
        stock_data, crypto_data = attach_news(stock_data, crypto_data)

    print("Fetching weather...")
    weather = fetch_weather()

    print("Fetching sports news...")
    sports_news = fetch_sports_news()

    nintendo_news = fetch_topic_news("Nintendo")
    mtg_news = fetch_topic_news("Magic: The Gathering")

    print("Rendering dashboard...")
    html = render_dashboard(stock_data, crypto_data, weather, sports_news, nintendo_news, mtg_news)

    OUTPUT_FILE.write_text(html, encoding="utf-8")
    print(f"Dashboard written to {OUTPUT_FILE.resolve()}")


if __name__ == "__main__":
    main()


# =========================== requirements.txt ===========================
# Save these lines into a separate requirements.txt file:
#
# yfinance
# requests
