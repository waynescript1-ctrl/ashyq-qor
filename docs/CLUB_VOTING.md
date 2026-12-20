# Student club voting

The four starter steps of a club vote (create a proposal, check eligibility, collect votes, tally), as one command on demo data and as pages of the app. Members are donor codes that paid dues to the club's campaign; a member's weight is their dues, so equal dues give one member one vote.

## One command (DEMO DATA)

```bash
python -m tools club demo --lang kk      # or ru, en; --members 3..40 (default 6, the last one has not paid)
python -m tools club budget --lang ru    # participatory budgeting: three proposals, one budget
```

Both run on a fresh MockChain (no real coins, no network) and print every step in plain words. They drive the app's own code: dues and votes are chain rows, eligibility is `POST /api/voting`, each vote is built by `POST /api/proposals/<id>/vote`, the tally is `core.governance.tally_all`, and the last step is `core.audit` compared with the app's answers. The demo ends with `AUDIT PASS 16/16` and exit code 0. Code: `tools/club.py`; tests: `tests/test_club.py`.

| Step | In `club demo` | On the page / live |
|---|---|---|
| 1. Create a proposal | P1 with a conflict-of-interest disclosure and milestones M1, M2, checked by the same validators as a fund file; its sha256 is pinned on chain (`AQ1\|slug\|PROP\|P1\|...`) | Draft in the fund file, then `python infra/live.py propose --draft 1` ([GOVERNANCE_FIT.md](GOVERNANCE_FIT.md#the-four-starter-steps-student-club-voting)) |
| 2. Check eligibility | Each member's weight from `POST /api/voting`; the member without dues is refused with `no_weight` | Page `#/c/<slug>/vote/<id>`: the vote key stays in the browser, only the donor code is sent |
| 3. Collect votes | One vote per member, one changes their mind (the last vote counts, the first becomes `replaced`) | The page shows a ZIP-321 QR for a 0.0001 ZEC vote payment |
| 4. Tally | Read while open, then after the deadline; the spend waits until deadline + 10 blocks, then pays M1 and M2 with milestone memos | Proposal card on the campaign page; `#/c/<slug>/compare`; `python -m core.governance proposals.json` |

## Two modes: pseudonymous and anonymous

Everything above is the pseudonymous mode: a vote memo names the member's donor code. The club can also vote anonymously: each member with dues gets one token blind-signed by the issuer (RSABSSA, RFC 9474) and votes with the token alone, so nobody, the issuer included, can link a ballot to a member. It ran live on testnet on 20 Dec 2026 and is recounted by separate code (`python -m tools retally anon`). The page `#/club` switches between the two modes; how it works, the live round and an honest comparison with VoteZ and Dauys: [ANON_VOTE.md](ANON_VOTE.md).

## Participatory budgeting

`club budget` publishes three proposals for one budget (70 % of the dues raised). Members vote on each. The rule is `allocate()` in `tools/club.py`:

- only approved proposals can be funded (the tally's own rule: more yes than no weight, quorum if set);
- they are ranked by yes weight; ties by yes minus no weight, then the smaller amount, then the lower id;
- down the ranking, a proposal is funded if its whole amount fits what is left, otherwise it is skipped (`does_not_fit`) and the next one is tried.

In the demo P1 is funded, P2 does not fit what is left, P3 is funded. The allocation is computed by the tool and printed; the chain enforces nothing about the budget, but each spend is still checked against its own proposal and the audit passes.

### The page `#/club`

`python -m tools club page` runs the same budget round and writes [club/page.json](club/page.json) (`--check` compares only); the app serves it at `GET /api/club` and the static snapshot freezes it. The page (header link "Club vote", kk / ru / en, labelled DEMO DATA) shows the members with their dues, every ballot and whether it counted, each proposal counted two ways (by weight in ZEC, as the fund counts, and one member one vote over the same counted ballots), and the budget split under either count with a switch. In the demo they disagree on P3: by weight 0.03 against 0.02 ZEC (one member paid two months), by heads 2 against 2, a tie, so rejected; the weighted split funds P1 and P3, the head count only P1. Every number on the page comes from that file. Tests: `tests/test_club_page.py`.

## A quarterly round after ZIP 1016

```bash
python -m tools club ccf --lang en       # or ru, kk
python -m tools quarterly --from 3150001 --to 3150046 --out dist/quarterly
```

`club ccf` (DEMO DATA, MockChain, no app) runs a Coinholder-Controlled Fund round in small: six coinholders fund it, four proposals are pinned on chain, a vote cast during the 8-block public review is `voted_before_review_end`, votes need an absolute quorum of 0.08 ZEC and a simple majority (one abstain counts toward the quorum only), the fund vetoes P2 with a `VETO` memo, P1 pays M2 only after the report of M1 is pinned with an `RPT` memo, and P4's report of M1 misses its due height (`milestone_overdue`). It prints the flags and ends with `AUDIT PASS 24/24`. `quarterly` writes that round's transparency report (incoming, decisions, payouts, flags) as `.md` and `.csv`; `--mock` and `--from-export` read other sources. Rules and what is not done: [GOVERNANCE_FIT.md](GOVERNANCE_FIT.md#zip-1016-in-small).

## Compare page

`#/compare` (header on wide screens, footer everywhere) opens `#/c/<slug>/compare` for the first campaign with proposals: proposals side by side (status, amount, yes and no weight with voters, turnout, deadline, disclosure, arguments for and against and the consequence of approval or rejection when the proposal states them, milestones spent against approved, counted and flagged payments) and the campaign's spending over time (a step chart and a table with running totals). It reads only `GET /api/campaigns/<slug>`, so it works on the demo (`python -m tools demo`) and in the static replay of live run 2 (`python -m tools snapshot --chain replay`, then open `dist/snapshot-live2/index.html#/compare`). Code: `web/compare.js`; tests: `tests/test_compare_page.py`.

## What is demo and what is live

- Demo: the club, its members, dues, votes and spends in `club demo` and `club budget` exist only in memory and are labelled DEMO DATA.
- Live: a club round ran on Zcash testnet in [live run 6](LIVE_RUN_6.md): four members (four donor codes) paid equal dues of 0.001 TAZ, voted one member one vote on three budget lines, and the funded line was paid with a 2-of-3 FROST authorization. `python -m tools club live` recomputes everything from the run's export into [club/live.json](club/live.json); `#/club` shows it first, labelled LIVE DATA, and the demo one click away (`GET /api/club` serves the live round when its file is there, `GET /api/club/demo` always the demo).
- Earlier: the same vote rules ran on public testnet in run 2 ([LIVE_RUN.md](LIVE_RUN.md)); its replay shows on the Compare page.
- Not built: the budget split is not enforced on chain or in the API, and votes are weighted by money, not one person one vote; equal dues are the club's way to make them equal.

## One thing we found

A donor code has one vote-key chain shared by all proposals. Votes are read block by block, and a viewing key shows no order inside a block, so of one member's votes mined in the same block only the highest key level counts; the others become `stale_key`, whatever their txids. `club budget` therefore mines one vote per block; a member voting on several proposals from a wallet should wait for each vote to be mined.
