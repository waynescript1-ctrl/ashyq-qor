# Community grants Q1

An open fund made with `python -m tools newfund` (Ashyq Qor, docs/ADOPT.md). Slug `grants-q1`, network **testnet** (TAZ, test coins with no value), preset **grants**: a grant round: donors vote on each grant for a week, quorum 20%, paid in milestones, with a conflict-of-interest disclosure.

## How to give (en)

Open the fund's page or bot, choose "Community grants Q1" and pay the QR from any shielded Zcash wallet. The memo carries a fresh donor code, for example `AQ1|grants-q1|7KQ2M9XD|`. Keep the code and the secret vote key the page shows: the code finds your gift in the public books, the key lets you vote.

### How to vote

When the fund publishes a proposal, open its card on the page, type your vote key and pay the vote QR (0.0001 of a coin). Your weight is what your code gave to this campaign before the deadline. You can change your vote until the deadline; the last one counts. Votes are public with their donor code, not secret.

### How to check the books

The fund publishes its viewing key. Import it into your own wallet (watch-only) and you see every donation and every spend with its memo; or run the audit command below. Nobody can spend with this key.

## For the fund's keeper

1. Make the wallet on your own machine and publish only its viewing key: `VIEWING_KEY.md`.
2. Point the app at this folder's `fund.json` (`FUND_FILE`); `address: auto` gives the campaign a fresh address of the watch-only wallet. Run setup: `infra/README.md`.
3. Every payment out carries a receipt memo, for example `AQ1|grants-q1|OUT|invoice 12, what was bought`. Write no names of private people there.

## Rules of this preset

- Voting time: 168 hours, turned into a deadline block height when you publish a draft: `python infra/live.py propose --draft 1 --hours 168`. The draft's text is pinned on chain by its SHA-256, so a later edit shows as `anchor_mismatch`.
- Quorum: 20% of the eligible weight must vote (`quorum_bps: 2000`), otherwise the result is `no_quorum`.
- Weight is money: what a donor code gave to this campaign before the deadline.
- Pay only after the result is final (deadline + 10 blocks), with the proposal in the memo: `AQ1|grants-q1|OUT|P1|M1|invoice 12`. An early, unapproved or too large payment is flagged in public.
- `disclosure_kk/ru/en`: write any tie between the people deciding and the recipient; empty shows as "none declared". It is part of the pinned text.
- `milestones`: tranches that add up to the amount; each payment names one (`M1`, `M2`), a tranche paid past its amount is flagged `over_milestone`.
- Not in this preset (not built): a separate review period before voting, a veto by key holders, secret ballots. One spending key signs; a payment against the vote is flagged, not blocked.

## Check it yourself

From a clone of the Ashyq Qor repository, with this folder next to it. The audit starts a throwaway watch-only wallet from the published key; it needs a light server, not the fund's server.

```bash
python -m core.audit verify --ufvk fund.ufvk.txt --birthday $(cat fund.birthday.txt) --fund fund.json
python -m tools export grants-q1 --format zip --ufvk fund.ufvk.txt --birthday $(cat fund.birthday.txt) --fund fund.json
```

## Limits (honest)

- Amounts, memos and timing are public to everyone with the viewing key; donor addresses are not.
- In a small fund the amount and the time of a gift can point to the person who gave it.
- Votes are pseudonymous and weighted by money; one person with several codes counts as several voters.
- Testnet: the coins have no value. Move to mainnet with a new wallet, never the testnet seed.
