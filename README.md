# The Fourth Seat

**Three AI seats debate each shareholder vote. If any of them objects to the company's board, a person decides.**

https://github.com/user-attachments/assets/4bf6f21d-e0ca-4425-b0f1-b7f7fe99ffec

**Turn the sound on:** GitHub starts videos muted. **[Play it in your browser](https://taz33m.github.io/the-fourth-seat/)** or
**[see the test results](https://taz33m.github.io/the-fourth-seat/results/)**.

<sub>The film is a real run on NVIDIA's June 2026 ballot, shortened: the waits and the second round of argument are cut, the
lines were recorded again in new voices, and the command line is redrawn so you can read it. Independent student project, not
affiliated with or endorsed by Norges Bank Investment Management.</sub>

## The problem

Norges Bank Investment Management (NBIM) votes on about 110,000 shareholder resolutions a year. In 2025 it backed the
company's board on 94% of them.

So an AI that always says yes would look very accurate and be no use at all. The work is in finding the few votes where NBIM
would object, and those are the ones that need judgment. NBIM's own strategy says technology will
["augment our judgment, not replace it"](https://www.nbim.no/en/news-and-insights/strategy-for-the-fund-management/strategy-28/).

That gave me the question for this project: **when should an AI vote, and when should it call a person?**

## One vote, start to finish

![Eli Lilly, May 2026, item 7. Rulebook votes against in both rounds. Precedent votes for in both rounds. Company votes against, then for. Because a seat objected to Lilly's board, a person decides. NBIM voted for.](images/one-vote.png)

Precedent found that NBIM had backed the same proposal at Lilly in 2024. Rulebook said Lilly had since improved its reporting,
and NBIM's rules only support a proposal like this if there are "significant gaps". After reading both, Company changed its
vote: the shareholder had pointed to 25 of 48 states with no lobbying amounts disclosed.

The seats never agreed, so the vote goes to you, with the one question that would settle it:

> Does Lilly's current disclosure still leave significant gaps in state-level lobbying reporting, or have the 2026
> enhancements meaningfully closed that specific gap?

You can [sit in the fourth seat for this vote](https://taz33m.github.io/the-fourth-seat/), or read the full arguments with
`uv run board LLY 7 --saved`.

## How it works

1. **Collect the evidence.** Every seat gets the same documents: NBIM's voting guidelines, the parts of the company's proxy
   statement that matter for this vote, and how NBIM voted on similar items before ([code](split_vote/packet.py#L213)).
2. **Vote alone.** Each seat argues from one kind of evidence. It must give a vote, a reason and one word-for-word quote.
3. **Check the quote.** Plain code looks for the quote in the documents ([code](split_vote/packet.py#L305)). If it isn't there,
   the seat gets one more try. After that, a person decides.
4. **Read the others and vote again.** A seat may change its vote only if another seat found a fact or rule it had missed
   ([prompt](prompts/round2.md)).
5. **Hand over or vote.** This is the whole rule ([code](split_vote/methods.py#L47)):

```python
return "ai_votes" if not self.invalid and set(self.first + self.final) == {"with"} \
    else "person"
```

In words: the AI votes only if every quote checked out and every seat backed the company's board in both rounds. It never
opposes a board on its own.

## Does it work?

I tested it on 500 real votes from after the AI's training data ends. The question: if a person has time to read only 10% of
the votes, how many of NBIM's objections do they see?

![Share of NBIM's objections found when a person reads 10% of the votes. One AI asked once 86%, the board 84%, one AI asked six times 83%, a lookup of how NBIM voted before 81%, a checklist by type of vote 64%, picking at random 10%.](images/result.png)

<!-- result -->
**Debating or just asking again: too close to call.**

<details>
<summary>The numbers, with their margins of error</summary>

| Who picks the 10% | NBIM’s objections found | The board against it (95% range) |
|---|---|---|
| One AI, asked once | 86% | 8 points behind to 3 ahead |
| **The board** | **84%** |  |
| One AI, asked six times | 83% | 6 points behind to 10 ahead |
| How NBIM voted before, no AI (added after the test) | 81% | 2 points behind to 9 ahead |
| Checklist by type of vote, no AI | 64% | 6 to 28 points ahead |

</details>

A tougher rival, added after the test, is a plain lookup of how NBIM voted before. With no AI it finds 81%, and the board is not clearly better than that: somewhere from 2 points behind to 9 ahead.
<!-- /result -->

What I take from this:

- **Reading the documents helps.** All three AI methods beat sorting votes by type.
- **The debate did not make the AI better at finding objections.** As far as this test can tell, one ask does as well with
  a sixth of the calls.
- **The hand-over rule is useful, but not safe on its own.** It sends 8% of votes to a person, and those hold 76% of NBIM's
  objections. The rest slip through, so I would also have a person check a random sample of the votes the AI casts alone.
- **I would use one ask and the board together.** One ask sorts the pile. The board prepares the votes a person opens, because it hands over both
  sides, a checked quote from each and the question to settle. The test did not measure how much that helps the person.

## The main choices

| Choice | Why |
|---|---|
| Seats differ by evidence, not personality | When they split, you know which two sources disagree. |
| Compare the board with the same AI asked six times | The board also makes six calls, on the same documents. Any gap then comes from the debate, not from extra calls. |
| The AI has no web access or tools | NBIM publishes its votes, so a search could simply find the answer. |
| An objection counts even if the seat later drops it | On 55 practice votes this caught 9 of 12 objections instead of 7, for one more false alarm. |
| Score by objections found, not accuracy | Always agreeing with the company would already score about 96%. |
| Freeze the cases, prompts and scoring first | I could not tune them to the answers. The git tag `freeze-v1` holds them. |

## What went wrong, and what I changed

- **My first comparison was unfair.** In a 20-vote trial the board led six asks by 7 to 6. Its prompts held reading advice the
  single AI never got. With the same advice for everyone it was 6 to 6.
- **My checklist was too easy to beat.** After the test I added a tougher rival with no AI, a lookup of how NBIM voted before.
  It came within three points of the board.
- **A seat put words in NVIDIA's mouth.** In the live room it credited NVIDIA with something a shareholder had said. Now a
  second AI call and a code check go over every spoken line first ([code](split_vote/room.py#L115)).

## The live room

![You type in Claude Code. A hook passes it to a small server on your computer, which runs the meeting and checks every quote and spoken line. It sends live events to the 3D room in your browser and gets your vote back. The seats are three separate Claude calls per round.](images/live-room.png)

Type `/board NVDA` in Claude Code and the meeting opens in a 3D room in your browser. While it is open, whatever you type is
said in the room, and all three seats reread the documents and answer you. Type `for` or `against` to vote.

The room runs the same debate as the test. The seats' short spoken lines are written by the AI from their full arguments, and
nothing said in the room counts in the test.

## Try it

You need [uv](https://docs.astral.sh/uv/) and [Claude Code](https://claude.com/claude-code), signed in.

```
git clone https://github.com/Taz33m/the-fourth-seat
cd the-fourth-seat
uv run board LLY --saved       # replay a saved meeting, with no AI calls
uv run board LLY 7 --saved     # open one item and read the arguments
```

Saved meetings: AAPL, CIEN, COST, DIS, JPM, LLY, MCD, NVDA, PEP, SBUX.

For a live meeting, open the folder in Claude Code and type `/board NVDA`. `/board NVDA 7` opens one item and is faster. It
uses your Claude plan, so you need no API key.

<details>
<summary>Before your first live meeting</summary>

- The proxy statement comes from the SEC, which asks for a contact address: set `SEC_CONTACT` to your email first.
- For voices: `uv sync --group voice`, then `uv run python -m split_vote.voice` (350 MB).
- A full ballot takes about a minute to reach the first argument.
- To run it as text in the terminal, use `uv run board LLY`.
- A fresh copy knows only the past votes of the company you ask about, because NBIM's full record is not included here. The
  test used the record of 900 US companies, so a live run has thinner evidence on what NBIM did elsewhere, and its seats may
  vote differently from the film and the saved meetings.

</details>

## Limits

- NBIM's vote is the yardstick, not proof of the right answer. NBIM also talks to companies and knows things no public
  document says.
- NBIM's practice moves. At these companies it gave combined chair and CEO roles as its reason for opposing a director 215
  times in 2025 and 6 times in 2026. The seats were not told, and all three of the board's false alarms on directors came
  from this.
- It covers large and mid-sized US companies, annual meetings and one AI model.
- The quote check covers each seat's one main quote. Words in quote marks inside its longer argument are not checked in the
  test or the saved meetings, and a few turned out to be loose or credited to the wrong side. The live room does check them.

## More detail

<details>
<summary>How the test was run</summary>

- **Cases:** 500 votes at annual meetings of S&P 500 and S&P MidCap 400 companies, April to June 2026: 150 where NBIM
  opposed the company's board and 350 where it agreed, weighted back to the real mix. Contested meetings, where two sides put
  up rival ballots, are left out.
- **Model:** Claude Sonnet 5. Its training data ends in January 2026, before any of these votes.
- **Rivals:** the same AI asked once and asked six times, and a checklist that reads nothing: shareholder proposals first,
  then pay, then directors, then the rest. The board makes six calls too. Board against six asks was fixed as the main
  comparison before the test ran.
- **Added after the test:** the lookup, which ranks each vote by how often NBIM opposed similar ones before April 2026
  ([code](split_vote/lookup.py)).
- **Margins of error:** 95% ranges from redrawing whole meetings 2,000 times ([code](split_vote/score.py#L58)).
- **Scoring:** six asks average six confidence scores and the board averages three. In a simulation that favoured six asks by
  about 1.5 points.
- **Guidelines:** the version on NBIM's site on December 30, 2026.

The numbers here and on the [results page](https://taz33m.github.io/the-fourth-seat/results/) are built from `data/results/`.

</details>

<details>
<summary>Predictions locked in advance, and how to check them</summary>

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

</details>

<details>
<summary>What is where</summary>

| Folder | What it holds |
|---|---|
| `split_vote/` | The board, the rivals, the scoring and the live room's server. The test froze this folder under its working name, so it kept it. |
| `prompts/` | What each seat is told |
| `data/results/`, `data/live/`, `data/demo/` | Test results, locked predictions, saved meetings |
| `room/` | The 3D room: three.js, with the light worked out once in Blender |
| `page/`, `film/`, `images/` | The results page, the film and the pictures above |
| `tests/` | `uv run pytest` |

</details>

## Credits

- Lee and Souther, [*Beyond Bias: AI as a Proxy Advisor*](https://www.ecgi.global/publications/working-papers/beyond-bias-ai-as-a-proxy-advisor)
  (2026), gave an AI the ISS voting guidelines and matched ISS on 75% of shareholder proposals. This project asks the next
  question: which votes should the AI not make?
- [nuwa-skill](https://github.com/alchaincyf/nuwa-skill), for the idea of skills that hold a round table.
- Voting guidelines and votes: Norges Bank Investment Management, from its
  [guidelines](https://www.nbim.no/en/responsible-investment/voting/global-voting-guidelines/) and
  [voting records](https://www.nbim.no/en/responsible-investment/voting/our-voting-records/). They are NBIM's copyright, quoted
  here for a personal, non-commercial project. Company documents: SEC EDGAR.
- The seats' look is inspired by the characters in OpenAI's
  [hide-and-seek](https://openai.com/index/emergent-tool-use/) research. The models here are original, not theirs.
- Scanned materials and props from [Poly Haven](https://polyhaven.com), skyline photo by Ferdinand Stöhr (all CC0). Voices by
  [Kokoro](https://github.com/hexgrad/kokoro). Typeface: Public Sans ([license](licenses/PublicSans.md)).
- Built by [Tazeem Mahashin](https://tazeem.dev) with Claude Code.
