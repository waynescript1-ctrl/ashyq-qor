# The fund's viewing key (testnet)

The viewing key (UFVK) lets anyone see this fund's donations and spends with their memos. It cannot
spend. The tool that made this folder never created a wallet or a key; the key is not given yet.

1. On your own computer (not a server, not a shared one), make a **new** wallet only for this fund, with
   a wallet you trust (zecd, Zingo, YWallet). A new seed, never one that held other money:
   the viewing key shows this wallet's whole history, forever. Note the block height now: the birthday.
2. Write the seed on paper. It never goes into this folder, git, a chat or a server.
3. Export the **full viewing key** (starts with `uviewtest1`). With zecd: `zecd export-ufvk`.
4. Save it as `fund.ufvk.txt` and the birthday as `fund.birthday.txt` next to `fund.json`, or run
   `python -m tools newfund ... --ufvk uviewtest1... --birthday N` again; the tool checks the key's checksum
   and network offline and refuses anything that looks like a seed or a spending key.
5. Start a watch-only wallet from the key on the server (`infra/README.md`; mainnet: docs/MAINNET.md)
   and publish the key next to the fund's page, so anyone can check.

A viewing key cannot be taken back. If it leaks before you meant to publish it, nothing can be stolen,
but the history is visible: move the money to a new wallet if that matters.
