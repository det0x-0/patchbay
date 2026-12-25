"""Builds the application: the endpoints and the web interface."""

import logging
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import connectors
from .agent import Agent
from .ai import AIService
from .catalogue import Catalogue
from .config import APP_VERSION, ROOT, Settings, get_settings
from .connectors import CONNECTORS, Web
from .countries import COUNTRIES
from .database import Database
from .errors import AppError

DIST = ROOT / "frontend" / "dist"
LOCAL = ["localhost", "127.0.0.1", "testserver"]


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class Idea(BaseModel):
    idea: str = Field(min_length=5, max_length=500)


def _error(message: str, status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status)


def snapshot_calls(country: dict) -> dict[str, tuple[str, dict]]:
    code, currency = country["code"], country["currency"]
    calls = {name: ("economy", {"countries": [code], "indicator": name, "years": 12 if name in ("gdp", "inflation") else 1})
             for name in ("gdp", "gdp_growth", "gdp_per_person", "population", "inflation", "internet_users")}  # fmt: skip
    return calls | {
        "exchange": ("exchange", {"base": currency if currency == "EUR" else "USD", "quotes": ["USD" if currency == "EUR" else "EUR" if currency == "USD" else currency], "days": 90}),
        "holidays": ("holidays", {"country": code, "limit": 4}),
        "weather": ("weather", {"place": country["capital"], "country": code, "days": 3}),
        "background": ("background", {"topic": country["name"]}),
    }


def create_app(settings: Settings | None = None, transport: httpx.BaseTransport | None = None, dist: Path = DIST) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
        db = Database(settings.store_path / "patchbay.db")
        app.state.db, app.state.web, app.state.ai = db, Web(settings, transport), AIService(settings)
        app.state.catalogue = Catalogue(settings.catalogue_path, settings.store_path, db)
        app.state.agent = Agent(db, app.state.web, app.state.ai)
        yield
        app.state.agent.close()
        app.state.web.client.close()
        db.close()

    app = FastAPI(title="Patchbay", version=APP_VERSION, lifespan=lifespan, description="Answers questions with live data from free public APIs.")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL)
    state = app.state

    @app.middleware("http")
    async def same_computer(request: Request, call_next):
        """Another website that is open in the browser must not be able to use Patchbay."""
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and urlsplit(origin).hostname not in LOCAL:
            return _error("Requests from other websites are refused.", 403, "foreign_origin")
        return await call_next(request)

    @app.exception_handler(AppError)
    async def app_error(_: Request, error: AppError):
        return _error(error.message, error.status, error.code)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError):
        first = error.errors()[0]
        return _error(f"{'.'.join(str(p) for p in first['loc'][1:])}: {first['msg']}", 422, "invalid_request")

    @app.get("/api/status")
    def status():
        return {"ai": state.ai.status(), "catalogue": state.catalogue.about(), "connectors": len(CONNECTORS)}

    @app.get("/api/connectors")
    def list_connectors():
        return [{k: getattr(c, k) for k in ("key", "name", "category", "title", "purpose", "limits", "site", "example")} for c in CONNECTORS.values()]

    @app.post("/api/connectors/{key}/test")
    def test_connector(key: str):
        if key not in CONNECTORS:
            raise AppError("There is no such connector.", 404, "not_found")
        return connectors.run(state.web, key, CONNECTORS[key].example, fresh=True)

    @app.get("/api/runs")
    def list_runs():
        return state.db.runs()

    @app.post("/api/runs", status_code=202)
    def ask(body: Question):
        return {"id": state.agent.start(body.question.strip())}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: int):
        if not (run := state.db.run(run_id)):
            raise AppError("This question does not exist any more.", 404, "not_found")
        return run

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete_run(run_id: int):
        state.db.delete_run(run_id)

    @app.get("/api/countries")
    def countries():
        return sorted(COUNTRIES.values(), key=lambda c: c["name"])

    @app.get("/api/snapshot/{code}")
    def snapshot(code: str, fresh: bool = False):
        if not (country := COUNTRIES.get(code.upper())):
            raise AppError("This country is not in the snapshot list.", 404, "not_found")
        calls = snapshot_calls(country)
        results = connectors.run_all(state.web, list(calls.values()), fresh)
        return {"country": country, "date": date.today().isoformat(), "parts": dict(zip(calls, results, strict=True))}

    @app.get("/api/catalogue")
    def catalogue(q: str = "", category: str = "", auth: Literal["", "none", "key", "oauth"] = "", offset: int = 0, limit: int = 40):
        return state.catalogue.search(q, category, auth, max(offset, 0), min(max(limit, 1), 100))

    @app.post("/api/catalogue/update")
    def update_catalogue():
        return state.catalogue.update(state.web)

    @app.post("/api/catalogue/find")
    def find_apis(body: Idea):
        return state.catalogue.find(state.ai, body.idea.strip())

    @app.post("/api/catalogue/{entry_id}/check")
    def check_entry(entry_id: str):
        return state.catalogue.check(state.web, entry_id)

    @app.get("/{path:path}", include_in_schema=False)
    def interface(path: str):
        if path.startswith("api/"):
            return _error("Unknown address.", 404, "not_found")
        file = (dist / path).resolve()
        if path and file.is_relative_to(dist.resolve()) and file.is_file():
            return FileResponse(file)
        if (dist / "index.html").is_file():
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
        return _error("Build the interface first: npm run build in the frontend folder.", 503, "not_built")

    return app


app = create_app()
