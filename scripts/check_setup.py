"""Checks whether Patchbay is ready: the settings, all nine APIs, and one real question to the AI. Run it from the patchbay folder:

    python scripts/check_setup.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pydantic import BaseModel  # noqa: E402

from backend import connectors  # noqa: E402
from backend.ai import AIService  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.errors import AppError  # noqa: E402


class Reply(BaseModel):
    capital: str


def report(good: bool, text: str) -> bool:
    print(("OK       " if good else "PROBLEM  ") + text)
    return good


def main() -> None:
    settings = get_settings()
    ready = report((ROOT / ".env").is_file(), ".env file" if (ROOT / ".env").is_file() else 'There is no .env file. Copy ".env.example" to ".env" and fill it in.')
    ready &= report((ROOT / "frontend" / "dist" / "index.html").is_file(), "Interface")
    web = connectors.Web(settings)
    for result in connectors.run_all(web, [(c.key, c.example) for c in connectors.CONNECTORS.values()]):
        ready &= report(result["ok"], f"{result['source']}: " + (f"answered in {result['ms']} ms" if result["ok"] else result["error"]))
    ai = AIService(settings)
    status = ai.status()
    if report(status["ready"], status["message"]):
        try:
            ai.ask("What is the capital of Japan?", "", Reply)
            report(True, "The AI model answered in the right form.")
        except AppError as error:
            ready = report(False, error.message)
    else:
        ready = False
    print("\nEverything is ready." if ready else "\nPatchbay starts anyway, but the problems above limit what it can do.")


if __name__ == "__main__":
    main()
