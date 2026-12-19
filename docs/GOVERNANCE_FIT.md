# Governance and coordination: what exists, what does not

How the governance ideas for Zcash voting map onto this repository. "Not yet" means not built.

| Idea | What we have |
|---|---|
| Voting UI in Kazakh and Russian | The page and the bot in kk / ru / en ([web/i18n.js](../web/i18n.js), [bot/texts.py](../bot/texts.py)); `python -m tools i18n` checks every key exists in all three |
| Comparing proposals and spending | Page `#/c/<slug>/compare`: proposals side by side (amount, yes / no weight, turnout, disclosure, milestones spent against approved, flagged payments) and spending over time; works on the demo and the run-2 replay ([CLUB_VOTING.md](CLUB_VOTING.md#compare-page)) |
| Independent results dashboard | `python -m core.governance proposals.json` recounts every tally from your own watch-only wallet; `python -m tools verify` and the auditor pack checked in the browser ([VERIFY_IN_BROWSER.md](VERIFY_IN_BROWSER.md), [INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)) |
| Grant milestones and expenditure | Proposal `milestones` (tranches adding up to the amount); a spend memo `AQ1\|slug\|OUT\|P<id>\|M<n>\|receipt` is counted per milestone, flags `over_milestone`, `unknown_milestone` ([core/governance.py](../core/governance.py), [tests/unit/test_governance_milestones.py](../tests/unit/test_governance_milestones.py)). `infra/live.py spend` does not take a milestone yet: build the memo with `spend_memo(..., milestone=n)` |
| Membership voting for local communities | Partly: members are the donors of one campaign (a donor code with a counted donation). Weight is money, not one member one vote; with equal dues it is one member one vote (`python -m tools club demo`, demo data) |
| Participatory budgeting | Partly: donors approve or reject each proposal; `python -m tools club budget` (demo data) funds approved proposals from the top by yes weight until one budget runs out, with a fixed tie rule. The split is computed by the tool, not enforced on chain |
| Conflict-of-interest disclosure | Proposal `disclosure_kk/ru/en`, shown on the card in kk / ru / en ("none declared" when empty), part of the anchored digest, so a silent edit shows as `anchor_mismatch` (same test file) |
| Treasury coordination with FROST | Not yet. Spends are checked against approved, final proposals (`not_approved`, `before_deadline`, `before_finality`, `over_amount`), but one spending key signs; the FROST plan is in [FUTURE_FROST.md](FUTURE_FROST.md) |

## The four starter steps (Student Club Voting)

1. **Create a proposal.** Add a draft (title in kk / ru / en, amount, recipient, optional `quorum_bps`, `disclosure_*`, `milestones`) to the fund file, then `python infra/live.py propose --draft 1`: it sets the deadline height and pins the text hash on chain (`AQ1|slug|PROP|P1|<sha256>`). Offline: `python -m tools demo` has P1 to P3.
2. **Check eligibility.** The page `#/c/<slug>/vote/<id>` asks for the vote key, derives the donor code in the browser and asks `POST /api/voting` for its weight per campaign; zero weight means "cannot vote here".
3. **Collect votes.** The page turns the vote into a ZIP-321 QR (0.0001 ZEC with the vote memo); from a wallet script: `python infra/live.py vote --donor A --proposal 1 --choice yes`.
4. **Tally.** The page shows it live; anyone recounts it with `python -m core.governance proposals.json` against their own import of the fund's viewing key (`--mock` for the demo chain), or `python -m tools verify`.

## Ballot secrecy, eligibility, double votes

A shielded payment alone gives none of these. What this design gives, and what it does not:

- **Who sees a vote.** Everyone. A vote is a memo `AQ1|slug|VOTE|P<id>|<donor code>|<yes/no>|<level>.<key>` to the fund, and the fund publishes its viewing key, so every holder of that key (in practice any auditor or visitor) reads each vote with its donor code and weight. The page shows the code cut to 4 characters; `/api/proposals` returns it in full. Votes are **pseudonymous, not secret**.
- **Donor identity.** Hidden from the public and from the fund: a shielded payment does not show the sender's address, so only the donor code links votes to donations ([PRIVACY.md](../PRIVACY.md)). A donor who tells the bot their code (`/mycode`) links it to a Telegram chat for the bot operator.
- **Eligibility.** A donor code with a confirmed donation to the proposal's campaign mined at or below the deadline, and a vote key that hashes forward to that code ([core/votekey.py](../core/votekey.py)). Codes that never received a donation are rejected as `no_weight`. Votes and spends give no weight.
- **Weight.** The sum of the code's donations to that campaign up to the deadline, in zatoshi. This is rule by money: whoever gives more weighs more.
- **Double votes.** One counted vote per donor code per proposal: in chain order (height, then txid) the last counted vote wins and earlier ones become `replaced` (`tests/unit/test_governance.py::test_demo_tallies`). A copied or replayed key must use a higher level than any key already seen for that code, otherwise `stale_key` (`::test_copied_key_is_ignored`). One person with several codes gains no weight (weight is money), but does count as several voters.
- **Coercion.** No resistance: the voter holds the key and the vote is public, so they can prove how they voted. Changing the vote before the deadline does not help against someone who checks after it.
- **The operator.** Sees every vote like everyone else, plus when each donor code was requested. It cannot forge a vote (no key) or change a proposal's anchored text unnoticed, but with the spending key it can pay against the result; such spends are flagged and not counted.

## Other Zcash voting work

- **valargroup/vote-sdk** is a Cosmos SDK chain for coinholder voting: Halo2 proofs of note ownership, ElGamal-encrypted ballots added up homomorphically, threshold decryption by validators, and nullifiers against double voting. It gives ballot secrecy and private eligibility, which we do not; we found no separate tally-auditor repository and judge it only from its README.
- **zcash-agora** (nikkolasg) counts people: one passport, one anonymous ballot via ZKPassport, ballots sealed until the close by a drand time-lock, and a public log anyone recounts. Its polls are advisory, a companion to coinholder polls.
- **Ashyq Qor** is smaller and different in scope: one fund's donors decide that fund's spending, on plain Zcash memos with no new chain and no zero-knowledge circuit. Its strength is the link from vote to payment (anchored text, flagged spends, milestones) that anyone with the viewing key recounts; its weakness is public, money-weighted votes.
