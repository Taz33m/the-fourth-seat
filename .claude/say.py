"""While a board meeting is open, what you type in Claude Code is said in the room. The rest of the time this does nothing."""

import json
import sys
import urllib.request
from pathlib import Path

text = json.load(sys.stdin).get("prompt", "").strip()
door = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "data" / "runs" / "room.json"
if text and text[0] not in "/!#" and door.exists():
    try:
        url = f"http://127.0.0.1:{json.loads(door.read_text())['port']}"
        if json.load(urllib.request.urlopen(f"{url}/open", timeout=2)):
            vote = text.strip(".! ").capitalize()
            path, body = ("/vote", {"vote": vote}) if vote in ("For", "Against") else ("/say", {"text": text})
            head = {"Content-Type": "application/json"}
            urllib.request.urlopen(urllib.request.Request(url + path, json.dumps(body).encode(), head), timeout=2)
            print(json.dumps({"decision": "block", "reason": "You voted." if path == "/vote" else "Said in the room."}))
    except (OSError, ValueError, KeyError):
        pass  # the room is gone, so this is an ordinary message
