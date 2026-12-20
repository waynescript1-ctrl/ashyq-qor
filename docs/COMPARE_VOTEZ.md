# Ashyq Qor and VoteZ, side by side

[VoteZ](https://github.com/EpocliptiX1/Zcash-Vote) ("Zcash Private Vote") is another Zcash governance project built in the same weekend. It solves a different half of the problem: **who votes, privately**, where Ashyq Qor solves **what happens to the money after the vote, publicly**. This page compares them from VoteZ's README, `valar-delegation/README.md`, `circuits/ballot.circom`, `src/core.mjs` and `package.json` at commit `06af495` (19 Dec 2026), and from our own code. We did not run VoteZ; every statement about it is what its repository says or what its code shows.

## What VoteZ proves, and what it does not

It has two builds of one idea.

- **Path A (web app, Groth16 / circom).** A registrar reads each voter's testnet balance at a snapshot height through the voter's viewing key; the voter proves control of the wallet with a tiny shielded payment whose memo holds `C = Poseidon(secret)`; the registrar publishes a Merkle root of `Poseidon(C, weight)`. A ballot is a Groth16 proof that its leaf is in the root, with public `choice`, `weight` and a per-proposal nullifier `Poseidon(secret, proposal)`. Anyone recounts in the browser; a repeated nullifier is rejected. The saved testnet run: 3 wallets, weights 5 / 5 / 2, recount YES 7 / NO 5.
- **Path B (Rust / Halo2, Valar Group's circuits).** No registrar: a delegation proof shows unspent Ironwood notes worth whole ballots of 0.125 TAZ against a note tree the authors rebuilt from 1,608,699 testnet commitments; the choice is split into 16 El Gamal shares under a dealer-free 3-of-5 threshold key; a second vote is rejected by nullifier and a flipped share reveal is rejected. Saved run: YES 2 / NO 2.

What its README itself says it does not do:

- Path A trusts the registrar for eligibility: it sees which wallets joined and their balance history, and the ballot server can leave ballots out. Each ballot's weight is public, which can fingerprint large holders.
- Path A's trusted setup is a single-party dev setup ("not production safe"); the circuit does not verify Zcash's own proofs.
- Path B: one real chain-backed voter (alice); the other two are labelled `[SIMUL]` with synthetic notes. The five trustees run in one process. The trees are built locally, not by Valar's chain. The web app shows Path B's saved report; it does not run it live.
- Testnet only; `npm run demo` uses simulated weights. Proof of control and one refund ran live (mined at blocks 4,762,163-4,762,164); the README lists block heights, not txids.

## The table

| | VoteZ | Ashyq Qor |
|---|---|---|
| **Ballot privacy** | Path A: who cast a ballot is hidden (a ZK membership proof, no identity); choice and weight of each ballot are public. Path B: choice and weight encrypted; only the summed total is opened by 3 of 5 trustees. **Stronger than ours.** | A vote names a pseudonymous donor code (no wallet address: shielded payments carry none), its choice and weight, readable by every holder of the fund's published viewing key. Optional rule `secret_ballot` (this repo, offline): choices are sealed by sha256 commitments until the deadline and opened after it, so nobody, the operator included, sees a choice or a running tally while voting is open. After the reveal, code and choice are linked, as without the rule |
| **Weight source** | Shielded balance at a snapshot height: read by the registrar through viewing keys (Path A), or proven in ZK from unspent notes in whole 0.125 TAZ ballots (Path B) | Confirmed donations of the code to the proposal's campaign mined by the deadline: money given to this fund, not money held |
| **Proof of eligibility** | Path A: a shielded memo payment to the registrar plus a Merkle proof; Path B: Halo2 note membership and non-spent proof | The vote reveals a key of a hash chain that ends in the donor code (PBKDF2, `core/votekey.py`); no key, no vote |
| **Double-vote prevention** | Per-proposal nullifier; a repeated nullifier is rejected (first one counts) | One counted vote per code per proposal, the last one wins; key levels must rise, so a copied key is `stale_key`; same-block copies cancel each other. Under `secret_ballot`, the last commitment binds and a second opening is `duplicate` |
| **Who can recount** | Path A: anyone with `snapshot.json` and `ballots.json`, in the browser. Path B: anyone can check the proofs; the total needs 3 of 5 trustees | Anyone who imports the published viewing key into their own watch-only wallet: `python -m core.audit verify --ufvk ...` or the browser verifier; no trustee and no registrar |
| **Money after the vote** | None: the result does not move or bind funds | The vote is the mandate for spends of the same fund: a spend memo names the proposal and milestone; spends without an approved, final result are flagged and not counted |
| **Payouts, audit, disputes** | Not in scope | Milestones, veto, quorum, conflicts of interest, delegation, reviewer draw from a block hash, sealed reviewer opinions, disputes that hold the next payout, payouts that cite a Mör seal; one audit command, PASS/FAIL per line |
| **On chain** | Testnet: proof-of-control payments and one refund (heights in the README), a testnet note-tree scan | Testnet: seven live runs with linked txids (run 1: 6, run 2: 6, quarterly round: 11, run 3: 14, run 4: 11, run 5: 13, run 6: 20) ([LIVE_RUN_1.md](LIVE_RUN_1.md), [LIVE_RUN.md](LIVE_RUN.md), [LIVE_ROUND.md](LIVE_ROUND.md), [LIVE_RUN_3.md](LIVE_RUN_3.md), [LIVE_RUN_4.md](LIVE_RUN_4.md), [LIVE_RUN_5.md](LIVE_RUN_5.md), [LIVE_RUN_6.md](LIVE_RUN_6.md)), plus one mainnet sale of the paid report. `secret_ballot` ran live once, in run 4 |
| **Tests** | `npm test`: 24 (5 balance, 10 proof-of-control, 9 proofs) | <!--n:tests_passed-->2444<!--/n--> pytest tests, of which 22 for `secret_ballot` (`tests/test_secret_ballot.py`) |
| **Trust left** | Path A: the registrar and a dev trusted setup; Path B: the trustees (simulated in one process) | The fund's spending key can still pay against the result (flagged, not prevented); reveals need the voter to come back after the deadline |

Since 20 Dec 2026 the club also has an **anonymous mode**: blind-signed voting tokens (RFC 9474), ballots that name no member, a nullifier against a second ballot, live on testnet with a separate recount. It hides who cast a ballot from everyone, the issuer included, but not the running count, and the issuer can sign unlogged tokens up to the number of members who did not vote. The four-way table (pseudonymous, anonymous, VoteZ, Dauys): [ANON_VOTE.md](ANON_VOTE.md#pseudonymous-vs-anonymous-vs-votez-vs-dauys).

## Where each one is stronger

- **VoteZ is stronger on ballot privacy.** Its ballots are anonymous (Path A) or encrypted to the end (Path B); ours are pseudonymous and, under `secret_ballot`, sealed only until the deadline. Coercion resistance: neither has it (a VoteZ voter can show their secret; ours can show their salt).
- **Ashyq Qor is stronger on what follows the vote.** The result is tied to the money: anchored proposal texts, flagged payouts, milestones, disputes and a recount from one viewing key, run live on testnet with txids.
- They fit together: VoteZ's private eligibility and tally could decide a proposal whose payouts Ashyq Qor then checks. We have not built that.

## Zcash Agora, side by side

[Zcash Agora](https://github.com/nikkolasg/zcash-agora) (nikkolasg) counts people instead of coins. From its README at commit `aabe775` (1 Dec 2026); we did not run it.

| | Zcash Agora | Ashyq Qor |
|---|---|---|
| **Who counts** | One person, one vote: any biometric passport ZKPassport can verify registers once (a salted number unique to the document) | One donor code, weighted by its donations to the campaign; one member, one vote only when dues are equal (`python -m tools club`, page `#/club`); `weight_cap_zat` caps one code |
| **Ballots** | Anonymous: which registration cast which ballot is never public; content sealed until the close by a drand time-lock (a key nobody holds before the closing round), then public under a per-poll pseudonym | Pseudonymous: a memo names the donor code, choice and weight, readable by every holder of the published viewing key; optional `secret_ballot` seals choices by commit-reveal until the deadline (the voter must come back to reveal) |
| **Verification** | A public log (mirror repository, timestamped in Bitcoin) of registrations, ballots, checkpoints and tallies; `scripts/audit.sh` recounts it; the authority is not privileged, anyone can run one from the log | The fund's own transactions, read with its viewing key from a watch-only wallet: `python -m core.audit verify`, the browser verifier, PASS/FAIL per line |
| **What the result does** | Advisory: "neither binds anyone", shown next to the coin-weighted count | Mandate for the same fund's spends: a payout names proposal and milestone; payouts without an approved, final result are flagged and not counted |
| **Who is left out** | People without such a passport or an NFC phone | People who did not donate to the campaign; weight follows money unless dues are equal |
| **Status** | First poll (ZSAs) a test, 10 to 20 Nov 2026; protocol trial-tested end to end with the real drand beacon | Seven testnet live runs with txids, one mainnet sale of the paid report; `secret_ballot` live once (run 4, our own wallets) |

They fit together the same way VoteZ does: Agora's head count could sit next to a fund's donor vote, as Agora already sits next to coinholder polls. We have not built that.
