# Network upgrades: what we run on and what we have not checked

## What we verified, and how

- The project runs on Zcash **testnet**, which is on NU8. Our live runs of 2026-12-17 ([run 1](LIVE_RUN_1.md)) and 2026-12-19 ([run 2](LIVE_RUN.md)) are the only evidence that the stack works there.
- **zecd 0.11.0-rc1** is a pre-release. Its release notes do not mention NU8 or Ironwood. That it works with them is our own result, not a statement by its authors. The image is pinned by digest.
- **Main net was not tested.** Whether NU8 is active there was not confirmed from a primary source by us.
- **ZIP 318** (migration of Orchard funds to Ironwood) and **ZIP 326** (changes for wallets) are drafts and may change.
- We do not retell why Orchard was replaced: sources disagree on the details. The fix is in NU6.2 and NU6.3 (ZIP 258) and no exploitation was reported.

## Orchard and Ironwood pools

The fund uses Orchard-only Unified Addresses and one viewing key (UFVK). Receivers are tied to the protocol, not to the pool: after NU6.3 a payment to the Orchard receiver of such an address lands in the **Ironwood** pool, and the old address and key keep working (ZIP 326, checked by our run: zecd lists these payments with `pool: ironwood`).

In the code:

- `core/models.py`: `LedgerTx.pool` holds the pool name the wallet reports. `orchard` and `ironwood` are both the fund's incoming value.
- A pool name that is neither is never dropped: the row is kept, counted, marked with a warning (`LedgerTx.pool_warning`) and listed under `pools.unknown` in `report.json`.
- The audit prints the incoming value per pool and never fails a donation because of its pool name. The report page explains this in kk, ru and en; `report.csv` has a `pool` column.

## Donor addresses

A donor wallet must support NU6.3 and NU8. Sapling-only and transparent addresses are not used by the fund, and after NU8 (ZIP 280) nothing can be paid into Sapling. `core.address.fund_use_warnings` and `core.zip321.donor_warnings` return a warning for such addresses (never an error). They cannot see a Sapling receiver inside a Unified Address, because this project does not undo F4Jumble.

## Before main net

Re-check the faucet with a live request, the main net status of NU8, and the zecd release notes; then repeat the live run.
