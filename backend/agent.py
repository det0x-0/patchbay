"""Answers a question: the AI chooses APIs, Patchbay calls them, the AI writes, and fixed code checks the numbers."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from pydantic import BaseModel, Field

from . import connectors, evidence
from .ai import AIService
from .connectors import CONNECTORS, Web
from .database import Database
from .errors import AppError

MAX_CALLS, MAX_ROUNDS, MAX_CHARS = 8, 2, 6000


class Call(BaseModel):
    tool: str
    inputs: dict = Field(description="Must fit the input schema of the tool")
    why: str = Field(description="What this call should show, in at most 12 words")


class Plan(BaseModel):
    calls: list[Call] = Field(description="Empty when the tools cannot help")
    cannot_answer: str = Field("", description="Which part of the question no tool can answer. Empty when there is none")


class Statement(BaseModel):
    text: str = Field(description="One or two sentences")
    sources: list[int] = Field(description="Numbers of the results that prove this statement")


class Answer(BaseModel):
    statements: list[Statement]
    missing: str = Field("", description="What the data does not show, in one sentence. Empty when nothing is missing")
    more_calls: list[Call] = Field(default_factory=list, description="Only if another call is really needed to answer. Usually empty")


PLAN = """Choose the API calls that answer the question of the user. Use as few calls as possible, at most {limit}, and never the same call twice.
Use only the tools below. When a question is only partly covered, call what helps and say in cannot_answer what is not covered.
Today is {today}.

Tools:
{tools}"""

WRITE = """Answer the question of the user from the results only. Put the direct answer in the first statement. Write at most 6 statements.
Every statement names the results that prove it. Leave out anything that no result proves, also when you know it.
Copy numbers as they are in the results. You may round large ones, for example 552.3 billion. Do not calculate new numbers.
Say which year or date a value is from when it is not from today. Do not mention tools, JSON or result numbers in the text.
Today is {today}. You may ask for {left} more calls."""


def describe_tools() -> str:
    return "\n".join(
        f"- {c.key}: {c.purpose} Limit: {c.limits}. Input schema: {json.dumps(c.inputs.model_json_schema()['properties'])}" for c in CONNECTORS.values()
    )


def shorten(data: object) -> str:
    """The text of a result for the AI. A long history of rates is thinned out: the summary values stay."""
    if isinstance(data, dict) and "rates" in data:
        data = data | {"rates": [{k: v for k, v in rate.items() if k != "history"} for rate in data["rates"]]}
    text = json.dumps(data, ensure_ascii=False)
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + " [cut off]"


class Agent:
    def __init__(self, db: Database, web: Web, ai: AIService):
        self.db, self.web, self.ai = db, web, ai
        self._pool = ThreadPoolExecutor(2)

    def close(self) -> None:
        self._pool.shutdown(wait=True, cancel_futures=True)

    def start(self, question: str) -> int:
        status = self.ai.status()
        if not status["ready"]:
            raise AppError(status["message"], 503, status["code"])
        run_id = self.db.add_run(question)
        self._pool.submit(self._work, run_id, question)
        return run_id

    def _work(self, run_id: int, question: str) -> None:
        record: dict = {"calls": [], "answer": None, "model": self.ai.model}
        try:
            self._answer(run_id, question, record)
        except AppError as error:
            self.db.save_run(run_id, "failed", error.message, record)
        except Exception:
            logging.getLogger("patchbay").exception("Question %s failed", run_id)
            self.db.save_run(run_id, "failed", "Something went wrong inside Patchbay. The backend window shows the details.", record)

    def _call(self, run_id: int, record: dict, wanted: list[Call]) -> bool:
        """Runs new calls and adds them to the record. Returns whether there was anything new."""
        done = [(c["tool"], c["inputs"]) for c in record["calls"]]
        fresh: list[Call] = []
        for call in wanted:
            if (call.tool, call.inputs) not in done and len(done) < MAX_CALLS:
                done.append((call.tool, call.inputs))
                fresh.append(call)
        if not fresh:
            return False
        start = len(record["calls"])
        waiting = [{"tool": c.tool, "source": CONNECTORS[c.tool].name if c.tool in CONNECTORS else c.tool, "inputs": c.inputs, "why": c.why, "state": "running"} for c in fresh]
        self.db.save_run(run_id, "running", "Calling the APIs", record | {"calls": record["calls"] + waiting})
        results = connectors.run_all(self.web, [(c.tool, c.inputs) for c in fresh])
        for number, (call, result) in enumerate(zip(fresh, results, strict=True), start + 1):
            record["calls"].append(result | {"number": number, "why": call.why, "state": "done" if result["ok"] else "failed"})
        return True

    def _answer(self, run_id: int, question: str, record: dict) -> None:
        today = date.today().strftime("%A, %d %B %Y")
        asked = f"Question of the user: {question}"
        plan = self.ai.ask(f"{PLAN.format(limit=MAX_CALLS, today=today, tools=describe_tools())}\n\n{asked}", "", Plan)
        if not plan.calls:
            raise AppError(f"None of the connected APIs fits this question. {plan.cannot_answer}".strip())
        self._call(run_id, record, plan.calls)
        for turn in range(MAX_ROUNDS):
            good = [c for c in record["calls"] if c["ok"]]
            if not good:
                raise AppError("None of the API calls worked, so there is nothing to answer from. The calls below show why.")
            self.db.save_run(run_id, "running", "Writing the answer", record)
            left = MAX_CALLS - len(record["calls"]) if turn + 1 < MAX_ROUNDS else 0
            blocks = [f"Result {c['number']} from {c['source']} ({c['why']}):\n{shorten(c['data']) if c['ok'] else 'FAILED: ' + c['error']}" for c in record["calls"]]
            answer = self.ai.ask(f"{WRITE.format(today=today, left=left)}\n\n{asked}", "\n\n".join(blocks), Answer)
            if not (left and answer.more_calls and self._call(run_id, record, answer.more_calls)):
                break
        record["answer"] = self._check(answer, record["calls"], question) | {"missing": answer.missing, "not_covered": plan.cannot_answer}
        if not record["answer"]["statements"]:
            raise AppError("The AI found no answer that the results prove. The calls below show what the APIs sent.")
        self.db.save_run(run_id, "done", "Ready", record)

    @staticmethod
    def _check(answer: Answer, calls: list[dict], question: str) -> dict:
        """Throws away statements without a real source, and compares every number with the sources."""
        data = {c["number"]: c["data"] for c in calls if c["ok"]}
        kept, removed = [], 0
        for statement in answer.statements:
            sources = [n for n in dict.fromkeys(statement.sources) if n in data]
            if sources and statement.text.strip():
                numbers = evidence.check(statement.text, [data[n] for n in sources], question)
                kept.append({"text": statement.text.strip(), "sources": sources, "numbers": numbers})
            else:
                removed += 1
        return {"statements": kept, "removed": removed}
