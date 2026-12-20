# Donor wishes and the report mode

By default a fund here runs as a **report**: donors see how much came in and what it was spent on, and the
fund decides how to spend. Voting on spending is an option a fund turns on itself (`"mode": "vote"`).

On top of the report, a donor may leave a **wish**: which of the fund's categories (food, medicine, treatment, ...)
they would like the money to go to. The fund sees the summary ("70 % of the money asked for medicine") and still
decides. The campaign page then shows, side by side, **what donors wished for** and **what was actually spent**,
per category.

## Why this way: what fund directors told us

We asked directors of charitable funds whether they would use donor voting on spending. The answers were the
same in substance: "as the director I know better where the money is needed", and "someone else deciding how I
run my fund is not relevant for us". A fund answers for its spending to its board, its auditors and the law; a
vote by anonymous donors does not fit that, and a tool that requires it will not be used. What they did not
object to is being seen: showing what came in and where it went. So voting moved from the default to an option,
and the donor got a voice that does not bind anyone: a wish, counted openly and shown next to the facts. If the
fund spends differently from what donors asked, everyone can see that, and the fund can explain why. We do not
claim this replaces oversight; it makes the gap between wishes and spending visible, nothing more.

## Fund file

```json
{"slug": "paws-wishes", "title_kk": "...", "title_ru": "...", "title_en": "...", "address": "auto",
 "goal_zat": 10000000,
 "mode": "report",
 "categories": [
   {"code": "food", "title_kk": "Азық", "title_ru": "Корм", "title_en": "Food"},
   {"code": "med",  "title_kk": "Дәрі", "title_ru": "Лекарства", "title_en": "Medicine"}
 ]}
```

- `mode`: `report` (default) or `vote`. A campaign without `mode` whose fund file publishes proposals for it is
  read as `vote`, so fund files written before this setting keep working. `report` together with proposals is
  refused when the file is loaded. In `report` mode the API shows no proposals for the campaign and refuses votes
  and delegations with `409 voting_off`; the page has no voting block and no "check my vote" panel.
- `categories`: at most 12; `code` is 2-12 characters `a-z`, `0-9`.

## Memo

The wish is the first word of the donation's note, so the donation memo format does not change
(`core/memo.py` reads it as an ordinary donation with a note):

```
AQ1|paws-wishes|05VA0QHP|#med for the cats
AQ1|paws-wishes|05VA0QHP|[kz:ALA] #food            (after the optional region tag)
AQ1|paws-wishes|OUT|#med vet pharmacy, receipt 0412 (a spend names its category the same way)
```

The page offers the categories as a list next to the amount; the ZIP 321 link it builds carries the memo with the
wish (`POST /api/campaigns/<slug>/request` with `"wish": "med"`; a code that is not one of the campaign's
categories is refused with `422 unknown_category`).

## How it is counted (`core/wishes.py`)

- Only confirmed incoming rows whose memo is a donation to this campaign carry a wish; only confirmed outgoing
  rows with a spend memo count as spending. An incoming "spend", an outgoing "donation", a vote, another campaign's
  memo or an unmined transaction moves nothing.
- The weight is the amount the chain says the fund received, never a number written in the memo.
- A `#word` that is not one of the campaign's categories (a typo, a removed category, a look-alike letter such as a
  Cyrillic `е` or a full-width `＃`) is counted as **unknown**, never as a category. A note without `#` is a
  donation **without a wish**.
- A wish is public like the rest of the memo: anyone with the viewing key reads it. It says nothing about who gave.

## Live testnet run, 20 Dec 2026

Five donations with different wishes (three for medicine, one for food, one without a wish) were paid one at a
time to the run-2 fund (0.011 TAZ), then the fund made one spend marked `#med` (0.003 TAZ plus the fee).
Summary from the chain rows: medicine 63.6 % of the money (3 donations), food 27.3 % (1), no wish 9.1 % (1);
spent 0.0031 TAZ, all of it on medicine. The rows the fund's watch-only wallet lists
and the summary computed from them are in [runs/donor-wishes-2026-12-20.json](runs/donor-wishes-2026-12-20.json);
the log with every txid and explorer link is [runs/donor-wishes-2026-12-20.txt](runs/donor-wishes-2026-12-20.txt).
Re-check offline:

```bash
python -m tools wishes            # recomputes the summary from the recorded chain rows: PASS / FAIL
python -m tools txids             # every txid of the run exists on testnet
```

An explorer shows that the shielded transactions exist; the amounts and memos need the fund's viewing key
(`infra/fund2.ufvk.txt`, see [INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)).
