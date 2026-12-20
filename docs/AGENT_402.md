# An AI agent buys the report by itself

An AI agent (a script, Claude, any MCP client) can buy the paid report with no person in the loop:

1. it asks for a report and gets **HTTP 402 Payment Required** with a machine-readable challenge;
2. it checks the challenge against its own rails: the pinned address, a cap per payment, its ledger;
3. it pays shielded ZEC with the order code in the memo, from its own testnet wallet;
4. it polls the order: 402 while unpaid or underpaid, 202 once the payment is seen, 200 with the report.

The service side is the paid report of [OVERPAY.md](OVERPAY.md): the same quote, the same memo
(`AQ1 RPT <campaign> <lang> <order code>`), the same watch-only watcher (`core/paid_report.py`). Nothing here is
a second payment system: the 402 checks, the payment and the receipt check are `python -m tools buyer`
(`tools/buyer.py`); this adds the MCP layer and the pinned address and ledger the buyer lacked.

## The challenge

`POST /api/paid-report/order` with `{"campaign": "baspana-almaty", "lang": "en"}` (the same handler as
`POST /api/reports`) answers 402:

```json
{"detail": "payment_required", "order_id": "<order code>", "network": "test",
 "payTo": "utest1...", "amount_zat": 100000, "memo": "AQ1 RPT baspana-almaty en <order code>",
 "zip321": "zcash:utest1...?amount=0.001&memo=...", "expires_at": "...", "poll": "/api/reports/<order code>"}
```

`GET /api/paid-report/<order_id>` (the same as `GET /api/reports/<nonce>`) stays 402 until the watcher sees a
payment with that memo and a value of at least the price; an underpayment stays 402 with the amount still due.
Then 202 (waiting for one confirmation) and 200 with the report text and a receipt (`text_sha256`).

`PAID_REPORTS_PAY_TO=<address>` makes the server quote one published address instead of a fresh one per quote,
so an agent can pin it. The watcher matches payments by the memo's order code, so the address only has to be
the service's own. The published testnet address is in [agent-pins.json](agent-pins.json).

## The agent's rails

- **Pinned address.** The agent pays only the address it holds before asking (`--pin`, else
  `docs/agent-pins.json`). A server that names another address gets nothing.
- **Cap per payment.** `--cap-zat` (default the list price, 100000 zat). The buyer's 402 checks also apply:
  the ZIP 321 link, the JSON fields and the memo must agree, and the address must be a shielded address of the
  agent's network ([OVERPAY.md](OVERPAY.md#a-buyer-program-machine-pays-machine)).
- **Ledger.** A payment is written to `data/agent_ledger.json` before it is sent (`paying`), then `paid` with
  the txid, then `delivered`. A retry of the same request polls the paid order instead of paying; a run cut off
  mid-send refuses to pay again until a person checks the wallet. The ledger holds order codes and is not
  committed.

## Run it

Offline, on the simulated chain (the real API in the same process, no wallet, nothing real paid):

```
python -m tools agent-buy --sim
```

On testnet: the service with a watch-only wallet and the pinned address, then the agent paying from a spending
testnet zecd wallet (`z_sendmany`, never port 18282):

```
PAID_REPORTS_PAY_TO=<the pinned address> python -m tools trylive --testnet --port 8042
python -m tools agent-buy --url http://127.0.0.1:8042 --campaign baspana-almaty --lang en \
    --wallet-url http://127.0.0.1:18232/ --json-out docs/runs/agent-402-testnet.json
```

The record of the live testnet run: [runs/agent-402-testnet.json](runs/agent-402-testnet.json) (txid, the
402 -> 200 transcript; the order code is left out).

## MCP tools

`tools/mcp_agent.py` is an MCP server on stdio with three tools: `request_report` (the 402 challenge and
whether the rails allow paying it; pays nothing), `pay_order` (pays one order, at most once), `fetch_report`
(402 / 202 / 200 with the report and the checked receipt). It uses the official `mcp` SDK when it is
installed, else a small JSON-RPC loop with the same tools (initialize, tools/list, tools/call).

Claude Code:

```
claude mcp add ashyq-qor-agent -- python -m tools.mcp_agent --sim
```

Claude Desktop (`claude_desktop_config.json`), on testnet:

```json
{"mcpServers": {"ashyq-qor-agent": {
  "command": "python",
  "args": ["-m", "tools.mcp_agent", "--url", "http://127.0.0.1:8042",
           "--wallet-url", "http://127.0.0.1:18232/", "--cap-zat", "100000"],
  "cwd": "/path/to/ashyq-qor"}}}
```

The wallet password comes from `ZECD_RPC_PASSWORD` (or the infra env file) and is never printed.

## Tests

`tests/test_agent_402.py`, on the simulated chain: an unpaid order is 402 with a valid ZIP 321 link; another
address than the pinned one is refused; an amount over the cap is refused; a retry does not pay twice; an
underpayment stays 402; a paid order is 200; the MCP tools/list has the three tools.

## Not proven

Testnet coins have no market value. The agent pays on testnet only; on mainnet a person pays from their own
wallet. When Overpay is unavailable, the paid order is delivered with the checked template text of the same
audit, as for any other buyer.
