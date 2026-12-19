# Source of these files

Copied unchanged from the Mör repository (`waynescript1-ctrl/mor`), folder `examples/ashyq-qor-q4/`, on
19 Dec 2026, for the offline seal step of `python -m tools path` (docs/PATH.md):

- `mor/proofs/*.mor-proof.json`: one public inclusion proof per sealed document (salt, leaf index, path,
  root, memo, txid 975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080, block 4762217)
- `mor/documents.mor-batch.json`: the batch manifest with every commitment and salt (the documents are public)
- `mor/seals.testnet.json`: the seal list exported from the sealer wallet
- `sealed/quarterly-0-4761185.md`, `sealed/quarterly-0-4761185.csv`: the run-2 quarterly report as sealed
  (made with `python -m tools quarterly --from-export docs/runs/live-run-2.audit.json`, LF line endings)

The other three sealed documents are already in `docs/runs/`. `.gitattributes` here keeps every byte as is.
