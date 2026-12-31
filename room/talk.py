"""The words in the bubbles. Every line must be the AI's own, letter for letter: this refuses to write the file otherwise."""
import json, pathlib, sys
src = json.load(open(sys.argv[1])); demo = next(r for r in json.load(open(pathlib.Path(__file__).parent.parent / "data/demo/LLY.json"))["resolutions"] if r["number"] == "7")
SEAT = {"rule": "rulebook", "prec": "precedent", "comp": "company"}
SAY = [  # (round, who, [bubbles])
    (1, "rule", ["Lilly's proxy shows extensive existing disclosure", "suggesting gaps are narrower than the proposal implies"]),
    (1, "prec", ["Exact precedent: this identical resolution at this identical company in 2024 saw NBIM vote For, against the board's Against recommendation."]),
    (1, "comp", ["Lilly already discloses federal and state lobbying totals, trade association payments with lobbying percentages", "making a standalone report largely duplicative."]),
    (2, "rule", ["The governing test is current gap-significance, not repetition of a prior vote regardless of changed facts."]),
    (2, "prec", ["Disclosure enhancement alone hasn't been shown to change NBIM's pattern at this specific company."]),
    (2, "comp", ["Precedent seat is right that this is the identical proposal NBIM supported in 2024 against this same board", "state-level gaps the proposal cites (25 of 48 states undisclosed) remain unaddressed, so I don't see enough change to break the pattern."])]
out = []
for rnd, who, lines in SAY:
    a = src["rounds"][rnd - 1][f"board-{rnd}-{SEAT[who]}"]; full = a["argument"]; at = 0; shown = []
    for l in lines:
        i = full.find(l, at); assert i >= 0, (who, rnd, l); at = i + len(l); before = full[:i].rstrip(); after = full[at:at + 1]
        shown.append(("" if not before or before[-1] in ".?!" else "…") + l + ("" if l[-1] in ".?!" else "…"))
    out.append(dict(round=rnd, who=who, say=shown, full=full, vote="For" if a["vote"] == "against" else "Against"))   # the company's board said Against, so siding against it means For
assert demo["rec"] == "Against"; first = [o["vote"] for o in out[:3]]; final = [o["vote"] for o in out[3:]]
json.dump(dict(company="Eli Lilly", item="7", title="Report on lobbying", formal=demo["title"], date="2026-05-04", board=demo["rec"], fund=demo["vote"], reason=demo["reason"], turns=out), open(sys.argv[2], "w"), indent=1, ensure_ascii=False); print("first", first, "final", final, "fund", demo["vote"]); [print(o["who"], o["round"], o["vote"], o["say"]) for o in out]
