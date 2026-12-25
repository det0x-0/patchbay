"""The public-apis list: reading it, searching it, checking its links, and finding APIs for an idea."""

import ipaddress
import json
import re
import socket
import threading
import time
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from .ai import AIService
from .connectors import CONNECTORS, Web
from .database import Database, now
from .errors import AppError

SOURCE = "https://raw.githubusercontent.com/public-apis/public-apis/master/README.md"
ROW = re.compile(r"^\|?\s*\[([^\]]+)\]\((\S+?)\)\s*\|(.+)$")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def parse(text: str) -> list[dict]:
    """Reads the tables below "## Index": name, link, description, auth, HTTPS, CORS."""
    entries, category, used = [], "", set()
    for line in text[max(text.find("## Index"), 0) :].splitlines():
        if line.startswith("### "):
            category = line[4:].strip()
        match = ROW.match(line)
        if not match or not category:
            continue
        cells = [c.strip() for c in match[3].split("|")]
        if len(cells) < 4 or not match[2].startswith(("http://", "https://")):
            continue
        base = key = f"{_slug(category)}.{_slug(match[1]) or 'api'}"
        count = 2
        while key in used:
            key, count = f"{base}-{count}", count + 1
        used.add(key)
        auth = cells[1].strip("`")
        entries.append({
            "id": key, "name": match[1].strip(), "url": match[2], "about": cells[0], "category": category,
            "auth": "none" if auth.lower() == "no" else "oauth" if auth.lower() == "oauth" else "key",
            "https": cells[2].lower() == "yes", "cors": cells[3].lower() if cells[3].lower() in ("yes", "no") else "unknown",
        })  # fmt: skip
    return entries


class Terms(BaseModel):
    categories: list[str] = Field(description="Up to 6 categories from the list, copied exactly")
    words: list[str] = Field(description="Up to 10 single search words for the kind of data that the idea needs")


class Pick(BaseModel):
    id: str
    role: str = Field(description="What this API does in the app, in one sentence")


class Picks(BaseModel):
    picks: list[Pick] = Field(description="3 to 6 APIs that work together")
    first_version: str = Field(description="What a simple first version of the app does with them, in two or three sentences")
    gap: str = Field("", description="What the idea needs that none of the APIs offers. Empty when nothing is missing")


class Catalogue:
    def __init__(self, bundled: Path, store: Path, db: Database):
        self.updated_file, self.db = store / "catalogue.json", db
        file = self.updated_file if self.updated_file.is_file() else bundled
        self._load(json.loads(file.read_text("utf-8")))
        self._lock = threading.Lock()

    def _load(self, content: dict) -> None:
        self.date, self.entries = content["date"], content["entries"]
        self.by_id = {e["id"]: e for e in self.entries}
        connected = {(c.name, c.category): c.key for c in CONNECTORS.values()}
        self.connected = {e["id"]: connected[e["name"], e["category"]] for e in self.entries if (e["name"], e["category"]) in connected}

    def about(self) -> dict:
        counts: dict[str, int] = {}
        for entry in self.entries:
            counts[entry["category"]] = counts.get(entry["category"], 0) + 1
        return {"date": self.date, "total": len(self.entries), "without_key": sum(e["auth"] == "none" for e in self.entries),
                "categories": [{"name": n, "count": c} for n, c in sorted(counts.items())]}  # fmt: skip

    def _full(self, entry: dict, checks: dict) -> dict:
        return entry | {"connector": self.connected.get(entry["id"]), "check": checks.get(entry["id"])}

    def search(self, text: str, category: str, auth: str, offset: int, limit: int) -> dict:
        words = text.lower().split()
        found = []
        for entry in self.entries:
            if (category and entry["category"] != category) or (auth and entry["auth"] != auth):
                continue
            name, everything = entry["name"].lower(), f"{entry['name']} {entry['about']} {entry['category']}".lower()
            if all(w in everything for w in words):
                found.append((-sum(w in name for w in words), entry))
        found.sort(key=lambda pair: pair[0])  # Matches in the name first. The order of the list stays otherwise.
        checks = self.db.checks()
        return {"total": len(found), "entries": [self._full(e, checks) for _, e in found[offset : offset + limit]]}

    def update(self, web: Web) -> dict:
        try:
            response = web.client.get(SOURCE, timeout=60)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise AppError("The list could not be downloaded from GitHub. The old list stays in use.", 502, "update_failed") from error
        entries = parse(response.text)
        if len(entries) < 500:  # The layout of the file must have changed.
            raise AppError("The new list could not be read. The old list stays in use.", 502, "update_failed")
        before = set(self.by_id)
        content = {"date": now()[:10], "entries": entries}
        with self._lock:
            self.updated_file.parent.mkdir(parents=True, exist_ok=True)
            self.updated_file.write_text(json.dumps(content, ensure_ascii=False), "utf-8")
            self._load(content)
        return self.about() | {"added": len(set(self.by_id) - before), "removed": len(before - set(self.by_id))}

    def check(self, web: Web, entry_id: str) -> dict:
        entry = self.by_id.get(entry_id)
        if not entry:
            raise AppError("This API is not in the list.", 404, "not_found")
        result = check_link(web, entry["url"]) | {"at": now()}
        self.db.save_check(entry_id, result)
        return self._full(entry, {entry_id: result})

    def find(self, ai: AIService, idea: str) -> dict:
        names = [c["name"] for c in self.about()["categories"]]
        terms = ai.ask(f"A developer has an idea for an app. Choose where to look for free APIs.\nIdea: {idea}\nCategories: {', '.join(names)}", "", Terms)
        words = [w.lower() for w in terms.words if len(w) > 2][:10]
        scored = []
        for entry in self.entries:
            text = f"{entry['name']} {entry['about']}".lower()
            score = 2 * sum(w in text for w in words) + (2 if entry["category"] in terms.categories else 0)
            if score:
                scored.append((score + (1 if entry["auth"] == "none" else 0) + (1 if entry["id"] in self.connected else 0), entry))
        scored.sort(key=lambda pair: -pair[0])
        candidates = {e["id"]: e for _, e in scored[:70]}
        if not candidates:
            raise AppError("The list has nothing that fits this idea. Try to describe the data that the app needs.", 404, "nothing_found")
        lines = "\n".join(f"{e['id']} | {e['name']} | {e['about'][:140]} | login: {e['auth']}" for e in candidates.values())
        answer = ai.ask(
            f"Choose the APIs that fit this app idea best. Prefer APIs without a login. Use only ids from the data, copied exactly.\nIdea: {idea}", lines, Picks
        )
        checks = self.db.checks()
        picks = {p.id: p.role for p in answer.picks if p.id in candidates}
        if not picks:
            raise AppError("The AI model named no API from the list. Try again.", 502, "ai_format")
        return {"idea": idea, "first_version": answer.first_version, "gap": answer.gap, "considered": len(candidates),
                "picks": [self._full(candidates[i], checks) | {"role": role} for i, role in picks.items()]}  # fmt: skip


def _is_private(host: str) -> bool:
    """The list is written by many people. A link in it must not reach into the local network."""
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        return False  # Unknown host. The request itself fails then.
    return any(not ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses)


def check_link(web: Web, url: str) -> dict:
    started = time.monotonic()
    result = {"state": "down", "code": None, "message": "", "ms": 0}
    try:
        for _ in range(6):
            if _is_private(httpx.URL(url).host):
                return result | {"message": "The link leads into a private network."}
            with web.client.stream("GET", url, follow_redirects=False) as response:
                step = response.next_request
                result["code"] = response.status_code
            if not step:
                break
            url = str(step.url)
        else:
            return result | {"message": "Too many redirects."}
    except httpx.TimeoutException:
        return result | {"message": "No answer in time."}
    except (httpx.HTTPError, httpx.InvalidURL):
        return result | {"message": "The site could not be reached."}
    code = result["code"]
    result["ms"] = round((time.monotonic() - started) * 1000)
    if code < 400:
        return result | {"state": "up", "message": "The page answers."}
    if code in (401, 403, 405, 429):
        return result | {"state": "unclear", "message": "The site answers, but refuses automatic visits."}
    return result | {"message": "The page was not found." if code in (404, 410) else "The site answers with an error."}
