# Split Vote

**When should an AI vote, and when should it call a person?**

Norges Bank Investment Management (NBIM) votes on about 110,000 shareholder resolutions a year. In 2025 it backed the
company's board on 94% of them. The skill is in spotting the rest.

Split Vote is a `/board` command for Claude Code. Three AI seats read each resolution on a company's ballot. If none of
them objects, the AI votes with the company's board. If any seat objects, at any point, a person decides.

*Independent student project. Not affiliated with or endorsed by NBIM.*

## The result

<!-- result -->
**Debating or just asking again: too close to call.** When a person reads 10% of the votes, the board puts 84% of NBIM’s objections in front of them. The same AI asked six times manages 83%, asked once 86%, and a checklist that only looks at the type of vote 64%. Against six asks, the board is likely somewhere from 6 points behind to 10 ahead. Asking once takes a sixth of the calls, and the test cannot tell it apart from the board either.

A tougher rival, added after the test, is a plain lookup of how NBIM voted before. With no AI it finds 81%, and the board is not clearly better than that: somewhere from 2 points behind to 9 ahead.
<!-- /result -->

The main comparison, board against six asks, was fixed before the test ran. The full page is in `page/index.html`, and
the test numbers on it are built from `data/results/`.

## How the board works

| Seat | Argues from |
|---|---|
| Rulebook | NBIM's public voting guidelines |
| Precedent | How NBIM voted on similar items before |
| Company | The company's own case in its proxy statement |

1. Each seat votes alone and must quote the documents word for word. If the quote is not there, the seat gets one more
   try, and after that a person decides. This checks each seat's one main quote. Words in quote marks inside its longer
   argument are not checked in the test or the saved meetings, and a few turned out to be loose or credited to the wrong
   side. In the live room below they are checked, and nothing unverified is spoken as a quote.
2. Each seat reads the other two and votes again.
3. No objection in either round: the AI votes with the company's board. Anything else goes to a person, with the
   arguments side by side and the one question that would settle it.

The AI never opposes a company's board on its own.

## Try it

You need [uv](https://docs.astral.sh/uv/) and [Claude Code](https://claude.com/claude-code), signed in.

```
uv run board LLY --saved       # replay a saved meeting, with no AI calls
uv run board LLY 7 --saved     # open one item and read the arguments
uv run board LLY               # hold the meeting live, in about half a minute
```

Saved meetings: AAPL, CIEN, COST, DIS, JPM, LLY, MCD, NVDA, PEP, SBUX.

Inside Claude Code, open this folder and type `/board NVDA`. The meeting opens in a 3D council room in your browser. While
it is open, whatever you type in Claude Code is said in the room: all three seats reread the documents and answer you. Type
`for` or `against` to vote. A full ballot takes about a minute to reach the first argument; `/board NVDA 7` opens one item
and is faster. The short lines the seats speak are written by the AI from their full arguments. The room is a demonstration:
nothing said in it counts in the test. For voices: `uv sync --group voice`, then `uv run python -m split_vote.voice` (350 MB).

A live run downloads the proxy statement from the SEC, which asks for a
contact address: set `SEC_CONTACT` to your email first. It also uses your Claude plan.

A fresh copy knows only the past votes of the company you ask about, because NBIM's full record is not included here. The
test used the record of 900 US companies, so expect a live run to have thinner evidence on what NBIM did elsewhere.

## The test

- **Cases:** 500 votes at annual meetings of S&P 500 and S&P MidCap 400 companies, April to June 2026: 150 where NBIM
  opposed the company's board and 350 where it agreed, weighted back to the real mix.
- **Model:** Claude Sonnet 5. Its training data ends in January 2026, before any of these votes.
- **Rivals:** the same AI asked once and asked six times, on identical documents, and a checklist with no AI. The board
  also makes six calls, so any gap comes from the seats and their debate, not from extra calls. The checklist reads
  nothing: shareholder proposals first, then pay, then directors, then the rest.
- **A tougher rival, added after the test:** a lookup that ranks each vote by how often NBIM opposed similar ones before
  April 2026 (`split_vote/lookup.py`). It uses no AI and comes close to the board.
- **Measure:** if a person reads 10% of all votes, how many of NBIM's objections do they see?
- **Frozen first:** cases, prompts and scoring are fixed in the git tag `freeze-v1`, made before the test ran.

Plain accuracy is not reported, because always agreeing with the company's board would already score about 96%.

## Predictions locked in advance

`data/live/` holds predictions made before NBIM's vote was public. Each has a fingerprint, timestamped with
[OpenTimestamps](https://opentimestamps.org). To check one yourself:

```
uv run python -m split_vote.live reveal     # do the predictions still match their fingerprints?
uvx --python 3.12 --from opentimestamps-client ots --no-bitcoin verify data/live/CMC-2027-01-13.sha256.ots
```

The second command names a Bitcoin block and its merkle root. Look the block up on any block explorer: if the root
matches, the fingerprint existed when that block was mined. The first 22 predictions are in block 982386 or 982387, both
mined on December 31, 2026 (UTC).

A stamp proves a prediction existed by then. It does not prove it was the only one made.

`data/live/log.jsonl` also lists every company that was skipped and why. One known slip: for Rockwell Automation the
ballot reader missed the board's recommendation on four directors, so they were left out. The prediction was already
locked, so it stays as it is.

## Limits

- NBIM's vote is the yardstick, not proof of the right answer.
- NBIM's practice moves. At these companies it gave combined chair and CEO roles as its reason for opposing a director
  215 times in 2025 and 6 times in 2026. The seats were not told, and all three of the board's false alarms on directors
  came from this.
- Large and mid-sized US companies only, annual meetings only, and one AI model.
- The guidelines are the version on NBIM's site on December 30, 2026.
- Six asks average six confidence scores and the board averages three. In a simulation that favoured six asks by about
  1.5 points.
- NBIM talks to companies and knows things no public document says.
- Contested meetings, where two sides put up rival ballots, are left out.

## Credits

- Lee and Souther, [*Beyond Bias: AI as a Proxy Advisor*](https://www.ecgi.global/publications/working-papers/beyond-bias-ai-as-a-proxy-advisor)
  (2026), gave an AI the ISS voting guidelines and matched ISS on 75% of shareholder proposals. Split Vote asks the next question: which votes should the AI not make?
- [nuwa-skill](https://github.com/alchaincyf/nuwa-skill), for the idea of skills that hold a round table.
- Votes from [NBIM's voting records](https://www.nbim.no/en/responsible-investment/voting/our-voting-records/).
  Company documents from SEC EDGAR. Typeface: Public Sans, under the SIL Open Font License.
- Built with Claude Code.
