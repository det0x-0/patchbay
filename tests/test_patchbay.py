import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import catalogue, connectors, evidence
from backend.config import Settings
from backend.connectors import CONNECTORS, Web
from backend.main import create_app

from . import fake_world
from .fake_world import Handler

GDP = {"tool": "economy", "inputs": {"countries": ["AE"], "indicator": "gdp"}, "why": "Size of the economy"}


@pytest.fixture(scope="session")
def gateway():
    server = fake_world.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    server.shutdown()


@pytest.fixture(autouse=True)
def clean():
    fake_world.requests.clear()
    fake_world.broken.clear()
    Handler.prompts, Handler.plan, Handler.answers = [], {"calls": [GDP]}, [{"statements": [{"text": "The GDP was US$552.3 billion in 2025.", "sources": [1]}]}]


@pytest.fixture
def web():
    return Web(Settings(_env_file=None), httpx.MockTransport(fake_world.api))


@pytest.fixture
def make(gateway, tmp_path):
    def build(**changes):
        values = {"store_path": tmp_path, "omniroute_base_url": gateway, "omniroute_api_key": fake_world.KEY, "omniroute_model": fake_world.MODEL}
        return TestClient(create_app(Settings(_env_file=None, **values | changes), httpx.MockTransport(fake_world.api)))

    return build


@pytest.fixture
def client(make):
    with make() as client:
        yield client


def ask(client, question="How big is the economy of the UAE?") -> dict:
    started = client.post("/api/runs", json={"question": question})
    assert started.status_code == 202, started.text
    end = time.monotonic() + 15
    while time.monotonic() < end:
        run = client.get(f"/api/runs/{started.json()['id']}").json()
        if run["state"] != "running":
            return run
        time.sleep(0.02)
    raise AssertionError("The run did not finish")


@pytest.mark.parametrize("key", CONNECTORS)
def test_every_connector_reads_its_example(web, key):
    result = connectors.run(web, key, CONNECTORS[key].example)
    assert result["ok"], result["error"]
    assert result["url"].startswith("https://")


def test_connector_problems_become_messages(web):
    assert "does not cover" in connectors.run(web, "holidays", {"country": "AE"})["error"]
    assert "no value" in connectors.run(web, "economy", {"countries": ["XX"], "indicator": "gdp"})["error"]
    assert "does not know the place" in connectors.run(web, "weather", {"place": "Nowhere"})["error"]
    assert "inputs do not fit" in connectors.run(web, "exchange", {"base": "../x", "quotes": ["EUR"]})["error"]
    assert "no connector" in connectors.run(web, "invented", {})["error"]
    fake_world.broken.add("api.coingecko.com")
    assert "error (500)" in connectors.run(web, "crypto", {"coins": ["bitcoin"]})["error"]


def test_unknown_answer_form_is_reported():
    web = Web(Settings(_env_file=None), httpx.MockTransport(lambda r: httpx.Response(200, json={"new": "form"})))
    for key, connector in CONNECTORS.items():
        result = connectors.run(web, key, connector.example)
        assert not result["ok"] and result["error"], key


def test_limits_and_cache(web):
    connectors.run(web, "crypto", {"coins": ["bitcoin"]})
    connectors.run(web, "crypto", {"coins": ["bitcoin"]})
    assert len(fake_world.requests) == 1
    connectors.run(web, "crypto", {"coins": ["bitcoin"]}, fresh=True)
    assert len(fake_world.requests) == 2
    busy = Web(Settings(_env_file=None), httpx.MockTransport(lambda r: httpx.Response(429)))
    assert "limit" in connectors.run(busy, "crypto", {"coins": ["bitcoin"]})["error"]


def test_one_slow_answer_gets_a_second_try():
    tries = []

    def slow_once(request):
        tries.append(request)
        if len(tries) == 1:
            raise httpx.ReadTimeout("slow")
        return fake_world.api(request)

    web = Web(Settings(_env_file=None), httpx.MockTransport(slow_once))
    assert connectors.run(web, "crypto", {"coins": ["bitcoin"]})["ok"] and len(tries) == 2


def test_exchange_history(web):
    rate = connectors.run(web, "exchange", {"base": "usd", "quotes": ["EUR"], "days": 30})["data"]["rates"][0]
    assert len(rate["history"]) == 31 and rate["lowest"] <= rate["latest"]["rate"] <= rate["highest"]


def test_word_filters_use_whole_words(web):
    stories = connectors.run(web, "tech_news", {"words": ["AI"], "limit": 20})["data"]["stories"]
    assert stories and all("AI" in s["title"] for s in stories)
    jobs = connectors.run(web, "jobs", {"words": ["python"], "remote_only": True})["data"]
    assert [j["title"] for j in jobs["jobs"]] == ["Python Developer"]


@pytest.mark.parametrize(("text", "found"), [
    ("US$552.3 billion", True), ("US$552 billion", True), ("US$560 billion", False), ("552,324,882,914", True), ("0.55 trillion", True),
    ("in 2025", True), ("in 2019", False), ("on 25 December 2026", True), ("a fall of 2.1%", True), ("a fall of 2.2%", False), ("3 countries", True),
])  # fmt: skip
def test_evidence(text, found):
    data = {"value": 552_324_882_914.0, "year": 2025, "date": "2026-12-25", "change": -2.14, "list": ["a", "b", "c"]}
    assert all(n["found"] for n in evidence.check(text, [data])) is found


def test_answer_with_sources(client):
    run = ask(client)
    assert run["state"] == "done", run["stage"]
    statement = run["answer"]["statements"][0]
    assert statement["sources"] == [1] and all(n["found"] for n in statement["numbers"])
    assert run["calls"][0]["url"].startswith("https://api.worldbank.org/v2/country/AE/")
    assert client.get("/api/runs").json()[0]["question"] == run["question"]
    assert client.delete(f"/api/runs/{run['id']}").status_code == 204
    assert client.get(f"/api/runs/{run['id']}").status_code == 404


def test_invented_numbers_and_sources_are_caught(client):
    Handler.answers = [{"statements": [{"text": "The GDP was 777 billion.", "sources": [1]}, {"text": "I know this anyway.", "sources": [9]}]}]
    answer = ask(client)["answer"]
    assert answer["removed"] == 1
    assert answer["statements"][0]["numbers"] == [{"text": "777 billion", "found": False}]


def test_second_round_and_no_repeated_calls(client):
    more = {"tool": "exchange", "inputs": {"base": "USD", "quotes": ["AED"]}, "why": "Rate"}
    Handler.answers = [{"statements": [], "more_calls": [GDP, more]}, {"statements": [{"text": "Done.", "sources": [2]}], "more_calls": [more]}]
    run = ask(client)
    assert [c["tool"] for c in run["calls"]] == ["economy", "exchange"] and run["state"] == "done"


def test_one_failed_api_does_not_stop_the_answer(client):
    Handler.plan = {"calls": [{"tool": "holidays", "inputs": {"country": "AE"}, "why": "x"}, GDP]}
    Handler.answers = [{"statements": [{"text": "The GDP was 552.3 billion.", "sources": [1, 2]}]}]
    run = ask(client)
    assert [c["state"] for c in run["calls"]] == ["failed", "done"] and run["answer"]["statements"][0]["sources"] == [2]


def test_no_answer_without_data(client):
    fake_world.broken.add("api.worldbank.org")
    run = ask(client)
    assert run["state"] == "failed" and "None of the API calls worked" in run["stage"] and run["calls"]
    Handler.plan = {"calls": [], "cannot_answer": "Football results are not covered."}
    assert "Football" in ask(client)["stage"]


def test_without_ai_the_rest_still_works(make):
    with make(omniroute_api_key="") as client:
        assert client.post("/api/runs", json={"question": "What is new?"}).status_code == 503
        assert client.get("/api/snapshot/AE").json()["parts"]["gdp"]["ok"]
        assert client.get("/api/catalogue").json()["total"] > 2000


def test_snapshot(client):
    parts = client.get("/api/snapshot/ae").json()["parts"]
    assert parts["exchange"]["ok"] and not parts["holidays"]["ok"] and len(parts["gdp"]["data"]["countries"][0]["values"]) == 12
    assert client.get("/api/snapshot/ZZ").status_code == 404


def test_catalogue_search(client):
    keyless = client.get("/api/catalogue", params={"q": "weather forecast", "auth": "none"}).json()
    assert keyless["total"] and all(e["auth"] == "none" for e in keyless["entries"])
    assert client.get("/api/catalogue", params={"q": "open-meteo", "category": "Weather"}).json()["entries"][0]["connector"] == "weather"


def test_idea_finder_drops_invented_apis(client):
    found = client.post("/api/catalogue/find", json={"idea": "A weather planner for trips"}).json()
    assert [p["id"] for p in found["picks"]] == ["weather.open-meteo"]


def test_a_broken_update_keeps_the_old_list(client):
    before = client.get("/api/status").json()["catalogue"]["total"]
    assert client.post("/api/catalogue/update").status_code == 502
    assert client.get("/api/status").json()["catalogue"]["total"] == before


def test_link_check(client, monkeypatch):
    monkeypatch.setattr(catalogue, "_is_private", lambda host: host == "inside.example")
    entry = client.get("/api/catalogue", params={"limit": 1}).json()["entries"][0]["id"]
    assert client.post(f"/api/catalogue/{entry}/check").json()["check"]["state"] == "down"
    assert client.get("/api/catalogue", params={"limit": 1}).json()["entries"][0]["check"]["code"] == 404
    web = Web(Settings(_env_file=None), httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "http://inside.example/"})))
    assert "private network" in catalogue.check_link(web, "https://example.com")["message"]


def test_private_addresses():
    assert catalogue._is_private("127.0.0.1") and catalogue._is_private("localhost") and catalogue._is_private("192.168.1.1")


def test_other_websites_are_refused(client):
    assert client.post("/api/runs", json={"question": "Hello there"}, headers={"origin": "https://evil.example"}).status_code == 403
