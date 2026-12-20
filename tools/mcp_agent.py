"""An MCP server (stdio) so Claude or any MCP client can buy the paid report by itself (docs/AGENT_402.md).

Tools:
  request_report  {campaign, lang, proposal?}  -> the HTTP 402 challenge: order_id, network, payTo, amount_zat,
                                                  memo (the order code), zip321, and whether this agent would pay it
  pay_order       {order_id}                    -> pays it if the address is the pinned one, the amount is within
                                                  the cap and the ledger has not paid it yet; returns the txid
  fetch_report    {order_id}                    -> 402 / 202 while waiting, 200 with the report and its receipt

    python -m tools.mcp_agent --url http://127.0.0.1:8021 --wallet-url http://127.0.0.1:18232/ [--cap-zat N]
    python -m tools.mcp_agent --sim          # the simulated chain: no wallet, nothing real is paid

The rails are tools/agent_buy.py's (pinned address, cap, ledger) and the 402 checks are tools/buyer.py's.
Uses the official ``mcp`` SDK when it is installed, else a small JSON-RPC 2.0 stdio loop with the same three
tools (initialize, tools/list, tools/call). Claude Code / Claude Desktop config: docs/AGENT_402.md.
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import paid_report as pr  # noqa: E402
from tools import agent_buy as ab  # noqa: E402
from tools.buyer import BuyerAgent, Failed, Refused, sha256_text, urllib_http, zecd_payer  # noqa: E402

PROTOCOL = "2024-11-05"
TOOLS: list[dict[str, Any]] = [
    {"name": "request_report",
     "description": "Ask the Ashyq Qor service for a paid AI report on a campaign. Returns the HTTP 402 payment "
                    "challenge (order_id, network, payTo, amount_zat, memo with the order code, zip321 link) and "
                    "whether this agent's rails (pinned address, cap) allow paying it. Pays nothing.",
     "inputSchema": {"type": "object", "properties": {
         "campaign": {"type": "string", "description": "campaign slug, e.g. auyl-mektep"},
         "lang": {"type": "string", "enum": list(pr.LANGS)},
         "proposal": {"type": "integer", "description": "optional: a pre-vote brief of this proposal"}},
         "required": ["campaign", "lang"]}},
    {"name": "pay_order",
     "description": "Pay an order from request_report with shielded ZEC, the order code in the memo. Refuses "
                    "another address than the pinned one, an amount above the cap, and an order already paid "
                    "(ledger): a retry never pays twice. Returns the txid.",
     "inputSchema": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}},
    {"name": "fetch_report",
     "description": "Fetch a paid order: 402 while unpaid or underpaid, 202 once the payment is seen, 200 with "
                    "the report text and a receipt whose sha256 is checked here.",
     "inputSchema": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}},
]


class AgentTools:
    """The three tools over one server, one payer, one pin, one cap and one ledger."""

    def __init__(self, base_url: str, *, pay, pin: str, cap_zat: int, ledger: ab.Ledger, http=urllib_http,
                 tick: Callable[[], None] | None = None, network: str = "test"):
        self.base_url, self.pin, self.cap_zat, self.ledger = base_url, pin, int(cap_zat), ledger
        self.tick = tick
        self.agent = BuyerAgent(base_url, cap_zat=cap_zat, network=network, http=http, log=lambda _m: None,
                                pay=ab.guarded_pay(pay, ledger=ledger, pin=pin, cap_zat=cap_zat, log=lambda _m: None))
        self.wants: dict[str, dict[str, Any]] = {}  # order_id -> the request it answers

    def _get(self, order_id: str):
        if self.tick is not None:
            self.tick()
        return self.agent._call("GET", f"/api/paid-report/{order_id}", "mcp-" + secrets.token_hex(6))

    def _rails(self, q: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
        """The payment this agent would make for challenge ``q``, or Refused (the buyer's checks, then the pin)."""
        payment = self.agent.check_quote(q, want)
        if payment["address"] != self.pin:
            raise Refused("the server names another address than the pinned one")
        return payment

    def request_report(self, campaign: str, lang: str, proposal: int | None = None) -> dict[str, Any]:
        want: dict[str, Any] = {"campaign": campaign, "lang": lang}
        if proposal is not None:
            want["proposal"] = int(proposal)
        status, _h, q = self.agent._call("POST", "/api/paid-report/order", "mcp-" + secrets.token_hex(8), want)
        out = {"http": status} | {k: q.get(k) for k in ("order_id", "network", "payTo", "amount_zat", "amount_zec",
                                                        "memo", "zip321", "expires_at", "status", "detail")}
        if status != 402 or not q.get("order_id"):
            return out | {"will_pay": False, "reason": q.get("detail") or f"HTTP {status}"}
        self.wants[q["order_id"]] = want
        try:
            self._rails(q, want)
            return out | {"will_pay": True, "reason": f"pinned address, {q['amount_zat']} <= cap {self.cap_zat} zat"}
        except Refused as e:
            return out | {"will_pay": False, "reason": str(e)}

    def pay_order(self, order_id: str) -> dict[str, Any]:
        old = self.ledger.by_nonce(order_id)
        if old is not None and old.get("status") in ab.ACTIVE:
            return {"paid": False, "already": old["status"], "txid": old.get("txid"),
                    "reason": "the ledger holds this order: not paying twice"}
        status, _h, q = self._get(order_id)
        if status != 402:
            return {"paid": False, "http": status, "reason": f"the order is not awaiting payment (HTTP {status})"}
        m = pr.parse_paid_memo(str(q.get("memo") or ""))
        want = self.wants.get(order_id)
        if want is None and m is not None:  # an order from another session: the memo names the product
            want = {"campaign": m["campaign"], "lang": m["lang"]}
            if m.get("proposal") is not None:
                want["proposal"] = m["proposal"]
        try:
            p = self._rails(q, want)
            txid = self.agent.pay(p["address"], p["amount_zat"], p["memo"])
        except Refused as e:
            return {"paid": False, "reason": f"refused, nothing paid: {e}"}
        return {"paid": True, "txid": txid, "amount_zat": p["amount_zat"], "to": "the pinned address",
                "next": "call fetch_report until it answers 200"}

    def fetch_report(self, order_id: str) -> dict[str, Any]:
        status, h, b = self._get(order_id)
        out: dict[str, Any] = {"http": status, "status": b.get("status")}
        if status == 200:
            rc = b.get("receipt") or {}
            ok = rc.get("text_sha256") == sha256_text(b.get("text"))
            if ok:
                self.ledger.put(order_id, status="delivered", text_sha256=rc.get("text_sha256"))
            return out | {"verified": ok, "receipt": rc, "source": b.get("source"), "text": b.get("text")}
        if status == 402 and b.get("amount_zat"):
            out["amount_zat_due"] = b.get("amount_zat")
        return out | {"retry_after_s": h.get("retry-after")}

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "request_report":
            return self.request_report(str(args["campaign"]), str(args.get("lang") or "en"), args.get("proposal"))
        if name == "pay_order":
            return self.pay_order(str(args["order_id"]))
        if name == "fetch_report":
            return self.fetch_report(str(args["order_id"]))
        raise KeyError(name)


# --- the protocol ---------------------------------------------------------------------------------------


def handle(tools: AgentTools | None, msg: dict[str, Any]) -> dict[str, Any] | None:
    """One JSON-RPC 2.0 message of MCP: the answer, or None for a notification."""
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        return None  # notifications/initialized and friends
    if method == "initialize":
        result: Any = {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                       "serverInfo": {"name": "ashyq-qor-agent", "version": "1"}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "ping":
        result = {}
    elif method == "tools/call":
        p = msg.get("params") or {}
        if tools is None:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": "not configured"}}
        try:
            data = tools.call(str(p.get("name")), dict(p.get("arguments") or {}))
            result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}], "isError": False}
        except KeyError as e:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool or argument {e}"}}
        except (Refused, Failed) as e:
            result = {"content": [{"type": "text", "text": str(e)}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve_stdio(tools: AgentTools, stdin=sys.stdin, stdout=sys.stdout) -> None:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out: dict[str, Any] | None = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            out = handle(tools, msg) if isinstance(msg, dict) else None
        if out is not None:
            stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            stdout.flush()


def serve_sdk(tools: AgentTools) -> bool:
    """Run with the official mcp SDK (FastMCP) when it is installed; False if it is not."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:
        return False
    app = FastMCP("ashyq-qor-agent")

    @app.tool(description=TOOLS[0]["description"])
    def request_report(campaign: str, lang: str = "en", proposal: int | None = None) -> dict:
        return tools.request_report(campaign, lang, proposal)

    @app.tool(description=TOOLS[1]["description"])
    def pay_order(order_id: str) -> dict:
        return tools.pay_order(order_id)

    @app.tool(description=TOOLS[2]["description"])
    def fetch_report(order_id: str) -> dict:
        return tools.fetch_report(order_id)

    app.run()
    return True


def build(a: argparse.Namespace) -> tuple[AgentTools, Any]:
    if a.sim:
        sim = ab.SimService()
        return AgentTools("http://sim/", pay=sim.pay, pin=ab.pinned_address("sim", a.pin), cap_zat=a.cap_zat,
                          ledger=ab.Ledger(a.ledger or Path(sim._tmp.name) / "ledger.json"), http=sim.http,
                          tick=sim.tick), sim
    return AgentTools(a.url, pay=zecd_payer(a.wallet_url, "test"), pin=ab.pinned_address("test", a.pin),
                      cap_zat=a.cap_zat, ledger=ab.Ledger(a.ledger or ab.DEFAULT_LEDGER)), None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.mcp_agent", description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", help="the paid-report server")
    ap.add_argument("--sim", action="store_true", help="the simulated chain (no wallet)")
    ap.add_argument("--wallet-url", default="http://127.0.0.1:18232/")
    ap.add_argument("--cap-zat", type=int, default=pr.PRICE_ZAT)
    ap.add_argument("--pin", default=None)
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--no-sdk", action="store_true", help="the built-in JSON-RPC loop even if mcp is installed")
    a = ap.parse_args(argv)
    if bool(a.url) == bool(a.sim):
        ap.error("give --url or --sim")
    try:
        tools, sim = build(a)
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 3
    try:
        if a.no_sdk or not serve_sdk(tools):
            serve_stdio(tools)
    finally:
        if sim is not None:
            sim.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
