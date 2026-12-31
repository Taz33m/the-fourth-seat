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


def test_big_documents_can_be_read_without_keeping_a_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "CACHE", tmp_path)
    monkeypatch.setattr(fetch, "PAUSE", 0)
    monkeypatch.setattr(fetch, "_download", lambda url, headers: (200, "big"))
    assert fetch.get("https://example.com/big", keep=False) == "big"
    assert list(tmp_path.iterdir()) == []


def test_sec_contact_can_live_outside_the_project(tmp_path, monkeypatch):
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    monkeypatch.setattr(fetch, "CONTACT_FILE", tmp_path / "sec_contact")
    (tmp_path / "sec_contact").write_text("Split Vote someone@example.com\n")
    assert fetch.sec_headers() == {"User-Agent": "Split Vote someone@example.com"}


def test_sec_needs_a_contact(tmp_path, monkeypatch):
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    monkeypatch.setattr(fetch, "CONTACT_FILE", tmp_path / "missing")
    with pytest.raises(fetch.NoContact):
        fetch.sec_headers()
    monkeypatch.setenv("SEC_CONTACT", "Split Vote someone@example.com")
    assert fetch.sec_headers() == {"User-Agent": "Split Vote someone@example.com"}


def test_ordinary_downloads_do_not_name_the_project(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "CACHE", tmp_path)
    monkeypatch.setattr(fetch, "PAUSE", 0)
    sent = []
    monkeypatch.setattr(fetch, "_download", lambda url, headers: sent.append(headers) or (200, "ok"))
    fetch.get("https://example.com/a")
    assert "split" not in str(sent).lower()
