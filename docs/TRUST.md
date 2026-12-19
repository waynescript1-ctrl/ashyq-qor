# Trust and the cost of transparency

## What the network enforces and what you trust the operator for

| Enforced by Zcash, or by the open tally anyone reruns (no trust in us) | Trusted to the operator / app |
|---|---|
| Donors' addresses, balances and other transactions stay hidden | The published UFVK is the key of the account the QR codes pay into (check: import the key and find your own donation) |
| Only the spending key can move the fund's money; the server cannot | Receipt texts are true (the chain proves the spend and its memo, not what was bought) |
| A mined donation, vote or spend cannot be changed or deleted | The fund follows the vote: a spend that ignores it is **flagged**, not blocked (no multisig yet) |
| Anyone with the UFVK decrypts the same rows; the tally is a pure function of them | The page shows the chain faithfully (check: recompute with your own wallet) |
| Only the fund can send an anchor memo, so a proposal's text is pinned before voting | testnet.zec.rocks serves complete, current blocks (it cannot forge notes; your own node removes this trust) |
| A vote needs the next key of the donor's hash chain; a copy in a later block is ignored and a copy in the same block counts for no one (a copy mined in an earlier block can win once, until the donor votes again: [THREAT_MODEL.md](THREAT_MODEL.md) G3) | The bot does not keep `chat ↔ code` longer than it says |

## The cost of transparency

- **A published UFVK is permanent and cannot be revoked.** Everyone sees all past and future transactions of that account, forever. The only way to stop future visibility is to move the money to a new account. This goes against the usual advice to keep viewing keys secret, on purpose: here openness is the product.
- **Use a dedicated account** that has never been used for anything else, ideally one per fund or campaign. Never publish the key of a personal wallet.
- **The watch-only wallet's data directory holds the decrypted history.** For a public fund that is public anyway, but it is a reason not to reuse that machine's wallet for anything private.
- **Trust in the light server.** On testnet the app syncs through testnet.zec.rocks (the only testnet light server that worked for us). It learns the watch-only wallet's IP and timing; it cannot spend or forge notes, but it could withhold blocks. Point `ZECD_SERVER` at your own node to remove this.
