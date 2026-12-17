# Try it in two minutes

Offline, no Docker, no keys. Start the demo first (`python -m tools demo`, see the [README](../README.md#quick-start)), then open http://127.0.0.1:8000 and pick "Food for an animal shelter in Almaty".

1. **Donate.** Press "Get payment link". The page shows your donor code and your secret vote key first (press "Copy both" and keep them), then the QR. Address, amount and memo are under "Enter it by hand". About 5 to 10 s later the demo chain "pays" it and the page says "Donation received". On testnet this takes one or two blocks, about 25 s each.
2. **Find it.** Type the donor code under "Find my donation": your stripe and row light up. A wrong code finds nothing.
3. **Vote.** On the open proposal P2 press "Vote", paste the vote key from step 1 (or a demo key, see below) and choose yes or no. That makes a 0.0001 ZEC vote payment with its memo. About 15 s later the vote is "mined" and the bars move. Demo voters aigerim, bolat and erlan have already voted yes on P2, so a yes from them changes nothing.
4. **Check.** P1 shows the spend that executed it (memo `OUT|P1|...`). The dark block at the bottom is the viewing key ("audit key") and its birthday ("start block"); its SHA-256 fingerprint and the `zecd` commands are under "For specialists".
5. **Audit.** Press "Audit" in the header. You get the month's report as CSV and JSON with their SHA-256 (the page re-hashes the file it downloaded) and a receipt for your donor code: your transaction, the total it is part of and how your vote was counted. Then run `python -m core.audit verify --mock`: it recomputes everything from chain rows and prints PASS or FAIL per number.

Demo vote keys (public test data): `python -c "from core.chain_mock import DEMO_VOTERS; print(DEMO_VOTERS)"`.

The page carries a "DEMO DATA" banner while it runs on the demo chain. That chain is deterministic and lives in memory (`core/chain_mock.py`). It has three campaigns, three proposals (approved and paid, open, rejected), a replayed vote, a foreign memo, a broken memo and a mempool transaction. The API, tally, reconciliation and page are the same code that runs on testnet.
