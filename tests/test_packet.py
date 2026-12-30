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


def filler(n, start=0):
    """Long, irrelevant paragraphs, each different, like the bulk of a real proxy statement."""
    return [f"Store note {i}. " + f"We opened shop number {i} and served many happy guests that week. " * 14 for i in range(start, start + n)]


def document(*facts):
    parts = filler(30)
    for i, fact in enumerate(facts):
        parts += [fact, *filler(12, 100 + 50 * i)]
    return "\n\n".join(parts)


def noisy(category, *facts):
    """The facts, buried in paragraphs that use all the right words and say nothing."""
    vague = {
        "director": "Our independent directors and the nominating committee chair value board attendance, diversity, tenure and governance. "
        "The lead director, the audit committee and other public company boards since long ago matter to the chairman. ",
        "pay": "Our compensation committee reviews compensation, vesting, performance, ownership guidelines, holding, retention, severance and pension. "
        "Total summary compensation for the CEO and prior say-on-pay support from shareholders shape each award table. ",
    }[category]
    parts = filler(10)
    for i, fact in enumerate(facts):
        parts += [f"Topic {i}{j}. {vague * 4}" for j in range(6)] + [fact]
    return "\n\n".join(parts + filler(5, 900))


PROXY = document("Proposal 2: Executive compensation. Shares vest over three years. The board recommends a vote for this item.")


# --- finding the right document ---


def filing(form, filed, report):
    return {"form": form, "filingDate": filed, "reportDate": report}


def test_proxy_matches_meeting_date():
    f = [filing("DEF 14A", "2026-01-08", "2026-02-24"), filing("DEFA14A", "2026-04-01", "2026-05-01"), filing("DEF 14A", "2025-01-10", "2025-02-25")]
    assert find_proxy(f, date(2026, 2, 24)) == f[0]
    with pytest.raises(NoProxy):
        find_proxy(f, date(2026, 5, 1))


def test_proxy_found_when_the_company_files_its_year_end_date_instead():
    # Tyson files 2025-09-27 (its year end) for a meeting on 2026-02-05
    f = [filing("DEF 14A", "2025-12-17", "2025-09-27"), filing("DEF 14A", "2024-12-18", "2024-09-28")]
    assert find_proxy(f, date(2026, 2, 5)) == f[0]
    with pytest.raises(NoProxy):  # two candidates: do not guess
        find_proxy(f + [filing("DEF 14A", "2025-12-20", "2025-09-27")], date(2026, 2, 5))


# --- choosing passages ---


def test_director_packet_answers_what_the_guidelines_ask():
    text = noisy(
        "director",
        "Jane Roe, age 61, director since 2019. Committees: Audit. " + "She led a large bank for a decade. " * 26,
        "Ms. Roe. Other current public company boards: Alpha Corp, Beta Corp, Gamma Corp and Delta Corp.",
        "Each director attended at least 75% of the meetings of the board and its committees.",
        "Our board has determined that nine of our eleven directors are independent.",
        "The same person serves as Chairman and Chief Executive Officer. Our lead independent director runs executive sessions.",
        "Four of our eleven directors are women. The Nominating Committee is chaired by Mr. Smith.",
    )
    got = "\n".join(pick_passages(text, "Elect Director Jane Roe", "director"))
    for fact in ("director since 2019", "Alpha Corp, Beta Corp", "at least 75%", "nine of our eleven", "Chairman and Chief Executive", "directors are women"):
        assert fact in got


def test_text_right_after_a_biography_is_kept_with_it():
    bio = "Jane Roe, age 61, director since 2019. " + "She led a large bank for a decade. " * 27
    text = document(bio + "\n\nShe also sits on the boards of Alpha, Beta, Gamma, Delta and Epsilon.")
    assert "Alpha, Beta, Gamma" in "\n".join(pick_passages(text, "Elect Director Jane Roe", "director"))


def test_pay_packet_answers_what_the_guidelines_ask():
    text = noisy(
        "pay",
        "At our 2025 annual meeting, 61% of votes cast supported our say-on-pay proposal.",
        "In June the committee granted the CEO a one-time retention award worth $38 million.",
        "Restricted stock units vest in equal installments over three years from the grant date.",
        "Our stock ownership guidelines require the CEO to hold shares worth six times salary.",
        "On a change in control, unvested awards accelerate and severance is three times base salary.",
        "Summary Compensation Table | Salary | Stock Awards | Total | $41,200,000",
    )
    got = "\n".join(pick_passages(text, PAY, "pay"))
    for fact in ("61% of votes", "$38 million", "over three years", "six times salary", "accelerate", "$41,200,000"):
        assert fact in got


def test_shareholder_packet_holds_the_whole_proposal_and_the_reply():
    body = [
        "Proposal 6: Shareholder proposal requesting a report on lobbying payments.",
        "RESOLVED: shareholders request a yearly report on lobbying payments. " + "Lobbying payments matter to investors. " * 20,
        "SUPPORTING STATEMENT. " + "Lobbying carries reputational risk. " * 24,
        "STATEMENT IN OPPOSITION. The board recommends a vote AGAINST. " + "We already publish our lobbying payments twice a year. " * 15,
    ]
    text = document("Contents: report on lobbying payments, page 88.", "\n\n".join(body))
    got = pick_passages(text, "Report on Lobbying Payments and Policy", "shareholder")
    joined = "\n".join(got)
    assert "RESOLVED" in joined and "SUPPORTING STATEMENT" in joined and "already publish our lobbying payments" in joined


def test_passages_keep_document_order_and_size():
    text = document(*[f"Section {i}. compensation vesting award over {i} years, retention " + "words here " * 60 for i in range(40)])
    got = pick_passages(text, PAY, "pay")
    assert 10 <= len(got) <= 20
    assert [text.index(p[:30]) for p in got] == sorted(text.index(p[:30]) for p in got)
    assert max(map(len, got)) <= 1100 and len(set(got)) == len(got)


# --- choosing past votes ---


def test_no_answer_or_future_vote_in_packet():
    text = build(meeting(), DISSENT, HISTORY, PROXY).text()
    assert "THE ANSWER" not in text and "THE FUTURE" not in text
    assert "Last year the award had no holding period." in text
    assert "Shares vest over three years." in text
    assert "more than five boards" in text  # the guidelines are always there


def others(n, title=PAY, **kw):
    return [(meeting(f"C{i}", date(2026, 1, 1 + i), f"C{i}"), [res(title, "Against" if i % 2 else "For", **kw)]) for i in range(n)]


def test_precedents_balance_dissents_and_agreements_elsewhere():
    got = pick_precedents(DISSENT, meeting(), others(20))
    assert sum("NBIM voted Against" in p for p in got) == 4
    assert sum("NBIM voted For" in p for p in got) == 4
    assert any("C19:" in p for p in got) and not any("C2:" in p for p in got)


def test_one_company_cannot_fill_the_list():
    slate = [(meeting("Big Slate", date(2026, 4, 30), "SLAT"), [res(f"Elect Director P{i}") for i in range(12)])]
    more = [(meeting(f"C{i}", date(2026, 2, 1 + i), f"C{i}"), [res("Elect Director Q")]) for i in range(5)]
    got = pick_precedents(res("Elect Director Jane Roe"), meeting(), slate + more)
    assert sum("Big Slate" in p for p in got) == 1


def test_similar_topics_beat_recent_ones():
    chair = "Require Independent Board Chair"
    rows = [(meeting("Old Match", date(2025, 6, 1), "OLD"), [res(chair, "For", "Against", by_shareholder=True)])]
    rows += [(meeting(f"C{i}", date(2026, 4, 1 + i), f"C{i}"), [res("Report on Plastic Packaging", "For", "Against", by_shareholder=True)]) for i in range(8)]
    got = pick_precedents(res(chair, rec="Against", by_shareholder=True), meeting(), rows)
    assert any("Old Match" in p for p in got)


def test_counts_show_how_common_dissent_is_without_counting_the_future():
    rows = others(20) + [(meeting("Late", date(2026, 5, 9), "LATE"), [res(PAY, "Against")])]
    assert pick_precedents(DISSENT, meeting(), rows)[0].startswith(
        "In the 12 months before this meeting, NBIM opposed the company's board on 10 of 20 similar resolutions"
    )


# --- quotes and page text ---


def test_quote_check():
    p = build(meeting(), DISSENT, HISTORY, PROXY)
    assert quote_ok("shares  vest over THREE years", p)
    assert not quote_ok("shares vest over five years", p)
    assert not quote_ok("the board", p)  # under four words
    curly = build(meeting(), DISSENT, HISTORY, document("The CEO\u2019s one-time retention award \u201cvests early\u201d on exit."))
    assert quote_ok("The CEO's one-time retention award \"vests early\" on exit", curly)


def test_html_hides_machine_data_and_keeps_table_cells_apart():
    html = "<html><body><ix:header><ix:hidden>SECRET 123</ix:hidden></ix:header><p>Total pay</p><table><tr><td>CEO</td><td>$5</td></tr></table><p>End</p></body></html>"
    text = html_to_text(html)
    assert "SECRET" not in text
    assert "CEO | $5" in text and "Total pay\n" in text
