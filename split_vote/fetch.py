"""Polite downloads: two at a time per site, a pause after each, and cached for good."""

import hashlib
import os
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

CACHE = Path(__file__).parent.parent / "data" / "cache"
PAUSE = 0.4
CONTACT_FILE = Path.home() / ".config" / "split-vote" / "sec_contact"  # never inside the repo
_slots = defaultdict(lambda: threading.Semaphore(2))


class FetchError(Exception):
    pass


class NoContact(Exception):
    pass


def sec_headers() -> dict:
    """The SEC asks automated tools to say who they are, so we do or we stop."""
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if not contact and CONTACT_FILE.exists():
        contact = CONTACT_FILE.read_text().strip()
    if not contact:
        raise NoContact(
            "Set SEC_CONTACT to a name and email address, or save it in "
            f"{CONTACT_FILE}. The SEC requires one for automated downloads."
        )
    return {"User-Agent": contact}


def _download(url: str, headers: dict) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        return 0, str(e)


def get(url: str, headers: dict | None = None, retries: int = 2, fresh: bool = False, keep: bool = True) -> str:
    """Return the page. `fresh` skips the saved copy; `keep=False` does not save one."""
    path = CACHE / hashlib.sha256(url.encode()).hexdigest()
    if path.exists() and not fresh:
        return path.read_text()
    headers = headers or {"User-Agent": "Mozilla/5.0 (compatible; student research)"}
    for attempt in range(retries + 1):
        with _slots[urlsplit(url).netloc]:
            status, text = _download(url, headers)
            time.sleep(PAUSE)
        if status == 200 and not keep:
            return text
        if status == 200:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f"{path.name}.{threading.get_ident()}")
            tmp.write_text(text)
            tmp.replace(path)
            return text
        if attempt < retries:
            time.sleep(3 * (attempt + 1))
    raise FetchError(f"{url} answered {status}")
