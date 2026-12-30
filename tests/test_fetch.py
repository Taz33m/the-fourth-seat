import pytest

from split_vote import fetch


def test_errors_are_never_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "CACHE", tmp_path)
    monkeypatch.setattr(fetch, "PAUSE", 0)
    replies = [(503, "busy"), (200, "ok"), (500, "should not be asked")]
    monkeypatch.setattr(fetch, "_download", lambda url, headers: replies.pop(0))
    with pytest.raises(fetch.FetchError):
        fetch.get("https://example.com/a", retries=0)
    assert fetch.get("https://example.com/a") == "ok"
    assert fetch.get("https://example.com/a") == "ok"
    assert len(replies) == 1


def test_sec_needs_a_contact(monkeypatch):
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    with pytest.raises(fetch.NoContact):
        fetch.sec_headers()
    monkeypatch.setenv("SEC_CONTACT", "Split Vote someone@example.com")
    assert fetch.sec_headers() == {"User-Agent": "Split Vote someone@example.com"}
