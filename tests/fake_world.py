"""Stand-ins for the public APIs and for OmniRoute. The values are invented. There is no AI and no internet here."""

import json
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

KEY, MODEL = "test-key", "gemini/test-model"
NAMES = {"AE": "United Arab Emirates", "DE": "Germany", "SA": "Saudi Arabia"}
requests: list[str] = []
broken: set[str] = set()  # Hosts that answer with an error


def api(request: httpx.Request) -> httpx.Response:
    url, host, query = request.url, request.url.host, request.url.params
    requests.append(str(url))
    if host in broken:
        return httpx.Response(500)

    def ok(data):
        return httpx.Response(200, json=data)

    if host == "api.worldbank.org":
        _, _, _, codes, _, indicator = url.path.split("/")
        if "XX" in codes:
            return ok([{"message": [{"id": "120", "key": "Invalid value", "value": "The provided parameter value is not valid"}]}])
        base = {"NY.GDP.MKTP.CD": 552_324_882_914.0, "SP.POP.TOTL": 11_027_129}.get(indicator, 3.94)
        return ok([{"page": 1}, [
            {"indicator": {"id": indicator, "value": "x"}, "country": {"id": c, "value": NAMES.get(c, c)}, "date": str(2025 - i), "value": base * (1 - i * 0.03)}
            for c in codes.split(";") for i in range(int(query["mrnev"]))]])  # fmt: skip
    if host == "api.frankfurter.dev":
        start = date.fromisoformat(query["from"]) if "from" in query else date.today()
        days = (date.today() - start).days + 1
        return ok([{"date": str(start + timedelta(i)), "base": query["base"], "quote": q, "rate": round(0.9 + (i % 9) * 0.004 + i * 0.0003, 5)}
                   for i in range(days) for q in query["quotes"].split(",")])  # fmt: skip
    if host == "date.nager.at":
        if url.path.endswith("AE"):
            return httpx.Response(404)
        return ok([{"date": "2027-01-01", "localName": "Neujahr", "name": "New Year's Day", "global": True}])
    if host == "geocoding-api.open-meteo.com":
        return ok({"results": [{"name": query["name"], "latitude": 24.4, "longitude": 54.4, "country": "Testland"}]} if query["name"] != "Nowhere" else {})
    if host == "api.open-meteo.com":
        n = int(query["forecast_days"])
        return ok({"current": {"time": "2026-12-23T15:00", "temperature_2m": 24.6, "relative_humidity_2m": 51, "wind_speed_10m": 12.3, "weather_code": 1},
                   "daily": {"time": [str(date.today() + timedelta(i)) for i in range(n)], "temperature_2m_max": [26.1] * n, "temperature_2m_min": [17.4] * n,
                             "precipitation_probability_max": [3] * n, "weather_code": [2] * n}})  # fmt: skip
    if host == "api.coingecko.com":
        return ok([{"name": "Bitcoin", "current_price": 44891, "market_cap": 903399222733, "price_change_percentage_24h": -2.14, "last_updated": "2026-12-22T01:03:49Z"}])
    if host == "hacker-news.firebaseio.com":
        if url.path.endswith("topstories.json"):
            return ok(list(range(1, 101)))
        n = int(url.path.split("/")[-1].removesuffix(".json"))
        return ok(None if n == 2 else {"id": n, "title": f"Show HN: AI tool {n}" if n % 5 == 0 else f"An email client {n}", "score": 100 + n, "time": 1798000000})
    if host == "www.arbeitnow.com":
        return ok({"data": [{"title": t, "company_name": "Test GmbH", "location": "Berlin", "remote": r, "tags": ["IT"], "url": "https://example.com/job"}
                            for t, r in (("Python Developer", True), ("Nurse", False), ("Python Tester", False))]})  # fmt: skip
    if host == "en.wikipedia.org":
        return ok({"query": {"pages": [{"title": query["gsrsearch"], "index": 1, "extract": "A place used in tests.", "fullurl": "https://en.wikipedia.org/wiki/Test", "touched": "2026-12-01T00:00:00Z"}]}})
    if host == "api.github.com":
        return ok({"total_count": 1, "items": [{"full_name": "a/b", "description": None, "stargazers_count": 5, "language": "Python", "pushed_at": "2026-12-01T00:00:00Z", "html_url": "https://github.com/a/b"}]})
    if host == "raw.githubusercontent.com":
        return httpx.Response(200, text="## Index\n### Weather\n| [Only One](https://example.com) | x | No | Yes | Yes |")
    return httpx.Response(404)


class Handler(BaseHTTPRequestHandler):
    plan: dict = {}
    answers: list[dict] = []
    prompts: list[str] = []

    def send(self, status: int, data: dict) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        good = self.headers.get("Authorization") == f"Bearer {KEY}"
        self.send(200 if good else 401, {"data": [{"id": MODEL}]} if good else {"error": {"message": "Invalid API key"}})

    def do_POST(self):
        prompt = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["messages"][1]["content"]
        Handler.prompts.append(prompt)
        if "Choose the API calls" in prompt:
            answer = Handler.plan
        elif "Choose where to look" in prompt:
            answer = {"categories": ["Weather"], "words": ["forecast", "travel"]}
        elif "Choose the APIs that fit" in prompt:
            answer = {"picks": [{"id": "weather.open-meteo", "role": "Shows the forecast."}, {"id": "weather.invented", "role": "Does not exist."}],
                      "first_version": "It shows the weather for a trip.", "gap": ""}  # fmt: skip
        else:
            answer = Handler.answers.pop(0) if len(Handler.answers) > 1 else Handler.answers[0]
        self.send(200, {"id": "1", "object": "chat.completion", "created": 0, "model": MODEL, "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": f"```json\n{json.dumps(answer)}\n```"}}]})  # fmt: skip

    def log_message(self, *args):
        pass


def start(port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
