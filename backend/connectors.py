"""The public APIs that Patchbay can call. All of them are in the public-apis list and need no key.

Each connector turns a small set of checked inputs into one compact result. To add one, write an input
model and a function, then add a Connector to the list at the end of this file.
"""

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

import httpx
from pydantic import AfterValidator, BaseModel, Field, ValidationError

from .config import Settings
from .errors import AppError


def _code(length: int):
    def check(value: str) -> str:
        value = value.strip().upper()
        if len(value) != length or not (value.isascii() and value.isalpha()):
            raise ValueError(f"needs a code of {length} letters")
        return value

    return AfterValidator(check)


Country = Annotated[str, _code(2)]
Currency = Annotated[str, _code(3)]
Text = Annotated[str, Field(min_length=1, max_length=120)]


class Web:
    """Reads JSON from the APIs and keeps each answer for a few minutes, because free APIs have limits."""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        # Several APIs ask programs to name themselves.
        self.client = httpx.Client(timeout=settings.api_timeout_seconds, transport=transport, follow_redirects=True,
                                   headers={"User-Agent": "Patchbay/1.0 (local learning project)"})  # fmt: skip
        self.keep = settings.cache_seconds
        self._cache: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()

    def _get(self, address: str) -> httpx.Response:
        try:
            return self.client.get(address)
        except httpx.TransportError:  # Free APIs are sometimes slow for a moment. A second try often works.
            return self.client.get(address)

    def json(self, url: str, params: dict | None = None, fresh: bool = False, missing: str = "") -> tuple[object, str]:
        """Returns (data, exact address). `missing` is the message for "nothing found"."""
        address = str(httpx.URL(url, params=params) if params else httpx.URL(url))
        with self._lock:
            hit = self._cache.get(address)
        if hit and not fresh and time.monotonic() - hit[0] < self.keep:
            return hit[1], address
        host = httpx.URL(address).host
        try:
            response = self._get(address)
        except httpx.TimeoutException as error:
            raise AppError(f"{host} took too long to answer.", 504, "api_timeout") from error
        except httpx.HTTPError as error:
            raise AppError(f"{host} could not be reached. Check the internet connection.", 502, "api_unreachable") from error
        if response.status_code in (204, 404, 422) and missing:
            raise AppError(missing, 404, "api_empty")
        if response.status_code == 429 or (response.status_code == 403 and response.headers.get("x-ratelimit-remaining") == "0"):
            raise AppError(f"{host} has a limit for free use, and it is reached. Try again in a minute.", 429, "api_limit")
        if response.status_code >= 400:
            raise AppError(f"{host} answered with an error ({response.status_code}).", 502, "api_error")
        try:
            data = response.json()
        except ValueError as error:
            raise AppError(f"{host} sent an answer that is not JSON.", 502, "api_format") from error
        with self._lock:
            if len(self._cache) > 500:
                self._cache.clear()
            self._cache[address] = (time.monotonic(), data)
        return data, address


INDICATORS = {
    "gdp": ("NY.GDP.MKTP.CD", "GDP", "US$"),
    "gdp_growth": ("NY.GDP.MKTP.KD.ZG", "GDP growth", "% per year"),
    "gdp_per_person": ("NY.GDP.PCAP.CD", "GDP per person", "US$"),
    "population": ("SP.POP.TOTL", "Population", "people"),
    "inflation": ("FP.CPI.TOTL.ZG", "Inflation", "% per year"),
    "unemployment": ("SL.UEM.TOTL.ZS", "Unemployment", "% of the labour force"),
    "internet_users": ("IT.NET.USER.ZS", "Internet users", "% of people"),
}


class EconomyInput(BaseModel):
    countries: list[Country] = Field(min_length=1, max_length=5, description="ISO codes of two letters, for example AE")
    indicator: Literal["gdp", "gdp_growth", "gdp_per_person", "population", "inflation", "unemployment", "internet_users"]
    years: int = Field(1, ge=1, le=20, description="How many of the latest yearly values")


def economy(web: Web, q: EconomyInput, fresh: bool) -> tuple[dict, str]:
    code, label, unit = INDICATORS[q.indicator]
    data, url = web.json(
        f"https://api.worldbank.org/v2/country/{';'.join(q.countries)}/indicator/{code}",
        {"format": "json", "mrnev": q.years, "per_page": q.years * len(q.countries)}, fresh,
    )  # fmt: skip
    rows = data[1] if isinstance(data, list) and len(data) > 1 else None
    if not rows:
        raise AppError("The World Bank has no value for this country and indicator.", 404, "api_empty")
    values: dict[str, list] = {}
    for row in rows:
        if row["value"] is not None:
            values.setdefault(row["country"]["value"], []).append({"year": int(row["date"]), "value": row["value"]})
    return {"indicator": label, "unit": unit, "countries": [{"name": n, "values": sorted(v, key=lambda x: x["year"])} for n, v in values.items()]}, url


class ExchangeInput(BaseModel):
    base: Currency = Field(description="Currency code of three letters, for example USD")
    quotes: list[Currency] = Field(min_length=1, max_length=5)
    days: int = Field(1, ge=1, le=365, description="1 for the latest rate, more for a history")


def exchange(web: Web, q: ExchangeInput, fresh: bool) -> tuple[dict, str]:
    params: dict = {"base": q.base, "quotes": ",".join(q.quotes)}
    if q.days > 1:
        params["from"] = (date.today() - timedelta(days=q.days)).isoformat()
    rows, url = web.json("https://api.frankfurter.dev/v2/rates", params, fresh, "Frankfurter does not cover this currency.")
    if not rows:
        raise AppError("Frankfurter has no rate for this pair of currencies.", 404, "api_empty")
    pairs = {}
    for row in sorted(rows, key=lambda r: r["date"]):
        pairs.setdefault(row["quote"], []).append({"date": row["date"], "rate": row["rate"]})
    result = []
    for quote, rates in pairs.items():
        first, last = rates[0], rates[-1]
        entry = {"quote": quote, "latest": last}
        if len(rates) > 1:
            entry |= {"first": first, "change_percent": round((last["rate"] / first["rate"] - 1) * 100, 2),
                      "lowest": min(r["rate"] for r in rates), "highest": max(r["rate"] for r in rates), "history": rates}  # fmt: skip
        result.append(entry)
    return {"base": q.base, "rates": result}, url


class HolidayInput(BaseModel):
    country: Country = Field(description="ISO code of two letters, for example DE")
    limit: int = Field(5, ge=1, le=20)


def holidays(web: Web, q: HolidayInput, fresh: bool) -> tuple[dict, str]:
    missing = "Nager.Date does not cover this country."
    rows, url = web.json(f"https://date.nager.at/api/v3/NextPublicHolidays/{q.country}", None, fresh, missing)
    if not rows:
        raise AppError(missing, 404, "api_empty")
    return {"country": q.country, "next_holidays": [
        {"date": r["date"], "weekday": date.fromisoformat(r["date"]).strftime("%A"), "name": r["name"], "local_name": r["localName"],
         "whole_country": r["global"]} for r in rows[: q.limit]]}, url  # fmt: skip


WEATHER = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle",
           55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
           66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers",
           81: "showers", 82: "heavy showers", 85: "snow showers", 86: "snow showers", 95: "thunderstorm", 96: "thunderstorm with hail",
           99: "thunderstorm with hail"}  # fmt: skip


class WeatherInput(BaseModel):
    place: Text = Field(description="City name in English, without the country")
    country: Country | None = Field(None, description="ISO code of two letters, to choose between cities with the same name")
    days: int = Field(3, ge=1, le=14)


def weather(web: Web, q: WeatherInput, fresh: bool) -> tuple[dict, str]:
    search = {"name": q.place, "count": 1} | ({"countryCode": q.country} if q.country else {})
    found, _ = web.json("https://geocoding-api.open-meteo.com/v1/search", search, fresh)
    if not found.get("results"):
        raise AppError(f'Open-Meteo does not know the place "{q.place}".', 404, "api_empty")
    spot = found["results"][0]
    data, url = web.json("https://api.open-meteo.com/v1/forecast", {
        "latitude": spot["latitude"], "longitude": spot["longitude"], "timezone": "auto", "forecast_days": q.days,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
    }, fresh)  # fmt: skip
    now, daily = data["current"], data["daily"]
    return {
        "place": spot["name"], "country": spot.get("country"), "units": "°C, km/h, %",
        "now": {"local_time": now["time"], "temperature": now["temperature_2m"], "humidity": now["relative_humidity_2m"],
                "wind": now["wind_speed_10m"], "sky": WEATHER.get(now["weather_code"], "unknown")},
        "days": [{"date": day, "high": high, "low": low, "rain_chance": rain, "sky": WEATHER.get(code, "unknown")} for day, high, low, rain, code in zip(
            daily["time"], daily["temperature_2m_max"], daily["temperature_2m_min"], daily["precipitation_probability_max"], daily["weather_code"], strict=True)],
    }, url  # fmt: skip


class CryptoInput(BaseModel):
    coins: list[Text] = Field(min_length=1, max_length=8, description="CoinGecko ids, for example bitcoin, ethereum, solana")
    currency: Currency = "USD"


def crypto(web: Web, q: CryptoInput, fresh: bool) -> tuple[dict, str]:
    rows, url = web.json("https://api.coingecko.com/api/v3/coins/markets", {
        "vs_currency": q.currency.lower(), "ids": ",".join(c.strip().lower() for c in q.coins), "price_change_percentage": "7d"}, fresh)  # fmt: skip
    if not rows:
        raise AppError("CoinGecko does not know these coins.", 404, "api_empty")
    return {"currency": q.currency, "coins": [
        {"name": r["name"], "price": r["current_price"], "market_cap": r["market_cap"], "change_24h_percent": r["price_change_percentage_24h"],
         "change_7d_percent": r.get("price_change_percentage_7d_in_currency"), "updated": r["last_updated"]} for r in rows]}, url  # fmt: skip


class NewsInput(BaseModel):
    words: list[Text] = Field(default_factory=list, max_length=6, description="Keep stories with one of these words in the title. Empty for all")
    limit: int = Field(8, ge=1, le=20)


def _has_word(text: str, words: list[str]) -> bool:
    """Whole words only, so that "AI" does not match "email"."""
    plain = "".join(c if c.isalnum() else " " for c in text.lower())
    return any(f" {' '.join(w.lower().split())} " in f" {' '.join(plain.split())} " for w in words)


def tech_news(web: Web, q: NewsInput, fresh: bool) -> tuple[dict, str]:
    root = "https://hacker-news.firebaseio.com/v0"
    ids, url = web.json(f"{root}/topstories.json", None, fresh)
    ids = ids[: 80 if q.words else q.limit]

    def read(story: int) -> dict | None:
        try:
            return web.json(f"{root}/item/{story}.json", None, fresh)[0]
        except AppError:
            return None  # One missing story should not lose the others.

    with ThreadPoolExecutor(12) as pool:
        stories = [s for s in pool.map(read, ids) if s and s.get("title")]
    if not stories:
        raise AppError("Hacker News sent no stories.", 502, "api_empty")
    chosen = [s for s in stories if not q.words or _has_word(s["title"], q.words)][: q.limit]
    return {"searched": f"the top {len(stories)} stories now", "words": q.words, "stories": [
        {"title": s["title"], "points": s.get("score", 0), "comments": s.get("descendants", 0), "link": s.get("url") or f"https://news.ycombinator.com/item?id={s['id']}",
         "posted": datetime.fromtimestamp(s["time"], UTC).date().isoformat()} for s in chosen]}, url  # fmt: skip


class JobsInput(BaseModel):
    words: list[Text] = Field(default_factory=list, max_length=6, description="Keep jobs with one of these words in the title or tags. Empty for all")
    remote_only: bool = False
    limit: int = Field(8, ge=1, le=20)


def jobs(web: Web, q: JobsInput, fresh: bool) -> tuple[dict, str]:
    data, url = web.json("https://www.arbeitnow.com/api/job-board-api", None, fresh)
    rows = data["data"]
    found = [r for r in rows if (r["remote"] or not q.remote_only) and (not q.words or _has_word(" , ".join([r["title"], *r["tags"]]), q.words))]
    return {"searched": f"the newest {len(rows)} jobs on Arbeitnow, mostly in Europe", "words": q.words, "matches": len(found), "jobs": [
        {"title": r["title"], "company": r["company_name"], "place": r["location"], "remote": r["remote"], "link": r["url"]} for r in found[: q.limit]]}, url  # fmt: skip


class TopicInput(BaseModel):
    topic: Text = Field(description="Name of a person, company, place or idea")


def background(web: Web, q: TopicInput, fresh: bool) -> tuple[dict, str]:
    data, url = web.json("https://en.wikipedia.org/w/api.php", {
        "action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrsearch": q.topic, "gsrlimit": 2,
        "prop": "extracts|info", "exintro": 1, "explaintext": 1, "exlimit": 2, "inprop": "url"}, fresh)  # fmt: skip
    pages = sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 9))
    if not pages:
        raise AppError(f'Wikipedia has no article about "{q.topic}".', 404, "api_empty")
    return {"articles": [{"title": p["title"], "text": p.get("extract", "")[:1500], "link": p["fullurl"], "edited": p["touched"][:10]} for p in pages]}, url


class ProjectsInput(BaseModel):
    query: Text = Field(description="Two or three search words, for example: vector database")
    language: Text | None = Field(None, description="Programming language, for example Python")
    limit: int = Field(5, ge=1, le=10)


def projects(web: Web, q: ProjectsInput, fresh: bool) -> tuple[dict, str]:
    search = q.query + (f' language:"{q.language}"' if q.language else "")
    data, url = web.json("https://api.github.com/search/repositories", {"q": search, "sort": "stars", "per_page": q.limit}, fresh)
    if not data["items"]:
        raise AppError("GitHub found no project for these words.", 404, "api_empty")
    return {"total_found": data["total_count"], "projects": [
        {"name": r["full_name"], "about": (r["description"] or "")[:200], "stars": r["stargazers_count"], "language": r["language"],
         "last_push": r["pushed_at"][:10], "link": r["html_url"]} for r in data["items"]]}, url  # fmt: skip


@dataclass(frozen=True)
class Connector:
    key: str
    name: str  # As it is called in the public-apis list
    category: str
    title: str
    purpose: str
    limits: str
    site: str
    inputs: type[BaseModel]
    call: Callable
    example: dict


CONNECTORS = {c.key: c for c in (
    Connector("economy", "World Bank", "Science & Math", "Economy", "Yearly figures of countries: GDP, growth, population, inflation, unemployment, internet users.",
              "Yearly values, often one or two years old", "https://data.worldbank.org", EconomyInput, economy, {"countries": ["AE"], "indicator": "gdp"}),
    Connector("exchange", "Frankfurter", "Currency Exchange", "Exchange rates", "Daily exchange rates between currencies, now or as a history.",
              "One rate per day, not live trading prices", "https://frankfurter.dev", ExchangeInput, exchange, {"base": "USD", "quotes": ["EUR"]}),
    Connector("holidays", "Nager.Date", "Calendar", "Public holidays", "The next public holidays of a country.",
              "Not every country is covered", "https://date.nager.at", HolidayInput, holidays, {"country": "DE"}),
    Connector("weather", "Open-Meteo", "Weather", "Weather", "The weather now and the forecast for a city.",
              "Free for non-commercial use only", "https://open-meteo.com", WeatherInput, weather, {"place": "Dubai", "country": "AE"}),
    Connector("crypto", "CoinGecko", "Cryptocurrency", "Crypto prices", "Price, market value and change of cryptocurrencies.",
              "About 5 calls a minute without a key", "https://www.coingecko.com", CryptoInput, crypto, {"coins": ["bitcoin"]}),
    Connector("tech_news", "HackerNews", "Social", "Tech news", "The top technology stories on Hacker News at this moment.",
              "Searches titles of the current top 80 only", "https://news.ycombinator.com", NewsInput, tech_news, {"limit": 3}),
    Connector("jobs", "Arbeitnow", "Jobs", "Job listings", "The newest job listings in Europe and remote.",
              "Searches the first page of listings only", "https://www.arbeitnow.com", JobsInput, jobs, {"limit": 3}),
    Connector("background", "Wikipedia", "Open Data", "Background", "A short explanation of a person, company, place or idea.",
              "Anyone can edit Wikipedia", "https://en.wikipedia.org", TopicInput, background, {"topic": "Dubai"}),
    Connector("projects", "GitHub", "Development", "Open source projects", "Software projects on GitHub, those with the most stars first.",
              "About 10 searches a minute without a key", "https://github.com", ProjectsInput, projects, {"query": "public apis"}),
)}  # fmt: skip


def run(web: Web, key: str, inputs: dict, fresh: bool = False) -> dict:
    """Calls one connector. Every problem comes back as a result with ok = False."""
    connector = CONNECTORS.get(key)
    started = time.monotonic()
    result = {"tool": key, "source": connector.name if connector else key, "inputs": inputs, "ok": False, "error": "", "data": None, "url": ""}
    try:
        if not connector:
            raise AppError(f'There is no connector called "{key}".')
        checked = connector.inputs.model_validate(inputs)
        result["data"], result["url"] = connector.call(web, checked, fresh)
        result["ok"] = True
    except ValidationError as error:
        first = error.errors()[0]
        result["error"] = f"The inputs do not fit: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}"
    except AppError as error:
        result["error"] = error.message
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        result["error"] = f"{connector.name} sent an answer in a form that Patchbay does not know. The API may have changed."
    result |= {"ms": round((time.monotonic() - started) * 1000), "at": datetime.now(UTC).isoformat(timespec="seconds")}
    return result


def run_all(web: Web, calls: list[tuple[str, dict]], fresh: bool = False) -> list[dict]:
    if not calls:
        return []
    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(lambda c: run(web, c[0], c[1], fresh), calls))
