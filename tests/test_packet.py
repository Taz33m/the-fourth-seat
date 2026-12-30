from datetime import date

import pytest

from split_vote.nbim import Meeting, Resolution
from split_vote.packet import NoProxy, build, find_proxy, html_to_text, pick_passages, pick_precedents, quote_ok

US = "United States"


def meeting(company="Acme Inc.", day=date(2026, 5, 6), ticker="ACME"):
    return Meeting(f"{ticker}-{day}", company, ticker, day, "Annual", US)


def res(title, vote="For", rec="For", reason="", by_shareholder=False, mid="m"):
    return Resolution(mid, "3", title, by_shareholder, rec, vote, reason, [])


PAY = "Advisory Vote to Ratify Named Executive Officers' Compensation"
DISSENT = res(PAY, "Against", reason="THE ANSWER: shares unlock too early.")
EARLIER = res(PAY, "Against", reason="Last year the award had no holding period.")
LATER = res(PAY, "Against", reason="THE FUTURE: a one-off bonus.")
HISTORY = [
    (meeting(), [DISSENT]),
    (meeting(day=date(2025, 5, 7)), [EARLIER]),
    (meeting("Later Co", date(2026, 5, 20), "LATE"), [LATER]),
    (meeting("Other Co", date(2026, 3, 1), "OTHR"), [res(PAY)]),
]
PROXY = "\n\n".join(
    ["About the meeting. " + "Bring your ticket and a photo ID to the door. " * 40]
    + ["Proposal 2: Executive compensation. Shares vest over three years. The board recommends a vote for this item. " * 12]
    + ["Our stores. " + "We opened new stores in many cities. " * 40]
)


def test_proxy_matches_meeting_date():
    f = [
        {"form": "DEF 14A", "reportDate": "2026-02-24"},
        {"form": "DEFA14A", "reportDate": "2026-05-01"},
        {"form": "DEF 14A", "reportDate": "2025-02-25"},
    ]
    assert find_proxy(f, date(2026, 2, 24)) == f[0]
    with pytest.raises(NoProxy):
        find_proxy(f, date(2026, 5, 1))


def test_passages_match_title_not_number():
    text = (
        "Proposal 1a: Jane Roe. Jane Roe serves on four boards. " + "She joined in 2019. " * 60
        + "\n\nProposal 2: Pay. " + "Shares vest over three years. " * 60
        + "\n\nParking. " + "The garage closes at nine. " * 60
    )
    got = pick_passages(text, "Elect Director Jane Roe", "director", limit=1)
    assert len(got) == 1 and "four boards" in got[0]


def test_passages_keep_document_order_and_size():
    text = "\n\n".join(f"Section {i}. compensation vesting award " + "words here " * 120 for i in range(40))
    got = pick_passages(text, PAY, "pay")
    assert len(got) == 12
    assert [text.index(p[:12]) for p in got] == sorted(text.index(p[:12]) for p in got)
    assert max(map(len, got)) <= 2000


def test_no_answer_or_future_vote_in_packet():
    text = build(meeting(), DISSENT, HISTORY, PROXY).text()
    assert "THE ANSWER" not in text and "THE FUTURE" not in text
    assert "Last year the award had no holding period." in text
    assert "Shares vest over three years." in text
    assert "more than five boards" in text  # the guidelines are always there


def test_precedents_balance_dissents_and_agreements_elsewhere():
    others = [(meeting(f"C{i}", date(2026, 1, 1 + i), f"C{i}"), [res(PAY, "Against" if i % 2 else "For")]) for i in range(20)]
    got = pick_precedents(DISSENT, meeting(), others)
    assert sum("NBIM voted Against" in p for p in got) == 4
    assert sum("NBIM voted For" in p for p in got) == 4
    assert any("C19" in p for p in got) and not any("C2:" in p for p in got)


def test_quote_check():
    p = build(meeting(), DISSENT, HISTORY, PROXY)
    assert quote_ok("shares  vest over THREE years", p)
    assert not quote_ok("shares vest over five years", p)
    assert not quote_ok("the board", p)  # under four words
    curly = build(meeting(), DISSENT, HISTORY, PROXY + "\n\nThe CEO\u2019s compensation award \u201cvests early\u201d on exit.")
    assert quote_ok("The CEO's compensation award \"vests early\" on exit", curly)


def test_html_hides_machine_data_and_keeps_table_cells_apart():
    html = "<html><body><ix:header><ix:hidden>SECRET 123</ix:hidden></ix:header><p>Total pay</p><table><tr><td>CEO</td><td>$5</td></tr></table><p>End</p></body></html>"
    text = html_to_text(html)
    assert "SECRET" not in text
    assert "CEO | $5" in text and "Total pay\n" in text
