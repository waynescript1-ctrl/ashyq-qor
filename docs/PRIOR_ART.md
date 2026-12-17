# Prior art and how this differs

The idea that a charity can publish its viewing key is not new; we build the working product around it.

| Prior work | What it does | Difference |
|---|---|---|
| ECC, "Viewing keys: selective disclosure" ([blog](https://electriccoin.co/blog/viewing-keys-selective-disclosure)) | Suggests that a charity may publish its viewing key | Same principle; we add the donor flow (ZIP-321 + donor code), spends with receipts, donor voting and a recompute tool |
| zecdonations, ZecHub Hackathon 2025 ([code](https://github.com/ZecHub/zechub/tree/main/Hackathon/2025/zecdonations)) | Campaign pages with a shielded address and a goal | No published key, no donor codes, no spend accounting or voting |
| Monero General Fund ([transparency report](https://web.getmonero.org/2020/06/30/gf-transparency-report.html)) | Publishes a view key so incoming funds can be checked | Every spend here carries a memo saying what it was for, under a proposal donors voted on |
| ZecLedger (ZecHub 2026) | Private bookkeeping from a viewing key, reconciled with ZIP-321 | Private books for the owner; ours are public books for everyone |
| Steward (ZecHub 2026) | Threshold (FROST) treasury for a DAO | Keyholders decide; here donors vote by weight. Threshold spending is on our roadmap |
| zec-watch ([code](https://github.com/ahmedkadd/zec-watch)) | Memo scanning with a viewing key | A utility; we build the fund, the donor flow and governance on top |
