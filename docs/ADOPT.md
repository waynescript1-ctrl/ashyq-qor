# Run your own open fund in 10 minutes

Any group that collects money and spends it for others can run its books in the open on Zcash: a
charity, a student club, a grant round, a DAO's small treasury. The fund publishes one viewing key;
anyone can then see every donation and every spend with its memo, while the donors' own wallets stay
private.

The ten minutes are for the configuration. Making the wallet and letting it sync takes longer, and you
do that yourself: the kit never creates a wallet or a key and never asks for a seed.

```bash
python -m tools newfund                      # asks: name, slug, languages, rules, network, address
python -m tools newfund --help               # the same answers as flags, for scripts
```

It writes one folder: `fund.json` (the campaign, in the format the app loads as `FUND_FILE`), a
`README.md` for donors in kk / ru / en (how to pay, vote and check the books), `VIEWING_KEY.md` (how to
make the wallet and publish its key), and `donate-qr.html` when you give an address. Addresses and keys
are checked offline with `core/address.py`: checksum, network, and that the address takes memos.
Committed examples: [charity](../infra/examples/charity/README.md),
[student club](../infra/examples/student-club/README.md),
[grant round](../infra/examples/grant-round/README.md).

Then: make the wallet ([its steps](../infra/examples/charity/VIEWING_KEY.md)), start the watch-only
wallet and the app ([infra/README.md](../infra/README.md)), point `FUND_FILE` at your `fund.json`.

## Recipe 1: a charity (`simple`)

```bash
python -m tools newfund --name "Paws of Almaty" --slug paws-almaty --preset simple --goal 5
```

**You get** a campaign page and bot where each donor gets a QR with a fresh donor code in the memo
(`AQ1|paws-almaty|7KQ2M9XD|`), public totals, a receipt memo on every payment out
(`AQ1|paws-almaty|OUT|invoice 12, 40 kg of food`), a printable poster (`python -m tools poster`) and an
auditor pack anyone can rebuild (`python -m tools export`).

**No voting.** The keeper spends; donors and the public see each spend and its receipt.

## Recipe 2: a student club (`club`)

```bash
python -m tools newfund --name "Robotics club" --preset club --langs kk,ru
```

**You get** recipe 1, plus: members pay dues as donations and vote on each spend with the vote key the
page gave them. Weight is dues paid, so with equal dues it is one member, one vote. Quorum 50% of the
eligible weight, 72 hours of voting, a conflict-of-interest field on every proposal. Try the whole cycle
on demo data first: `python -m tools club demo` ([CLUB_VOTING.md](CLUB_VOTING.md)).

## Recipe 3: a grant round (`grants`)

```bash
python -m tools newfund --name "Community grants Q1" --slug grants-q1 --preset grants
```

A small version of a coinholder-directed grant fund (the idea behind ZIP 1016,
[ZCASH_GOVERNANCE_CASE.md](ZCASH_GOVERNANCE_CASE.md)): donors to the round decide each grant.

**You get** recipe 2 with a week of voting, a 20% quorum and milestones: a grant is paid in tranches,
each payment names one (`AQ1|grants-q1|OUT|P1|M1|invoice 7`), and a tranche paid past its amount is
flagged `over_milestone`. The grant's text, disclosure and milestones are pinned on chain by their
SHA-256 before voting, so a later edit shows as `anchor_mismatch`. Voters who lack time can buy a
pre-vote brief of one proposal ([OVERPAY.md](OVERPAY.md)).

Not yet supported: a review period before voting and a veto by key holders (both in ZIP 1016) are not proposal
fields yet; until they are, a round can only lengthen its voting time (`--hours`).

## Recipe 4: a DAO's treasury (`grants`, run by its members)

```bash
python -m tools newfund --name "Our DAO treasury" --slug dao-treasury --preset grants --network main
```

The same rules as recipe 3; the members are whoever paid into the treasury, weighted by what they paid.
A spend before the result is final, without approval, or over the amount is flagged in public.

**The honest limit for a DAO:** one spending key signs. The vote is a public mandate that anyone can
recount, not a lock: the key holder can still pay against it, and the payment shows as flagged. Shared
custody (FROST threshold signing of the spend itself) is not built; 2 of 3 treasurers authorizing each payout runs on demo data: [FROST.md](FROST.md).

## What stays private, what is public

| Public to anyone with the viewing key | Private |
|---|---|
| every donation's amount, block height and memo (campaign, donor code, note) | the donor's wallet address, balance and other payments |
| every spend's amount, recipient address and receipt memo | who sent a donation (a viewing key cannot prove it) |
| every vote with its donor code, choice and weight | the link from a donor code to a person, unless the donor tells it |
| proposals, their pinned hash, the tally and its flags | the spending key and the seed (never in the kit) |

Details: [PRIVACY.md](../PRIVACY.md), [THREAT_MODEL.md](THREAT_MODEL.md).

## Limits (read before you start)

- **Votes are not secret.** They are pseudonymous: everyone sees each vote with its donor code.
  Nothing resists coercion; a voter can prove how they voted.
- **Weight is money.** Whoever gave more weighs more. One person with several codes counts as several
  voters (not more weight).
- **Small funds leak by amount and time.** In a club of ten, the size and the hour of a payment can
  point to the person.
- **One key spends.** Flags make a bad payment visible; they do not stop it.
- **A viewing key cannot be taken back.** Use a new wallet that never held anything else.
- **Mainnet:** the app runs receive-only there ([MAINNET.md](MAINNET.md)) and nothing of this kit has run
  on mainnet yet. The voting and spending path was exercised on testnet and regtest
  ([LIVE_RUN.md](LIVE_RUN.md)).
- **Receipts are self-reported.** The chain proves that a payment happened and what its memo says, not
  what was bought.

## For wallet developers

Supporting these funds needs no new cryptography, only memo handling:

1. **Carry the memo of a ZIP 321 link** and show it before sending; never drop it silently.
2. **Recognise the memo kinds** in [the memo draft](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#specification):
   donation, spend (with proposal and milestone), vote, anchor; show "donation to campaign X, code Y"
   or "vote yes on proposal N" next to the raw text. The reader rules are written step by step,
   and the [test vectors](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#test-vectors) are exact strings with the
   expected result, checked against the code by `tests/test_zip_draft_vectors.py` and
   `tests/test_memo_vectors.py`.
3. **Import a published UFVK as watch-only** with a birthday height, so a donor can check a fund in
   the wallet they already use ([INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)).
4. **Say who can read it:** a payment to a fund that published its viewing key has a public amount and
   memo. Tell the donor before they write a name in the note.
