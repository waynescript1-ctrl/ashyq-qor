# Threshold custody with FROST (design note, future work)

**Status: not implemented.** Nothing in this repository signs anything with FROST, and no code
here pretends to. This note describes how the fund's spends could need 2 of 3 custodians, and
what would and would not change. Today one spending wallet holds the whole key, and a spend that
ignores the vote is flagged on the page, not prevented (README, "What the network enforces").

## Why

A donor vote is a public mandate. The chain cannot stop a single key holder from spending
against it. With a 2-of-3 threshold key, a spend needs two independent custodians to agree, and
each of them can refuse to sign anything the vote did not approve. Collusion of two custodians
is still possible, so this narrows the trust from "the fund" to "any two of three named people",
it does not remove it.

## Building blocks

- **FROST** (Flexible Round-Optimized Schnorr Threshold signatures, IETF RFC 9591): t-of-n
  Schnorr signatures; the result looks like an ordinary single-signer signature.
- **Re-randomized FROST for Zcash** (ZIP 312, and the Zcash Foundation's `frost` crates with the
  `reddsa` RedPallas / RedJubjub ciphersuites): Orchard and Sapling spends are authorised by a
  RedDSA signature under a *re-randomized* spend validating key, so the threshold scheme must
  support that randomizer. The signers sign the transaction's sighash under `ak + randomizer`.
- **PCZT** (partially created Zcash transactions): one party builds the transaction and the
  proofs, others only add signatures. Proving needs the full viewing key parts and the notes,
  not the spend authorizing key, so the coordinator never holds a signing secret.

Versions, crate names and wallet support must be checked at implementation time; this note only
fixes the design.

## Keys

1. The three custodians run a distributed key generation (DKG) for the Orchard spend authorizing
   key. No single machine ever holds the whole key. Each custodian keeps one share, offline.
2. The other parts of the account (nullifier key, `rivk`, the outgoing viewing key) are not
   secrets in this fund: the full viewing key is published anyway. They are generated once and
   given to the coordinator and to every custodian.
3. The unified full viewing key is derived from the group's public key `ak` plus those parts.
   This is a **new account**: it has a new UFVK and a new birthday. The fund moves its balance to
   it once, with a spend memo that names the new key's fingerprint, and publishes the new UFVK in
   `infra/fund.ufvk.txt`. The old UFVK stays public forever (it cannot be revoked).

Nothing changes for donors, voters and auditors: addresses come from the same kind of UFVK, and
`python -m core.audit verify --ufvk ...` works unchanged.

## A spend, step by step

1. **Proposal and vote**, as today: anchor memo `AQ1|<slug>|PROP|P<id>|<sha256>`, weighted votes,
   `finalized` once the chain tip is 10 blocks past the deadline.
2. **Coordinator** (any machine with the full viewing key and the notes, for example the fund's
   server) builds a PCZT paying the approved recipient, with the memo
   `AQ1|<slug>|OUT|P<id>|<receipt>`, and creates the proofs. It sends the PCZT to the custodians.
3. **Each custodian's signer checks before signing**, from that custodian's *own* watch-only
   wallet, not from the coordinator's word:
   - the proposal named in the memo exists, its text matches its anchor, and its tally is
     `approved` and `finalized` (the same `core.governance.tally_all` the audit uses);
   - the outputs pay the proposal's recipient, and the total spent under this proposal,
     including this transaction, does not exceed the approved amount;
   - the memo is exactly the expected `OUT|P<id>` form (so the spend is linked on the page);
   - the transaction spends nothing else (no change output to an outside address).

   If any check fails, the custodian refuses. The checks are the same rules the page already
   uses to flag a spend (`not_approved`, `before_deadline`, `over_amount`), turned from a flag
   into a refusal.
4. **Two custodians sign** (FROST round 1: commitments; round 2: signature shares). The
   coordinator aggregates the shares into one RedPallas signature, adds it to the PCZT and
   broadcasts the transaction.
5. **Everyone verifies after the fact**, as today: the spend row, its memo and the tally are on
   chain, and `python -m core.audit verify` recomputes them.

## Failure cases

| Case | Effect |
|---|---|
| One custodian unreachable or loses their share | Two others can still sign; the lost share should be replaced by a share refresh before a second loss |
| Two custodians lose their shares | The money is stuck; this is the price of the threshold (back up shares separately, offline) |
| Coordinator compromised | It can propose bad transactions, but cannot sign; honest signers refuse them |
| Coordinator lies about the tally | The signers do not use its tally; each recomputes from their own wallet |
| Two custodians collude | They can spend against the vote. The page still flags it, as today |
| A custodian signs blindly | The threshold degrades to fewer independent checks; the signer software should refuse to sign without running the checks |

## What would be built, and what can be reused

- Reused from this repository: the tally (`core/governance.py`), the anchor check, the audit
  (`core/audit.py`), the spend flags, the offline export (`python -m core.audit export`) so a
  custodian can check a snapshot on an offline machine.
- New: a small signer program per custodian that loads a PCZT, runs the checks above against its
  own watch-only wallet and only then runs FROST round 1 and 2; a coordinator command that builds
  the PCZT and collects shares; the DKG ceremony script; a migration spend to the new account.
- Not planned: on-chain enforcement of the vote itself. Zcash has no scripts that could check a
  tally; the threshold is the enforcement.

## Open questions

- Which wallet stack supports Orchard PCZTs with external FROST signatures at implementation time.
- Whether the custodians should be fixed per fund or per campaign (separate accounts per campaign
  also separate their viewing keys).
- How custodians are named publicly, and how a custodian is replaced (new DKG, new account,
  one migration spend).
