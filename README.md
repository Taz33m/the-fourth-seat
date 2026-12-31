# Split Vote

**When should an AI vote, and when should it call a person?**

Norges Bank Investment Management (NBIM) votes on about 110,000 shareholder resolutions a year. In 2025 it backed the
company's board on 94% of them. The skill is in spotting the rest.

Split Vote is a `/board` command for Claude Code. Three AI seats read each resolution on a company's ballot. If none of
them objects, the AI votes with the company's board. If any seat objects, at any point, a person decides.

*Independent student project. Not affiliated with or endorsed by NBIM.*

## The result

<!-- result -->
**Debating or just asking again: too close to call.** When a person reads 10% of the votes, the board puts 84% of NBIM’s objections in front of them. The same AI asked six times manages 83%, asked once 86%, and a checklist with no AI 64%. Against six asks, the board is likely somewhere from 6 points behind to 10 ahead. Asking once takes a sixth of the calls, and the test cannot tell it apart from the board either.
<!-- /result -->

The main comparison, board against six asks, was fixed before the test ran. The full page is in `page/index.html`, and
every number on it is built from `data/results/`.

## How the board works

| Seat | Argues from |
|---|---|
| Rulebook | NBIM's public voting guidelines |
| Precedent | How NBIM voted on similar items before |
| Company | The company's own case in its proxy statement |

1. Each seat votes alone and must quote its source. A quote that is not in the documents word for word is rejected.
2. Each seat reads the other two and votes again.
3. No objection in either round: the AI votes with the company's board. Anything else goes to a person, with the
   arguments side by side and the one question that would settle it.

The AI never opposes a company's board on its own.

## Try it

You need [uv](https://docs.astral.sh/uv/) and [Claude Code](https://claude.com/claude-code), signed in.

```
uv run board LLY --saved       # replay a saved meeting, no network needed
uv run board LLY 7 --saved     # open one item and read the arguments
uv run board LLY               # hold the meeting live, in about half a minute
```

Saved meetings: AAPL, CIEN, COST, DIS, JPM, LLY, MCD, NVDA, PEP, SBUX.

Inside Claude Code, `/board LLY` does the same. A live run downloads the proxy statement from the SEC, which asks for a
contact address: set `SEC_CONTACT` to your email first. It also uses your Claude plan.

## The test

- **Cases:** 500 votes at US annual meetings from April to June 2026: 150 where NBIM opposed the company's board and
  350 where it agreed, weighted back to the real mix.
- **Model:** Claude Sonnet 5. Its training data ends in January 2026, before any of these votes.
- **Rivals, on identical documents:** a checklist with no AI, the same AI asked once, and the same AI asked six times.
  The board also makes six calls, so any gap comes from the debate and not from extra effort.
- **Measure:** if a person reads 10% of all votes, how many of NBIM's objections do they see?
- **Frozen first:** cases, prompts and scoring are fixed in the git tag `freeze-v1`, made before the test ran.

Plain accuracy is not reported, because always agreeing with the company's board would already score about 96%.

## Predictions locked in advance

`data/live/` holds predictions made before NBIM's vote was public. Each has a fingerprint, timestamped with
[OpenTimestamps](https://opentimestamps.org). To check one yourself:

```
uv run python -m split_vote.live reveal     # do the predictions still match their fingerprints?
uvx --python 3.12 --from opentimestamps-client ots verify data/live/FILE.sha256.ots   # when was it stamped?
```

`data/live/log.jsonl` also lists every company that was skipped and why. One known slip: for Rockwell Automation the
ballot reader missed the board's recommendation on four directors, so they were left out. The prediction was already
locked, so it stays as it is.

## Limits

- NBIM's vote is the yardstick, not proof of the right answer.
- US annual meetings only, and one AI model.
- NBIM talks to companies and knows things no public document says.
- Contested meetings, where two sides put up rival ballots, are left out.

## Credits

- Lee and Souther, *Beyond Bias: AI as a Proxy Advisor* (2026), gave an AI the ISS voting guidelines and matched ISS on
  75% of proposals. Split Vote asks the next question: which votes should the AI not make?
- [nuwa-skill](https://github.com/alchaincyf/nuwa-skill), for the idea of skills that hold a round table.
- Votes from [NBIM's voting records](https://www.nbim.no/en/responsible-investment/voting/our-voting-records/).
  Company documents from SEC EDGAR. Typeface: Public Sans, under the SIL Open Font License.
- Built with Claude Code.
