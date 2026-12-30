"""One Claude call: no tools, no web, saved to disk so a stopped run can carry on."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

MODEL = "claude-sonnet-5"  # training data ends January 2026, before the test votes existed
EFFORT = "medium"
CALLS = Path(__file__).parent.parent / "data" / "calls"
WAIT = 5
_gate = threading.Semaphore(16)  # calls at once, across everything
VOTE = {
    "type": "object",
    "properties": {
        "argument": {"type": "string"},
        "quote": {"type": "string"},
        "vote": {"type": "string", "enum": ["with", "against"]},
        "confidence": {"type": "integer"},
    },
    "required": ["argument", "quote", "vote", "confidence"],
    "additionalProperties": False,
}
TEXT = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
    "additionalProperties": False,
}


class CallFailed(Exception):
    pass


class UsageLimit(Exception):
    pass


@dataclass
class Answer:
    vote: Literal["with", "against"]
    confidence: int
    quote: str
    argument: str

    @property
    def lean(self) -> int:
        """0 is certain NBIM backs the company's board, 100 is certain it does not."""
        return self.confidence if self.vote == "against" else 100 - self.confidence


def _command(system: str, model: str, schema: dict) -> list[str]:
    return [
        "claude", "-p", "--restricted", "--strict-mcp-config", "--tools", "", "--no-session-persistence", "--model", model,
        "--effort", EFFORT, "--output-format", "json", "--json-schema", json.dumps(schema), "--system-prompt", system,
    ]  # fmt: skip


def _attempt(system: str, user: str, model: str, schema: dict) -> dict:
    with tempfile.TemporaryDirectory(prefix="sv-") as empty:
        done = subprocess.run(
            _command(system, model, schema), input=user, capture_output=True, text=True, cwd=empty, timeout=300
        )
    body = json.loads(done.stdout)
    if body.get("is_error"):
        message = str(body.get("result", ""))
        if body.get("api_error_status") == 429 or re.search(r"\blimit\b", message, re.I):
            raise UsageLimit(message)
        raise ValueError(message or "the call reported an error")
    if model not in body.get("modelUsage", {}):
        raise ValueError(f"answered by {list(body.get('modelUsage', {}))}, not {model}")
    out = body["structured_output"]
    if not all(k in out for k in schema["required"]):
        raise ValueError("incomplete answer")
    return {"output": out, "cost": body.get("total_cost_usd", 0), "usage": body.get("usage", {})}


def _call(system: str, user: str, model: str, tag: str, schema: dict) -> dict:
    key = json.dumps([system, user, model, tag, EFFORT, schema])
    path = CALLS / f"{hashlib.sha256(key.encode()).hexdigest()}.json"
    if path.exists():
        return json.loads(path.read_text())["output"]
    problem = None
    for attempt in range(3):
        if attempt:
            time.sleep(WAIT * attempt)
        try:
            with _gate:
                result = _attempt(system, user, model, schema)
        except UsageLimit:
            raise
        except (ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
            problem = e
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}-{threading.get_ident()}")  # a stopped run must not leave half a file
        part.write_text(json.dumps(result | {"tag": tag, "model": model}))
        part.replace(path)
        return result["output"]
    raise CallFailed(f"{tag}: {problem}")


def ask(system: str, user: str, model: str, tag: str) -> Answer:
    out = _call(system, user, model, tag, VOTE)
    return Answer(out["vote"], max(0, min(100, out["confidence"])), out["quote"], out["argument"])


def ask_json(system: str, user: str, model: str, tag: str, schema: dict) -> dict:
    return _call(system, user, model, tag, schema)


def ask_text(system: str, user: str, model: str, tag: str) -> str:
    return _call(system, user, model, tag, TEXT)["text"].strip()
